"""End-to-end job pipeline: spec -> geometry -> QC -> repair -> exports -> report.

This is the single entry point used by the API, the CLI and the test suite, so
that what the tests measure is exactly what the user gets.

The pipeline records a timed, ordered STAGE LIST. Each stage either succeeds,
fails, or is skipped with a reason. Nothing is silently swallowed: a failing
stage produces a non-ok job and the report says which gate failed.

STAGES
    1  spec_validation      parameter sanity, ring-size resolution
    2  geometry             build the editable part assembly
    3  preparation          fuse into ONE manufacturing solid
    4  validation           mesh + B-rep checks on the fused solid
    5  interference         stone / prong / bearing / shank clearances
    6  physics              mass, inertia, centre of mass
    7  manufacturing        profile assessment (per process)
    8  repair               automated repair attempts (only if a gate failed)
    9  export               STEP / STL / 3MF / GLB / OBJ, each verified
   10  summary              release levels + honest gaps
"""
from __future__ import annotations

import json
import os
import tempfile
import time
import traceback

from ..cad import ring as ringmod
from ..cad import stones
from ..export import pipeline as ex
from ..geometry import validate as V
from ..manufacturing import prepare as prep
from ..manufacturing import profiles as mprof
from ..materials import library as matlib
from ..physics import properties as phys
from ..standards import ring_sizes


class StageTimer:
    def __init__(self):
        self.t0 = time.time()
        self.stages: list[dict] = []

    def stage(self, name: str, fn, *, required: bool = True, detail: str = ""):
        t0 = time.time()
        entry = {"stage": name, "status": "running", "ms": 0, "detail": detail,
                 "required": required, "started_utc": time.strftime("%H:%M:%S")}
        try:
            value = fn()
            entry["status"] = "ok"
            return value
        except Exception as exc:  # noqa: BLE001 - reported, never hidden
            entry["status"] = "error"
            entry["error"] = f"{type(exc).__name__}: {exc}"
            entry["traceback"] = traceback.format_exc(limit=6)
            if required:
                raise
            return None
        finally:
            entry["ms"] = int((time.time() - t0) * 1000)
            self.stages.append(entry)

    @property
    def elapsed(self) -> float:
        return time.time() - self.t0


# ---------------------------------------------------------------------------
# interference / clearance checks wired into validation
# ---------------------------------------------------------------------------
INTERFERENCE_LIMIT_MM3 = 0.05


def interference_report(assembly) -> dict:
    """Measured metal<->stone interpenetration, per pair.

    A true CAD assembly should have ZERO interpenetration: the seat is cut to the
    stone. Small positive values are tessellation noise (the meshes are
    approximations of the B-reps). The tolerance is therefore stated explicitly
    and compared, rather than claiming "no interference".
    """
    stones_parts = [p for p in assembly.parts if p.kind == "stone"]
    metal_parts = [p for p in assembly.parts
                   if p.kind in ("shank", "prong", "head_bearing", "bezel", "pave_seat")
                   and p.mesh is not None and p.mesh.tri_count]
    pairs = []
    worst = 0.0
    for s in stones_parts:
        if s.mesh is None or not s.mesh.tri_count:
            continue
        for m in metal_parts:
            r = V.interference_volume(m.mesh, s.mesh)
            vol = r.get("interference_volume_mm3") if r.get("ok") else None
            if vol is not None:
                worst = max(worst, vol)
            pairs.append({
                "stone": s.name, "metal": m.name,
                "interference_mm3": vol,
                "status": ("pass" if (vol is not None and vol <= INTERFERENCE_LIMIT_MM3)
                           else "fail"),
                "reason": r.get("reason"),
                "method": r.get("method", "manifold3d regularised boolean intersection"),
            })
    return {
        "ok": all(p["status"] == "pass" for p in pairs) if pairs else False,
        "tolerance_mm3": INTERFERENCE_LIMIT_MM3,
        "worst_mm3": round(worst, 5),
        "pairs": pairs,
        "note": ("A non-zero value below the tolerance is tessellation noise between "
                 "the faceted stone mesh and the B-rep metal; it is reported, not zeroed."),
    }


