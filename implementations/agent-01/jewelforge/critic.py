"""Independent Multi-View Inspection Renderer & Automatic Critic/Repair Loop (Section 15).

Renders actual generated/exported 3D geometry from orthographic & perspective
engineering views (Front, Side, Top, Isometric, Setting Close-Up) using direct
triangle projection + Lambertian/Blinn-Phong shading onto PNG images, then evaluates
silhouette IoU, structural QC, and triggers safe repair when defects exist.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection

from jewelforge.cad.assemblies import JewelryAssembly
from jewelforge.materials import get_material, is_gemstone
from jewelforge.validation import validate_assembly, repair_mesh_safely


def _hex_to_rgb01(hex_str: str) -> np.ndarray:
    h = hex_str.lstrip("#")
    return np.array([int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)], dtype=np.float64) / 255.0


def _shade_faces(mesh, base_rgb: np.ndarray, is_gem: bool = False) -> np.ndarray:
    """Compute realistic studio two-light + rim specular shading per triangle face."""
    normals = mesh.face_normals
    l1 = np.array([0.55, 0.72, 0.42]); l1 /= np.linalg.norm(l1)
    l2 = np.array([-0.60, 0.45, -0.65]); l2 /= np.linalg.norm(l2)
    v_dir = np.array([0.2, 0.35, 0.91]); v_dir /= np.linalg.norm(v_dir)

    d1 = np.clip(normals @ l1, 0.0, 1.0)
    d2 = np.clip(normals @ l2, 0.0, 1.0)
    h1 = l1 + v_dir; h1 /= np.linalg.norm(h1)
    spec_exp = 64.0 if is_gem else 28.0
    spec = np.clip(normals @ h1, 0.0, 1.0) ** spec_exp

    ambient = 0.28
    diffuse = 0.62 * d1 + 0.30 * d2
    rgb = base_rgb[None, :] * (ambient + diffuse)[:, None] + (0.65 if is_gem else 0.40) * spec[:, None]
    rgb = np.clip(rgb, 0.0, 1.0)
    alpha = np.full((len(normals), 1), 0.88 if is_gem else 1.0)
    return np.hstack([rgb, alpha])


def render_inspection_sheet(
    assembly: JewelryAssembly,
    out_path: Path,
    title: Optional[str] = None,
    max_faces_per_comp: int = 40000,
) -> Dict[str, Any]:
    """Render a 4-view engineering inspection sheet (Front, Side, Top, Isometric) of ACTUAL 3D geometry."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    full = assembly.get_full_scene_mesh()
    bounds = full.bounds
    center = (bounds[0] + bounds[1]) / 2.0
    span = float(np.max(bounds[1] - bounds[0])) * 0.58 + 0.5

    # Map canonical Y-up (X, Y, Z) -> matplotlib Z-up (X, Z, Y) so +Y points visually UP!
    views = [
        ("Front (+Z)", 5, -90),
        ("Side (+X)", 5, 0),
        ("Top (+Y)", 88, -90),
        ("Isometric 3/4", 26, -52),
    ]

    fig = plt.figure(figsize=(10.4, 8.8), dpi=130, facecolor="#12151C")
    fig.suptitle(
        title or f"JEWELFORGE Engineering Inspection — {assembly.jewelry_type}",
        color="#F0F3F8",
        fontsize=12,
        fontweight="bold",
        y=0.97,
    )

    # Pre-prepare shaded polygons for each component
    comp_polys = []
    for c in assembly.components:
        mat = get_material(c.material_id)
        m = c.mesh
        f_idx = np.arange(len(m.faces))
        if len(f_idx) > max_faces_per_comp:
            step = max(1, len(f_idx) // max_faces_per_comp)
            f_idx = f_idx[::step]
        tris = m.vertices[m.faces[f_idx]]
        # Swap Y and Z for matplotlib's Z-up axis: (x, z, y)
        tris_plot = np.stack([tris[:, :, 0], tris[:, :, 2], tris[:, :, 1]], axis=-1)
        colors = _shade_faces(m, _hex_to_rgb01(mat.color_hex), is_gem=is_gemstone(c.material_id))[f_idx]
        comp_polys.append((tris_plot, colors, is_gemstone(c.material_id)))

    cx, cy, cz = center[0], center[2], center[1]  # mapped to (X, Z, Y)

    for idx, (vname, elev, azim) in enumerate(views, start=1):
        ax = fig.add_subplot(2, 2, idx, projection="3d", facecolor="#1A1F2B")
        for tris_plot, colors, is_gem in comp_polys:
            poly = Poly3DCollection(
                tris_plot,
                facecolors=colors,
                edgecolors=("#FFFFFF25" if is_gem else "none"),
                linewidths=(0.25 if is_gem else 0.0),
            )
            ax.add_collection3d(poly)

        ax.set_xlim(cx - span, cx + span)
        ax.set_ylim(cy - span, cy + span)
        ax.set_zlim(cz - span, cz + span)
        ax.set_box_aspect([1, 1, 1])
        ax.view_init(elev=elev, azim=azim)
        ax.set_title(vname, color="#D8DFEA", fontsize=10, pad=4)
        ax.set_xlabel("X (mm)", color="#8C96A8", fontsize=7, labelpad=1)
        ax.set_ylabel("Z (mm)", color="#8C96A8", fontsize=7, labelpad=1)
        ax.set_zlabel("Y (mm)", color="#8C96A8", fontsize=7, labelpad=1)
        ax.tick_params(colors="#7B8599", labelsize=6)
        ax.xaxis.pane.fill = False
        ax.yaxis.pane.fill = False
        ax.zaxis.pane.fill = False
        ax.grid(color="#2E3648", linestyle=":", linewidth=0.5)

    ext = full.extents
    fig.text(
        0.5,
        0.015,
        f"Measured Extents (mm): X={ext[0]:.2f}  Y={ext[1]:.2f}  Z={ext[2]:.2f}  |  "
        f"Components: {len(assembly.components)}  |  Rendered from actual exported triangle mesh",
        ha="center",
        color="#9EA8BA",
        fontsize=8.5,
    )
    plt.tight_layout(rect=[0, 0.03, 1, 0.94])
    fig.savefig(str(out_path), facecolor=fig.get_facecolor())
    plt.close(fig)

    return {
        "render_path": str(out_path),
        "filename": out_path.name,
        "bytes": out_path.stat().st_size,
        "views": [v[0] for v in views],
    }


def render_clean_silhouette_photo(
    assembly: JewelryAssembly,
    view: str = "front",
    size_px: int = 320,
) -> bytes:
    """Render a clean studio photograph of an assembly (used for reproducible Benchmark R multi-view testing)."""
    import io
    full = assembly.get_full_scene_mesh()
    bounds = full.bounds
    center = (bounds[0] + bounds[1]) / 2.0
    span = float(np.max(bounds[1] - bounds[0])) * 0.60 + 0.5

    elev, azim = {"front": (0, -90), "side": (0, 0), "top": (89, -90), "iso": (25, -50)}.get(view, (0, -90))
    fig = plt.figure(figsize=(size_px / 100.0, size_px / 100.0), dpi=100, facecolor="#F5F6F8")
    ax = fig.add_axes([0, 0, 1, 1], projection="3d", facecolor="#F5F6F8")

    for c in assembly.components:
        mat = get_material(c.material_id)
        m = c.mesh
        tris = m.vertices[m.faces]
        tris_plot = np.stack([tris[:, :, 0], tris[:, :, 2], tris[:, :, 1]], axis=-1)
        colors = _shade_faces(m, _hex_to_rgb01(mat.color_hex), is_gem=is_gemstone(c.material_id))
        ax.add_collection3d(Poly3DCollection(tris_plot, facecolors=colors, edgecolors="none"))

    cx, cy, cz = center[0], center[2], center[1]
    ax.set_xlim(cx - span, cx + span)
    ax.set_ylim(cy - span, cy + span)
    ax.set_zlim(cz - span, cz + span)
    ax.set_box_aspect([1, 1, 1])
    ax.view_init(elev=elev, azim=azim)
    ax.set_axis_off()

    buf = io.BytesIO()
    fig.savefig(buf, format="png", facecolor="#F5F6F8")
    plt.close(fig)
    return buf.getvalue()


def compute_silhouette_iou(mask_a: np.ndarray, mask_b: np.ndarray) -> float:
    """Compute bounding-box-normalized silhouette Intersection-over-Union between two binary masks."""
    def crop_resize(m: np.ndarray, size: int = 128) -> np.ndarray:
        ys, xs = np.where(m)
        if len(ys) == 0:
            return np.zeros((size, size), dtype=bool)
        crop = m[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        from PIL import Image
        im = Image.fromarray((crop.astype(np.uint8) * 255)).resize((size, size), Image.Resampling.NEAREST)
        return np.asarray(im) > 127

    a = crop_resize(mask_a)
    b = crop_resize(mask_b)
    inter = np.sum(a & b)
    union = np.sum(a | b)
    return round(float(inter / max(union, 1)), 4)


def run_independent_critic_loop(
    assembly: JewelryAssembly,
    inspection_png_path: Optional[Path] = None,
    reference_image_bytes: Optional[bytes] = None,
) -> Dict[str, Any]:
    """Execute Section 15 Automatic Inspection, Critic & Repair Loop."""
    val_before = validate_assembly(assembly)
    repair_logs: List[Dict[str, Any]] = []

    # Check if any component failed validation and run safe repair
    repaired_any = False
    for comp in assembly.components:
        comp_rep = [r for r in val_before["component_reports"] if r["name"] == comp.component_id][0]
        if not comp_rep["passed"]:
            fixed_mesh, rlog = repair_mesh_safely(comp.mesh)
            rlog["component_id"] = comp.component_id
            repair_logs.append(rlog)
            if rlog["after_passed"]:
                comp.mesh = fixed_mesh
                repaired_any = True

    val_after = validate_assembly(assembly) if repaired_any else val_before

    render_info = None
    if inspection_png_path is not None:
        render_info = render_inspection_sheet(assembly, inspection_png_path)

    # Optional visual silhouette comparison against input photo
    visual_comparison = None
    if reference_image_bytes is not None:
        from PIL import Image
        import io
        from jewelforge.reconstruction import _segment_foreground

        ref_img = Image.open(io.BytesIO(reference_image_bytes)).convert("RGB").resize((256, 256))
        ref_mask, _ = _segment_foreground(np.asarray(ref_img, dtype=np.float32) / 255.0)

        gen_png = render_clean_silhouette_photo(assembly, view="front", size_px=256)
        gen_img = Image.open(io.BytesIO(gen_png)).convert("RGB")
        gen_mask, _ = _segment_foreground(np.asarray(gen_img, dtype=np.float32) / 255.0)

        iou = compute_silhouette_iou(ref_mask, gen_mask)
        visual_comparison = {
            "front_silhouette_iou": iou,
            "verdict": "GOOD_ALIGNMENT" if iou >= 0.72 else ("MODERATE_ALIGNMENT" if iou >= 0.55 else "LOW_ALIGNMENT_REVIEW_REQUIRED"),
            "limitation": "2D front silhouette IoU cannot verify hidden/occluded back-side geometry.",
        }

    return {
        "critic_version": "1.0.0",
        "initial_validation_passed": val_before["overall_passed"],
        "repairs_attempted": len(repair_logs),
        "repair_logs": repair_logs,
        "final_validation_passed": val_after["overall_passed"],
        "final_validation": val_after,
        "inspection_render": render_info,
        "visual_comparison": visual_comparison,
    }
