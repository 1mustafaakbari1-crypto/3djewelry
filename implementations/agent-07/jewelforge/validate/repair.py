"""Safe, auditable mesh repair.

Rules
-----
1. Never repair silently: every action appends a record with the defect, the
   method, what changed and the validation result afterwards.
2. Never delete small detail geometry to make a check pass. Contour-preserving
   operations only (weld, drop exact degenerates, fill holes below a size limit,
   unify normals).
3. The original mesh is kept; the repaired mesh is a new object.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..geometry.mesh import Mesh
from .checks import check_body, check_mesh


@dataclass
class RepairRecord:
    defect: str
    location: str
    method: str
    before: dict
    after: dict
    removed_faces: int = 0
    added_faces: int = 0
    notes: str = ""

    def as_dict(self) -> dict:
        return {
            "defect": self.defect, "location": self.location, "method": self.method,
            "removed_faces": self.removed_faces, "added_faces": self.added_faces,
            "before": self.before, "after": self.after, "notes": self.notes,
        }


@dataclass
class RepairSession:
    mesh_name: str
    original: Mesh
    records: list = field(default_factory=list)
    result: Mesh | None = None
    revalidation: dict | None = None

    def log(self, rec: RepairRecord) -> None:
        self.records.append(rec)

    def to_dict(self) -> dict:
        return {
            "mesh": self.mesh_name,
            "original": self.original.summary(),
            "result": (self.result or self.original).summary(),
            "repairs": [r.as_dict() for r in self.records],
            "revalidation": self.revalidation,
            "policy": "contour-preserving repairs only; original mesh preserved",
        }


def repair_mesh(mesh: Mesh, max_hole_edges: int = 200, unify: bool = True,
                name: str = "mesh") -> RepairSession:
    session = RepairSession(name, mesh)
    current = mesh.copy()
    current.name = name

    # 1. duplicate vertices (weld)
    dup = current.duplicate_vertices()
    if dup:
        before = current.summary()
        welded = current.weld(1e-6)
        session.log(RepairRecord(
            defect="duplicate_vertices", location="whole mesh",
            method="weld vertices closer than 1e-6 mm", before=before,
            after=welded.summary(), removed_faces=len(current.faces) - len(welded.faces)))
        current = welded

    # 2. degenerate triangles
    degen = current.degenerate_faces()
    if len(degen):
        before = current.summary()
        keep = np.setdiff1d(np.arange(len(current.faces)), degen)
        cleaned = Mesh(current.vertices, current.faces[keep], current.name, dict(current.metadata))
        session.log(RepairRecord(
            defect="degenerate_faces", location=f"{len(degen)} triangles",
            method="remove zero-area triangles", before=before, after=cleaned.summary(),
            removed_faces=len(degen)))
        current = cleaned

    # 3. duplicate faces
    if len(current.faces):
        s = np.sort(current.faces, axis=1)
        _, idx = np.unique(s, axis=0, return_index=True)
        if len(idx) < len(current.faces):
            before = current.summary()
            removed = len(current.faces) - len(idx)
            current = Mesh(current.vertices, current.faces[np.sort(idx)], current.name,
                           dict(current.metadata))
            session.log(RepairRecord(
                defect="duplicate_faces", location=f"{removed} triangles",
                method="keep first occurrence of each vertex triple", before=before,
                after=current.summary(), removed_faces=removed))

    # 4. holes (boundary loops) - fill only small ones
    boundary = current.boundary_edges()
    if len(boundary):
        before = current.summary()
        filled = _fill_holes(current, max_hole_edges)
        if len(filled.faces) != len(current.faces):
            session.log(RepairRecord(
                defect="open_boundary", location=f"{len(boundary)} boundary edges",
                method="fan-fill closed boundary loops (max hole size limit)",
                before=before, after=filled.summary(),
                added_faces=len(filled.faces) - len(current.faces),
                notes="holes larger than the limit are left open and reported"))
            current = filled

    # 5. normal orientation
    if unify and current.volume() < 0:
        before = current.summary()
        current.faces = current.faces[:, ::-1].copy()
        session.log(RepairRecord(
            defect="inverted_normals", location="whole mesh",
            method="reverse triangle winding", before=before, after=current.summary(),
            notes="signed volume was negative"))

    # 6. revalidate
    session.result = current
    checks = [r.as_dict() for r in check_body(current, name)]
    summary = check_mesh(current, name)
    session.revalidation = {
        "checks": checks,
        "failing": [c["id"] for c in checks if c["status"] == "FAIL"],
        "verdict": summary["verdict"],
        "summary": summary["summary"],
        "note": "revalidation runs on the repaired mesh, not on the original",
    }
    return session


def _boundary_loops(mesh: Mesh) -> list[list[int]]:
    b = mesh.boundary_edges()
    if len(b) == 0:
        return []
    adj: dict[int, list[int]] = {}
    for a, c in b:
        adj.setdefault(int(a), []).append(int(c))
        adj.setdefault(int(c), []).append(int(a))
    visited_edges = set()
    loops = []
    for start in list(adj):
        if all(tuple(sorted((start, n))) in visited_edges for n in adj[start]):
            continue
        loop = [start]
        prev, cur = None, start
        while True:
            nxts = [n for n in adj[cur] if n != prev]
            if not nxts:
                break
            nxt = nxts[0]
            edge = tuple(sorted((cur, nxt)))
            if edge in visited_edges:
                break
            visited_edges.add(edge)
            prev, cur = cur, nxt
            if cur == start:
                break
            loop.append(cur)
            if len(loop) > 100000:
                break
        if len(loop) >= 3:
            loops.append(loop)
    return loops


def _fill_holes(mesh: Mesh, max_hole_edges: int) -> Mesh:
    loops = _boundary_loops(mesh)
    if not loops:
        return mesh
    verts = mesh.vertices.tolist()
    faces = mesh.faces.tolist()
    for loop in loops:
        if len(loop) > max_hole_edges:
            continue
        if len(loop) == 3:
            faces.append([loop[0], loop[2], loop[1]])
            continue
        # fan from the loop centroid to keep the patch local (no long slivers)
        c = np.mean([verts[i] for i in loop], axis=0)
        ci = len(verts)
        verts.append(c.tolist())
        for i in range(len(loop)):
            faces.append([ci, loop[(i + 1) % len(loop)], loop[i]])
    return Mesh(np.array(verts), np.array(faces, dtype=np.int64), mesh.name, dict(mesh.metadata))
