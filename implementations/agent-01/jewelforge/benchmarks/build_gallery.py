"""Build the iconic pre-2020 gallery: geometry, renders, exports, measurements.

Run:  ../../../.venv/bin/python benchmarks/build_gallery.py

Everything the web page shows comes from this script. In particular
`gallery/measurements.json` is written from the solids themselves - volumes,
solid counts, masses, export verification - so the gallery cannot drift away from
the geometry, and a failed export shows up as a failed export.
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.cad import iconic as I          # noqa: E402
from core.cad import occt as K           # noqa: E402
from core.export import pipeline as ex   # noqa: E402
from core.materials.library import MaterialLibrary  # noqa: E402
from core.render import headless as H    # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
GAL = os.path.join(os.path.dirname(HERE), "gallery")

# Zirconia is NOT in the material library (it is a ceramic, the library covers
# metals and gems). The density is quoted here and flagged in the output rather
# than being added to the library without a source review.
OUT_OF_LIBRARY = {"ceramic_zirconia_black": {"density_g_cm3": 6.05,
                                             "source": "typical yttria-stabilised "
                                                       "zirconia, 6.0-6.1 g/cm3",
                                             "in_library": False}}

YEL = (0.93, 0.74, 0.30)
ROSE = (0.95, 0.62, 0.47)
WHITE = (0.91, 0.92, 0.93)

JOBS = [
    dict(key="trinity", title="Trinity ring", house="Cartier", year=1924,
         fn=I.build_trinity, tess=0.025,
         eye=(26, -84, 30), fov=24,
         colours=[YEL, ROSE, WHITE], roughness=[0.16] * 3, metallic=[1.0] * 3,
         reference_image="image-search/cartier-trinity-ring-1924-three-gold-ban-1.jpg",
         reference_note="three interlaced bands in three golds; the design is the "
                        "linking, not any stone or ornament",
         design_facts=["three separate valid solids, topologically linked",
                       "each band is a circular torus of the same major radius",
                       "each band can rotate about its own axis - that is the design"]),
    dict(key="forever", title="Forever band", house="Tiffany & Co.", year=1993,
         fn=I.build_forever_band, tess=0.012,
         eye=(0, -84, 30), fov=20,
         colours=[WHITE], roughness=[0.13], metallic=[1.0],
         reference_image="image-search/tiffany-forever-band-ring-platinum-1993--1.jpg",
         reference_note="unbroken half-round crown, flat inner bore, 6 mm wide",
         design_facts=["one revolved section, one solid",
                       "the crown is a superellipse, not a semicircle: a true "
                       "semicircle would need a 3 mm wall on a 6 mm band",
                       "width is exact to 1e-9 mm (asserted in tests)"]),
    dict(key="bzero1", title="B.zero1 ring", house="Bvlgari", year=1999,
         fn=I.build_bzero1, tess=0.028,
         eye=(34, -80, 26), fov=22,
         colours=[ROSE, (0.13, 0.13, 0.15), ROSE], roughness=[0.13, 0.36, 0.13],
         metallic=[1.0, 0.2, 1.0],
         reference_image="image-search/bulgari-b-zero1-ring-1999-spiral-band-2.png",
         reference_note="two proud rims with the inscription, a recessed ceramic "
                        "core, and a helical barrel across the gap",
         design_facts=["two materials: rose gold rims + ceramic core",
                       "the spiral is a genuine swept helix, not a texture",
                       "the inscription is APPROXIMATED as raised blocks; the logo "
                       "is not reproduced"]),
]


def _merged_metal_mesh(asm):
    """Concatenate every metal part's mesh into one MeshData for STL export.

    Inserts (ceramic) are included as geometry - an STL is a shape, not a material
    list - but the split is reported in the measurement JSON.
    """
    import numpy as _np
    from core.geometry.mesh import MeshData
    vs, fs, off = [], [], 0
    for p in asm.parts:
        if p.mesh is None or p.mesh.tri_count == 0:
            continue
        v = _np.asarray(p.mesh.vertices, float)
        f = _np.asarray(p.mesh.faces, _np.int64) + off
        vs.append(v); fs.append(f); off += len(v)
    if not vs:
        return None
    return MeshData(_np.vstack(vs), _np.vstack(fs))


def main() -> dict:
    lib = MaterialLibrary().catalogue()
    densities = {m["id"]: m["density_g_cm3"] for m in lib["metals"]}
    # The PBR factors are the reason a gold ring looks like gold in the viewer.
    # They were NOT passed on the first gallery build, so every exported GLB came
    # out metallicFactor 0.0 with a grey base colour - a correct model that looked
    # like plastic. Materials are keyed by material_id, exactly as export_glb wants.
    pbr = {m["id"]: m for m in lib["metals"]}
    pbr.update({g["id"]: g for g in lib.get("gemstones", [])})
    pbr["ceramic_zirconia_black"] = {
        "kind": "ceramic", "name": "Black zirconia ceramic",
        "color_linear_rgb": [0.035, 0.035, 0.042],
        "metalness": 0.0, "roughness_polished": 0.28,
        "note": "out-of-library material; appearance values are estimates",
    }
    in_library = set(densities) | {g["id"] for g in lib.get("gemstones", [])}
    for k, v in OUT_OF_LIBRARY.items():
        densities[k] = v["density_g_cm3"]

    for sub in ("render", "model", "export"):
        os.makedirs(os.path.join(GAL, sub), exist_ok=True)

    out: dict = {}
    for job in JOBS:
        key = job["key"]
        asm = job["fn"](tess_tol=job["tess"])

        parts = []
        total_mass = 0.0
        for p in asm.parts:
            vol = K.volume_mm3(p.shape)
            dens = densities.get(p.material_id)
            mass = (vol / 1000.0 * dens) if dens else None
            if mass:
                total_mass += mass
            v = np.asarray(p.mesh.vertices)
            parts.append({
                "part": p.name,
                "material": p.material_id,
                "material_in_library": p.material_id in in_library,
                "volume_mm3": round(vol, 2),
                "density_g_cm3": dens,
                "mass_g": round(mass, 2) if mass else None,
                "solids": K.solid_count(p.shape),
                "closed": bool(K.is_closed(p.shape)),
                "brep_valid": bool(K.is_valid(p.shape)),
                "triangles": int(p.mesh.tri_count),
                "bbox_mm": [round(float(x), 3) for x in (v.max(axis=0) - v.min(axis=0))],
            })

        # render
        png_rel = os.path.join("render", f"{key}.png")
        img = H.render([p.mesh for p in asm.parts], width=1100, height=840,
                       eye=job["eye"], fov_deg=job["fov"], colours=job["colours"],
                       roughnesses=job["roughness"], metallicities=job["metallic"],
                       supersample=2)
        H.save_png(img, os.path.join(GAL, png_rel))

        # exports (each one is written, then read back and verified)
        exports = {}
        # STL is exported from the tessellated metal, which is what a workshop
        # actually prints; the GLB carries materials for the viewer.
        stl_path = os.path.join(GAL, "export", f"{key}.stl")
        try:
            merged = _merged_metal_mesh(asm)
            res = ex.export_mesh_stl(merged, stl_path) if merged is not None else None
            d = res.to_dict() if hasattr(res, "to_dict") else {}
            exports["stl"] = {"bytes": os.path.getsize(stl_path),
                              "verified": d.get("verified"),
                              "details": {k: v for k, v in (d.get("details") or d).items()
                                          if isinstance(v, (int, float, bool, str, type(None)))}}
        except Exception as exc:  # noqa: BLE001
            exports["stl"] = {"error": f"{type(exc).__name__}: {exc}"}
        for fmt, fn in (("glb", ex.export_glb), ("step", ex.export_step),
                        ("3mf", ex.export_3mf), ("obj", ex.export_obj)):
            path = os.path.join(GAL, "export", f"{key}.{fmt}")
            try:
                res = (fn(asm, path, materials=pbr) if fmt == "glb"
                       else fn(asm, path))
                d = res.to_dict() if hasattr(res, "to_dict") else {}
                exports[fmt] = {
                    "bytes": os.path.getsize(path),
                    "verified": d.get("verified"),
                    "details": {k: v for k, v in (d.get("details") or d).items()
                                if isinstance(v, (int, float, bool, str, type(None)))},
                }
            except Exception as exc:  # noqa: BLE001
                exports[fmt] = {"error": f"{type(exc).__name__}: {exc}"}

        # the GLB is also what the web viewer streams
        glb_src = os.path.join(GAL, "export", f"{key}.glb")
        if os.path.exists(glb_src):
            with open(glb_src, "rb") as src, \
                    open(os.path.join(GAL, "model", f"{key}.glb"), "wb") as dst:
                dst.write(src.read())

        out[key] = {
            "title": job["title"],
            "house": job["house"],
            "year": job["year"],
            "reference_image": job["reference_image"],
            "reference_note": job["reference_note"],
            "design_facts": job["design_facts"],
            "render": png_rel.replace(os.sep, "/"),
            "parts": parts,
            "total_mass_g": round(total_mass, 2),
            "metadata": {k: v for k, v in asm.metadata.items()},
            "exports": exports,
            "honesty": ("Dimensions are reconstructions from the photograph and "
                        "published sizes, not manufacturer CAD. These are studies of "
                        "form, not replicas; trademarks belong to their owners."),
        }
        print(f"[{key}] {len(parts)} part(s), {total_mass:.2f} g, "
              f"exports {sum(1 for e in exports.values() if e.get('verified'))}/4 verified",
              flush=True)

    path = os.path.join(GAL, "measurements.json")
    with open(path, "w") as fh:
        json.dump(out, fh, indent=1, default=str)
    print("wrote", path)
    return out


if __name__ == "__main__":
    main()