def clearance_report(assembly) -> dict:
    """Gap between the girdle and the metal it sits in (seat tightness)."""
    stones_parts = [p for p in assembly.parts if p.kind == "stone"]
    out = []
    for s in stones_parts:
        if s.mesh is None or not s.mesh.tri_count:
            continue
        lo, hi = s.mesh.bounds()
        out.append({"stone": s.name, "bounds_mm": [list(map(float, lo)), list(map(float, hi))]})
    return {"stones": out, "note": "bounds are tessellation bounds, not seat geometry"}


# ---------------------------------------------------------------------------
# repair loop
# ---------------------------------------------------------------------------
REPAIR_ACTIONS = {
    "wall_thickness": "increase radial thickness and/or band width",
    "manifold_solid": "re-fuse with a coarser tolerance / rebuild the shank",
    "prong_size": "increase the prong diameter",
    "max_thickness": "hollow the thick section with drain holes",
    "feature_size": "enlarge the smallest feature",
    "overhang": "re-orient the part or add supports (a process decision)",
}


def propose_repairs(assessment) -> list[dict]:
    """Map failed gates to concrete, parameterised repairs.

    These are PROPOSALS. The pipeline applies the ones it can express as
    parameter changes and re-measures; anything else is left to the engineer.
    """
    out = []
    for c in assessment.checks:
        if c.status not in ("fail", "warn"):
            continue
        action = REPAIR_ACTIONS.get(c.id)
        if c.id == "wall_thickness" and c.measured:
            need = (c.limit or 0) - c.measured.get("p01_mm", 0)
            out.append({
                "gate": c.id, "current": c.measured.get("p01_mm"), "limit": c.limit,
                "action": action, "delta_mm": round(max(0.0, need) + 0.05, 3),
                "parameter": "thickness_mm", "confidence": "high",
                "note": "a uniform thickness increase is the simplest fix; it changes the "
                        "outer silhouette, so the design intent must be re-checked",
            })
        elif c.id == "prong_size":
            out.append({"gate": c.id, "current": (c.measured or {}).get("worst_mm"),
                        "limit": c.limit, "action": action, "parameter": "prong_diameter_mm",
                        "delta_mm": 0.1, "confidence": "high",
                        "note": "thicker prongs must still clear the stone: re-run "
                                "interference after the change"})
        elif c.id in ("manifold_solid", "max_thickness", "feature_size", "overhang"):
            out.append({"gate": c.id, "action": action, "parameter": None,
                        "confidence": "low",
                        "note": "not automatically repairable by this system; "
                                "REQUIRES ENGINEERING REVIEW"})
    return out


def run_pipeline(spec_like, *, profile_id: str = "formlabs_castable_wax_resin_v1",
                 out_dir: str | None = None, sections: int = 48,
                 tess_tol: float = 0.03, repair: bool = True,
                 max_repair_rounds: int = 2, export_formats=("stl", "step", "glb", "3mf", "obj"),
                 progress=None) -> dict:
    spec = spec_like if isinstance(spec_like, ringmod.RingSpec) else ringmod.RingSpec(**spec_like)
    timers = StageTimer()
    warnings: list[str] = []
    out_dir = out_dir or tempfile.mkdtemp(prefix="jf_job_")
    os.makedirs(out_dir, exist_ok=True)

    def note(msg: str) -> None:
        warnings.append(msg)
        if progress:
            progress(msg)

    # 1 -------------------------------------------------------------------
    def _spec_validation():
        diam = spec.resolved_inner_diameter()
        size = spec.resolved_size()
        problems = []
        if diam < 10 or diam > 30:
            problems.append(f"inner diameter {diam:.2f} mm outside the supported 10-30 mm range")
        if spec.width_mm < 1.0 or spec.width_mm > 20:
            problems.append(f"band width {spec.width_mm} mm outside 1-20 mm")
        if spec.thickness_mm < 0.6 or spec.thickness_mm > 10:
            problems.append(f"band thickness {spec.thickness_mm} mm outside 0.6-10 mm")
        if spec.profile not in ringmod.PROFILES:
            problems.append(f"unknown profile {spec.profile!r}")
        if problems:
            raise ValueError("; ".join(problems))
        return {"inner_diameter_mm": round(diam, 3),
                "ring_size": {"label": getattr(size, "label", None),
                              "system": spec.size_system,
                              "value": spec.size_value},
                "tolerance_mm": ring_sizes.SIZE_TOLERANCE_MM,
                "profile": spec.profile, "setting": spec.setting}

    spec_info = timers.stage("spec_validation", _spec_validation)

    # 2 -------------------------------------------------------------------
    assembly = timers.stage("geometry", lambda: ringmod.build_ring(
        spec, sections=sections, tess_tol=tess_tol))

    # 3 -------------------------------------------------------------------
    prepared = timers.stage("preparation", lambda: prep.build_manufacturing_solid(
        assembly, tess_tol=tess_tol))
    prep_dict = prepared.to_dict() if hasattr(prepared, "to_dict") else dict(prepared)
    prep_ctx = {"ok": prep_dict["ok"], "mesh": prepared.mesh,
                "fused_parts": prep_dict["fused_parts"],
                "skipped_parts": prep_dict["skipped_parts"],
                "subtracted": prep_dict["subtracted"], "notes": prep_dict["notes"]}
    if not prep_dict["ok"]:
        note("manufacturing solid could NOT be fused into one valid body; "
             "process measurements below are indicative only")

    # 4 -------------------------------------------------------------------
    def _validation():
        if prepared.mesh is None:
            raise RuntimeError("no fused mesh to validate")
        mesh_rep = V.check_mesh(prepared.mesh)
        brep_rep = None
        if prepared.shape is not None:
            brep_rep = V.check_brep(prepared.shape)
        md = mesh_rep.to_dict()
        bd = brep_rep.to_dict() if brep_rep is not None else None
        return {"mesh": md, "brep": bd,
                "ok": bool(md["summary"]["valid"]),
                "brep_valid": bool(bd["summary"]["valid"]) if bd else False,
                "verdict": md["summary"]["verdict"],
                "brep_verdict": bd["summary"]["verdict"] if bd else "NOT_CHECKED"}

    validation = timers.stage("validation", _validation)

    # 5 -------------------------------------------------------------------
    interf = timers.stage("interference", lambda: interference_report(assembly),
                          required=False) or {}

    # 6 -------------------------------------------------------------------
    def _physics():
        lib = matlib.MaterialLibrary()
        return phys.assembly_properties(assembly, lib)

    physics = timers.stage("physics", _physics, required=False)

    # 7 -------------------------------------------------------------------
    def _assess(spec_used, asm):
        pr = prep.build_manufacturing_solid(asm, tess_tol=tess_tol)
        ctx = pr.to_dict()
        ctx["mesh"] = pr.mesh
        return mprof.assess(asm, profile_id, prepared=ctx)

    assessment = timers.stage("manufacturing", lambda: mprof.assess(
        mprof_assembly(assembly, prep_ctx), profile_id, prepared=prep_ctx))

    # 8 -------------------------------------------------------------------
    repair_log = {"attempted": False, "rounds": [], "applied": []}
    if repair and assessment.to_dict().get("overall") in ("fail", "warn"):
        repair_log["attempted"] = True
        spec_work = spec
        for rnd in range(max_repair_rounds):
            props = propose_repairs(assessment)
            auto = [p for p in props if p.get("parameter") and p["confidence"] == "high"]
            repair_log["rounds"].append({"round": rnd + 1, "proposals": props,
                                         "auto_appliable": len(auto)})
            if not auto:
                break
            changed = []
            for p in auto:
                if p["parameter"] == "thickness_mm":
                    spec_work = _replace(spec_work, thickness_mm=round(
                        min(10.0, spec_work.thickness_mm + p["delta_mm"]), 3))
                    changed.append(f"thickness_mm -> {spec_work.thickness_mm}")
                elif p["parameter"] == "prong_diameter_mm":
                    spec_work = _replace(spec_work, prong_diameter_mm=round(
                        spec_work.prong_diameter_mm + p["delta_mm"], 3))
                    changed.append(f"prong_diameter_mm -> {spec_work.prong_diameter_mm}")
                else:
                    continue
            if not changed:
                break
            repair_log["applied"].extend(changed)
            try:
                asm2 = ringmod.build_ring(spec_work, sections=sections, tess_tol=tess_tol)
                pr2 = prep.build_manufacturing_solid(asm2, tess_tol=tess_tol)
                ctx2 = pr2.to_dict()
                ctx2["mesh"] = pr2.mesh
                a2 = mprof.assess(mprof_assembly(asm2, ctx2), profile_id, prepared=ctx2)
                repair_log["rounds"][-1].update({
                    "changes": changed,
                    "after": {"overall": a2.to_dict().get("overall"),
                              "failing": [c.to_public()["id"] for c in a2.checks
                                          if c.status == "fail"]},
                })
                if a2.to_dict().get("overall") in ("pass", "requires_review", "warn"):
                    repair_log["resolved"] = True
                    assembly, spec_work = asm2, spec_work
                    prepared, spec = pr2, spec_work
                    prep_dict = pr2.to_dict()
                    prep_ctx = {"ok": prep_dict["ok"], "mesh": pr2.mesh,
                                "fused_parts": prep_dict["fused_parts"],
                                "skipped_parts": prep_dict["skipped_parts"],
                                "subtracted": prep_dict["subtracted"],
                                "notes": prep_dict["notes"]}
                    assessment = a2
                    mr = V.check_mesh(pr2.mesh).to_dict()
                    validation = {"mesh": mr, "brep": None,
                                  "ok": bool(mr["summary"]["valid"]),
                                  "brep_valid": False,
                                  "verdict": mr["summary"]["verdict"]}
                    break
            except Exception as exc:  # noqa: BLE001
                repair_log["rounds"][-1]["error"] = f"{type(exc).__name__}: {exc}"

    timers.stage("repair_evaluation", lambda: repair_log, required=False)

    # 9 -------------------------------------------------------------------
    exports: dict = {}

    def _export():
        res = {}
        for fmt in export_formats:
            path = os.path.join(out_dir, f"ring.{fmt}")
            try:
                if fmt == "stl":
                    r = ex.export_mesh_stl(prepared.mesh, path) if prepared.mesh else \
                        ex.export_stl(prepared.shape, path)
                elif fmt == "step":
                    r = ex.export_step(prepared.shape, path) if prepared.shape is not None \
                        else None
                    if r is None:
                        res[fmt] = {"verified": False, "reason": "no B-rep available"}
                        continue
                elif fmt == "glb":
                    r = ex.export_glb(assembly, path)
                elif fmt == "3mf":
                    r = ex.export_3mf(assembly, path)
                elif fmt == "obj":
                    r = ex.export_obj(assembly, path)
                else:
                    continue
                d = r.to_dict()
                d["path"] = path
                d["bytes"] = os.path.getsize(path) if os.path.exists(path) else 0
                res[fmt] = d
            except Exception as exc:  # noqa: BLE001
                res[fmt] = {"verified": False, "error": f"{type(exc).__name__}: {exc}"}
        return res

    exports = timers.stage("export", _export, required=False) or {}

    # 10 ------------------------------------------------------------------
    a_dict = assessment.to_dict()
    a_dict["overall"] = ("fail" if any(r.get("status") == "fail" for r in a_dict["rules"])
                         else ("warn" if any(r.get("status") in ("warn", "requires_review")
                                            for r in a_dict["rules"]) else "pass"))
    qc_pass = bool(validation and validation.get("ok"))
    summary = {
        "release_levels": _release_levels(
            spec_info=spec_info, validation=validation, interference=interf,
            assessment=a_dict, exports=exports, repair=repair_log),
        "qc_pass": qc_pass,
        "manufacturing_overall": a_dict.get("overall"),
        "honest_gaps": _honest_gaps(interf, a_dict, exports, repair_log),
    }
    timers.stage("summary", lambda: summary, required=False)

    report = {
        "ok": bool(qc_pass and prep_dict["ok"]),
        "spec": spec_info,
        "spec_public": spec.to_public(),
        "profile_id": profile_id,
        "stages": timers.stages,
        "elapsed_s": round(timers.elapsed, 2),
        "preparation": prep_dict,
        "validation": validation,
        "interference": _jsonable(interf),
        "physics": _jsonable(physics),
        "manufacturing": _jsonable(a_dict),
        "repair": _jsonable(repair_log),
        "exports": _jsonable(exports),
        "summary": summary,
        "warnings": warnings,
        "out_dir": out_dir,
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    with open(os.path.join(out_dir, "report.json"), "w") as fh:
        json.dump(report, fh, indent=2, default=str)
    return report


def mprof_assembly(assembly, prepared_ctx):
    """Assessment input: the fused solid IS the part being assessed.

    assess() looks at assembly.parts for prong diameters but at prepared["mesh"]
    for thickness, so the assembly must still be passed. We keep it as-is; this
    wrapper exists to make the coupling explicit and to record it in the report.
    """
    return assembly


def _replace(spec, **kw):
    from dataclasses import replace
    return replace(spec, **kw)


def _jsonable(o):
    try:
        json.dumps(o, default=str)
        return o
    except TypeError:
        return o


def _release_levels(*, spec_info, validation, interference, assessment, exports, repair) -> dict:
    """The five independent release gates. There is deliberately no single badge."""
    mesh_ok = bool(validation and validation.get("ok"))
    brep_ok = bool(validation and validation.get("brep_valid"))
    interf_ok = bool(interference.get("ok"))
    checks = {c["id"]: c["status"] for c in assessment.get("check", assessment.get("checks", []))}
    proc_ok = not any(s == "fail" for s in checks.values())
    exp = exports or {}
    exp_ok = all(v.get("verified") for v in exp.values() if isinstance(v, dict)) and bool(exp)
    return {
        "LEVEL_1_geometry_valid": {
            "passed": mesh_ok and brep_ok,
            "evidence": {"mesh_ok": mesh_ok, "brep_ok": brep_ok},
            "blocking": [] if mesh_ok and brep_ok else ["mesh or B-rep validation failed"],
        },
        "LEVEL_2_design_intent": {
            "passed": interf_ok,
            "evidence": {"interference_ok": interf_ok,
                         "worst_mm3": interference.get("worst_mm3")},
            "blocking": [] if interf_ok else ["metal/stone interference above tolerance"],
        },
        "LEVEL_3_manufacturable_for_profile": {
            "passed": proc_ok,
            "evidence": {"failed_gates": [k for k, v in checks.items() if v == "fail"]},
            "blocking": [] if proc_ok else [f"{k} failed" for k, v in checks.items()
                                            if v == "fail"],
        },
        "LEVEL_4_exports_verified": {
            "passed": exp_ok,
            "evidence": {k: v.get("verified") for k, v in exp.items() if isinstance(v, dict)},
            "blocking": [] if exp_ok else ["one or more exports failed verification"],
        },
        "LEVEL_5_production_release": {
            "passed": False,
            "evidence": {"human_approval": "not obtained"},
            "blocking": ["No human/qualified engineer has reviewed this design. This "
                         "system cannot grant production release."],
        },
        "note": "Levels are independent: a design can be geometrically valid (1) and "
                "exportable (4) while failing its manufacturing profile (3).",
    }


def _honest_gaps(interference, assessment, exports, repair) -> list[str]:
    gaps = []
    if not interference:
        gaps.append("interference could not be measured")
    a = assessment or {}
    for c in a.get("rules", a.get("checks", [])):
        if c.get("status") in ("fail", "warn", "requires_review", "not_applicable"):
            gaps.append(f"{c['id']}: {c['status']} - {c.get('details', '')}")
    for k, v in (exports or {}).items():
        if not isinstance(v, dict) or not v.get("verified"):
            gaps.append(f"export {k} unverified")
    if repair.get("attempted") and not repair.get("resolved"):
        gaps.append("automatic repair did not resolve every failing gate")
    return gaps


def _as_list(x):
    return x if isinstance(x, list) else [x]
