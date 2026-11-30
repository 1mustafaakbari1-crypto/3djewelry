"""Triangle mesh core: analytic construction, measurement, topological checks.

Everything is millimetres. The class deliberately avoids hiding failures: every
check returns a value plus, where relevant, the offending element indices so the
inspector can point at real geometry.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np


@dataclass
class Mesh:
    vertices: np.ndarray                 # (n,3) float64
    faces: np.ndarray                    # (m,3) int64
    name: str = "mesh"
    metadata: dict = field(default_factory=dict)

    def __post_init__(self):
        self.vertices = np.asarray(self.vertices, dtype=np.float64).reshape(-1, 3)
        self.faces = np.asarray(self.faces, dtype=np.int64).reshape(-1, 3)

    # ---------------------------------------------------------------- basics
    def copy(self) -> "Mesh":
        return Mesh(self.vertices.copy(), self.faces.copy(), self.name, dict(self.metadata))

    @property
    def triangle_vertices(self) -> np.ndarray:
        return self.vertices[self.faces]

    def bounds(self) -> tuple[np.ndarray, np.ndarray]:
        if len(self.vertices) == 0:
            z = np.zeros(3)
            return z, z
        return self.vertices.min(axis=0), self.vertices.max(axis=0)

    def dimensions(self) -> np.ndarray:
        lo, hi = self.bounds()
        return hi - lo

    def area(self) -> float:
        tv = self.triangle_vertices
        return float(np.linalg.norm(np.cross(tv[:, 1] - tv[:, 0], tv[:, 2] - tv[:, 0]), axis=1).sum() / 2)

    def volume(self) -> float:
        """Signed volume via the divergence theorem (positive for outward normals)."""
        if len(self.faces) == 0:
            return 0.0
        tv = self.triangle_vertices
        return float(np.einsum("ij,ij->i", tv[:, 0], np.cross(tv[:, 1], tv[:, 2])).sum() / 6.0)

    def centroid(self) -> np.ndarray:
        """Volume centroid; falls back to area centroid for open meshes."""
        tv = self.triangle_vertices
        if len(tv) == 0:
            return np.zeros(3)
        vol = self.volume()
        if abs(vol) > 1e-12:
            cross = np.cross(tv[:, 1], tv[:, 2])
            tet = np.einsum("ij,ij->i", tv[:, 0], cross) / 6.0
            c = (tv.sum(axis=1) / 4.0)
            return (c * tet[:, None]).sum(axis=0) / vol
        w = np.linalg.norm(np.cross(tv[:, 1] - tv[:, 0], tv[:, 2] - tv[:, 0]), axis=1)
        return (tv.mean(axis=1) * w[:, None]).sum(axis=0) / max(w.sum(), 1e-12)

    def inertia_tensor(self, density: float = 1.0) -> np.ndarray:
        """Inertia tensor about the centroid for a uniform-density solid (g*mm^2)."""
        tv = self.triangle_vertices
        if len(tv) == 0:
            return np.zeros((3, 3))
        a, b, c = tv[:, 0], tv[:, 1], tv[:, 2]
        vol6 = np.einsum("ij,ij->i", a, np.cross(b, c))
        total = vol6.sum() / 6.0
        if abs(total) < 1e-15:
            return np.zeros((3, 3))
        # per-tetrahedron inertia about origin, summed then shifted (parallel axis)
        I = np.zeros((3, 3))
        for i in range(3):
            for j in range(3):
                term = (a[:, i] * a[:, j] + b[:, i] * b[:, j] + c[:, i] * c[:, j]
                        + (a[:, i] + b[:, i] + c[:, i]) * (a[:, j] + b[:, j] + c[:, j]) / 4.0)
                I[i, j] = (vol6 * term).sum() / 120.0 * density
        m = total * density
        c0 = self.centroid()
        shift = m * (np.dot(c0, c0) * np.eye(3) - np.outer(c0, c0))
        return I - shift

    # ------------------------------------------------------------ operations
    def transformed(self, matrix: np.ndarray, name: str | None = None) -> "Mesh":
        m = np.asarray(matrix, dtype=float)
        v = self.vertices @ m[:3, :3].T + m[:3, 3]
        return Mesh(v, self.faces.copy(), name or self.name, dict(self.metadata))

    def translated(self, vec, name: str | None = None) -> "Mesh":
        m = np.eye(4)
        m[:3, 3] = np.asarray(vec, dtype=float)
        return self.transformed(m, name)

    def scaled(self, factor: float, name: str | None = None) -> "Mesh":
        m = np.eye(4) * float(factor)
        m[3, 3] = 1.0
        return self.transformed(m, name)

    def rotated(self, axis: str, angle_deg: float, pivot=(0, 0, 0), name: str | None = None) -> "Mesh":
        a = math.radians(angle_deg)
        idx = {"x": 0, "y": 1, "z": 2}[axis.lower()]
        i, j = (idx + 1) % 3, (idx + 2) % 3
        r = np.eye(3)
        r[i, i] = r[j, j] = math.cos(a)
        r[i, j], r[j, i] = -math.sin(a), math.sin(a)
        p = np.asarray(pivot, dtype=float)
        m = np.eye(4)
        m[:3, :3] = r
        m[:3, 3] = p - r @ p
        return self.transformed(m, name)

    def mirrored(self, axis: int = 0, name: str | None = None) -> "Mesh":
        m = np.eye(4)
        m[axis, axis] = -1.0
        out = self.transformed(m, name)
        out.faces = out.faces[:, ::-1].copy()   # keep orientation outward
        return out

    def merged(self, others, name: str | None = None) -> "Mesh":
        """Concatenate meshes without welding (component identity is preserved)."""
        if isinstance(others, Mesh):
            others = [others]
        meshes = [self, *others]
        v = np.vstack([m.vertices for m in meshes])
        f = []
        off = 0
        for m in meshes:
            f.append(m.faces + off)
            off += len(m.vertices)
        return Mesh(v, np.vstack(f) if f else np.zeros((0, 3), dtype=np.int64),
                    name or self.name, dict(self.metadata))

    def weld(self, tol: float = 1e-7) -> "Mesh":
        if len(self.vertices) == 0:
            return self.copy()
        key = np.round(self.vertices / tol).astype(np.int64)
        _, first, inverse = np.unique(key, axis=0, return_index=True, return_inverse=True)
        remap = np.zeros(len(self.vertices), dtype=np.int64)
        remap[first] = np.arange(len(first))
        for old, new in enumerate(inverse.ravel()):
            remap[old] = new
        f = remap[self.faces]
        keep = (f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])
        return Mesh(self.vertices[first], f[keep], self.name, dict(self.metadata))

    # ------------------------------------------------------------ inspection
    def face_normals(self) -> np.ndarray:
        tv = self.triangle_vertices
        n = np.cross(tv[:, 1] - tv[:, 0], tv[:, 2] - tv[:, 0])
        ln = np.linalg.norm(n, axis=1, keepdims=True)
        return n / np.where(ln == 0, 1, ln)

    def vertex_normals(self) -> np.ndarray:
        fn = self.face_normals()
        vn = np.zeros_like(self.vertices)
        for k in range(3):
            np.add.at(vn, self.faces[:, k], fn)
        ln = np.linalg.norm(vn, axis=1, keepdims=True)
        return vn / np.where(ln == 0, 1, ln)

    def edges(self) -> tuple[np.ndarray, np.ndarray]:
        """Return (unique undirected edges, counts)."""
        e = np.vstack([self.faces[:, [0, 1]], self.faces[:, [1, 2]], self.faces[:, [2, 0]]])
        e = np.sort(e, axis=1)
        uniq, counts = np.unique(e, axis=0, return_counts=True)
        return uniq, counts

    def is_watertight(self) -> bool:
        if len(self.faces) == 0:
            return False
        _, counts = self.edges()
        return bool(np.all(counts == 2))

    def boundary_edges(self) -> np.ndarray:
        uniq, counts = self.edges()
        return uniq[counts == 1]

    def nonmanifold_edges(self) -> np.ndarray:
        uniq, counts = self.edges()
        return uniq[counts > 2]

    def degenerate_faces(self, eps: float = 1e-12) -> np.ndarray:
        tv = self.triangle_vertices
        cross = np.cross(tv[:, 1] - tv[:, 0], tv[:, 2] - tv[:, 0])
        area = np.linalg.norm(cross, axis=1) / 2
        return np.where(area <= eps)[0]

    def duplicate_faces(self) -> int:
        if len(self.faces) == 0:
            return 0
        s = np.sort(self.faces, axis=1)
        return int(len(s) - len(np.unique(s, axis=0)))

    def duplicate_vertices(self, tol: float = 1e-7) -> int:
        if len(self.vertices) == 0:
            return 0
        key = np.round(self.vertices / tol).astype(np.int64)
        return int(len(key) - len(np.unique(key, axis=0)))

    def euler_characteristic(self) -> int:
        e, _ = self.edges()
        return int(len(self.vertices) - len(e) + len(self.faces))

    def components(self) -> list[np.ndarray]:
        """Connected face groups (union-find over shared vertices)."""
        n = len(self.faces)
        if n == 0:
            return []
        parent = np.arange(len(self.vertices))

        def find(a):
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a

        def union(a, b):
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[rb] = ra

        for f in self.faces:
            union(f[0], f[1])
            union(f[1], f[2])
        roots = np.array([find(f[0]) for f in self.faces])
        groups = []
        for r in np.unique(roots):
            groups.append(np.where(roots == r)[0])
        return groups

    def self_intersections(self, sample: int | None = None) -> dict:
        """Triangle-triangle intersection count via trimesh (independent library)."""
        try:
            import trimesh
        except Exception:
            return {"available": False, "count": None,
                    "note": "trimesh not installed; self-intersection check unavailable"}
        tm = trimesh.Trimesh(vertices=self.vertices, faces=self.faces, process=False)
        try:
            pairs = tm.triangle_intersections if hasattr(tm, "triangle_intersections") else None
            if pairs is None:
                import trimesh.intersections as ti
                pairs = ti.triangle_pairs(tm) if hasattr(ti, "triangle_pairs") else None
            if pairs is None:
                return {"available": True, "count": None, "note": "no pair API"}
            return {"available": True, "count": int(len(pairs))}
        except Exception as exc:
            return {"available": True, "count": None, "note": f"failed: {exc}"}

    # ------------------------------------------------------------- topology
    def orient_consistently(self) -> "Mesh":
        """Flood-fill face winding so every shared edge is used in opposite
        directions, then make the enclosed volume positive.

        A shell built by hand (outer skin + inner skin + hole walls) is easy to
        get *locally* wrong; this repairs the global orientation deterministically
        and reports nothing it cannot verify - the caller still has to check
        watertightness afterwards.
        """
        faces = self.faces.copy()
        if len(faces) == 0:
            return self
        edge_use: dict[tuple[int, int], list[int]] = {}
        for fi, f in enumerate(faces):
            for a, b in ((f[0], f[1]), (f[1], f[2]), (f[2], f[0])):
                edge_use.setdefault((min(a, b), max(a, b)), []).append(fi)
        visited = np.zeros(len(faces), dtype=bool)
        for start in range(len(faces)):
            if visited[start]:
                continue
            visited[start] = True
            stack = [start]
            while stack:
                fi = stack.pop()
                f = faces[fi]
                for a, b in ((f[0], f[1]), (f[1], f[2]), (f[2], f[0])):
                    for other in edge_use.get((min(a, b), max(a, b)), ()):
                        if other == fi or visited[other]:
                            continue
                        g = faces[other]
                        # the neighbour must traverse this edge in reverse
                        same_dir = any(g[k] == a and g[(k + 1) % 3] == b for k in range(3))
                        if same_dir:
                            faces[other] = g[::-1]
                        visited[other] = True
                        stack.append(other)
        out = Mesh(self.vertices, faces, self.name, dict(self.metadata))
        if out.volume() < 0:
            out = Mesh(out.vertices, out.faces[:, ::-1].copy(), out.name, dict(out.metadata))
        return out

    def union(self, others, name: str | None = None) -> "Mesh":
        """Exact boolean union through manifold3d (independent library).

        Raises if manifold3d is unavailable or the result is not a single closed
        body, so a failed union can never masquerade as a fused solid.
        """
        import manifold3d as m3d
        group = [self] + ([others] if isinstance(others, Mesh) else list(others))
        acc = None
        for m in group:
            mm = m.weld(1e-6)
            man = m3d.Manifold(m3d.Mesh(
                vert_properties=np.asarray(mm.vertices, dtype=np.float32),
                tri_verts=np.asarray(mm.faces, dtype=np.uint32)))
            acc = man if acc is None else (acc + man)
        out = acc.to_mesh()
        verts = np.asarray(out.vert_properties, dtype=np.float64)
        faces = np.asarray(out.tri_verts, dtype=np.int64)
        merged = Mesh(verts, faces, name or (self.name + "_union"), {"boolean": "manifold3d"})
        merged = merged.weld(1e-7)
        if not merged.is_watertight():
            raise ValueError("union produced a non-watertight body")
        if merged.volume() < 0:
            merged = Mesh(merged.vertices, merged.faces[:, ::-1].copy(), merged.name)
        return merged

    def difference(self, cutter, name: str | None = None) -> "Mesh":
        """Exact boolean subtraction through manifold3d.

        Used to cut the openwork openings: removing grid cells instead leaves a
        one-cell staircase on every edge (measured 0.35 mm steps), which is not a
        manufacturing edge. A prism cutter produces the true superellipse boundary.
        """
        import manifold3d as m3d

        def to_manifold(m):
            mm = m.weld(1e-6)
            return m3d.Manifold(m3d.Mesh(
                vert_properties=np.asarray(mm.vertices, dtype=np.float32),
                tri_verts=np.asarray(mm.faces, dtype=np.uint32)))

        base = to_manifold(self)
        if isinstance(cutter, Mesh):
            cutter = [cutter]
        acc = None
        for c in cutter:
            cm = to_manifold(c)
            acc = cm if acc is None else (acc + cm)
        if acc is None:
            return self
        out = (base - acc).to_mesh()
        merged = Mesh(np.asarray(out.vert_properties, dtype=np.float64),
                      np.asarray(out.tri_verts, dtype=np.int64),
                      name or (self.name + "_cut"), {"boolean": "manifold3d difference"})
        merged = merged.weld(1e-7)
        if not merged.is_watertight():
            raise ValueError("difference produced a non-watertight body")
        if merged.volume() < 0:
            merged = Mesh(merged.vertices, merged.faces[:, ::-1].copy(), merged.name)
        return merged

    def to_trimesh(self):
        import trimesh
        return trimesh.Trimesh(vertices=self.vertices, faces=self.faces, process=False)

    def summary(self) -> dict:
        lo, hi = self.bounds()
        return {
            "name": self.name,
            "vertices": int(len(self.vertices)),
            "faces": int(len(self.faces)),
            "area_mm2": round(self.area(), 4),
            "volume_mm3": round(self.volume(), 4),
            "bbox_min": [round(float(x), 4) for x in lo],
            "bbox_max": [round(float(x), 4) for x in hi],
            "dimensions_mm": [round(float(x), 4) for x in self.dimensions()],
            "watertight": self.is_watertight(),
            "euler": self.euler_characteristic(),
            "components": len(self.components()),
        }


# ---------------------------------------------------------------------------
# Analytic primitives (all watertight by construction)
# ---------------------------------------------------------------------------
def ring_of_sections(sections: list[np.ndarray], closed: bool = True, cap: bool = False,
                     name: str = "loft") -> Mesh:
    """Loft through a list of equally-sized closed vertex rings (analytic sweep).

    Each section is an (k,3) array. Sections are joined with quads split into two
    triangles, wound so that normals point away from the section centroid path.
    """
    k = len(sections[0])
    n = len(sections)
    verts = np.vstack(sections)
    faces = []
    count = n if closed else n - 1
    for s in range(count):
        a = s * k
        b = ((s + 1) % n) * k
        for i in range(k):
            j = (i + 1) % k
            faces.append((a + i, a + j, b + j))
            faces.append((a + i, b + j, b + i))
    if cap:
        c0 = verts[:k].mean(axis=0)
        c1 = verts[-k:].mean(axis=0)
        i0 = len(verts)
        i1 = i0 + 1
        verts = np.vstack([verts, c0, c1])
        for i in range(k):
            j = (i + 1) % k
            faces.append((i0, j, i))
            faces.append((i1, (n - 1) * k + i, (n - 1) * k + j))
    mesh = Mesh(verts, np.array(faces, dtype=np.int64), name)
    if cap and mesh.volume() < 0:
        mesh.faces = mesh.faces[:, ::-1].copy()   # keep normals outward
    return mesh


def circle_points(radius: float, segments: int, plane: str = "xy", phase: float = 0.0) -> np.ndarray:
    a = np.linspace(0, 2 * math.pi, segments, endpoint=False) + phase
    if plane == "xy":
        return np.column_stack([radius * np.cos(a), radius * np.sin(a), np.zeros(segments)])
    if plane == "xz":
        return np.column_stack([radius * np.cos(a), np.zeros(segments), radius * np.sin(a)])
    return np.column_stack([np.zeros(segments), radius * np.cos(a), radius * np.sin(a)])


def tube(path: np.ndarray, radii, segments: int = 16, cap: bool = True, name: str = "tube") -> Mesh:
    """Sweep a circle of (possibly varying) radius along a polyline path.

    Uses parallel transport of the frame to avoid twisting. Radius may be a
    scalar or an array matching the path length.
    """
    path = np.asarray(path, dtype=float)
    n = len(path)
    r = np.full(n, float(radii)) if np.isscalar(radii) else np.asarray(radii, dtype=float)
    tangents = np.zeros_like(path)
    tangents[1:-1] = path[2:] - path[:-2]
    tangents[0] = path[1] - path[0]
    tangents[-1] = path[-1] - path[-2]
    tangents /= np.maximum(np.linalg.norm(tangents, axis=1, keepdims=True), 1e-12)
    # initial frame
    ref = np.array([0.0, 0.0, 1.0])
    if abs(np.dot(ref, tangents[0])) > 0.9:
        ref = np.array([1.0, 0.0, 0.0])
    normal = np.cross(tangents[0], ref)
    normal /= np.linalg.norm(normal)
    sections = []
    for i in range(n):
        if i > 0:
            # project previous normal onto the plane perpendicular to the new tangent
            normal = normal - np.dot(normal, tangents[i]) * tangents[i]
            ln = np.linalg.norm(normal)
            normal = normal / ln if ln > 1e-12 else np.array([1.0, 0.0, 0.0])
        binormal = np.cross(tangents[i], normal)
        ang = np.linspace(0, 2 * math.pi, segments, endpoint=False)
        pts = (path[i][None, :]
               + r[i] * (np.cos(ang)[:, None] * normal[None, :] + np.sin(ang)[:, None] * binormal[None, :]))
        sections.append(pts)
    return ring_of_sections(sections, closed=False, cap=cap, name=name)


def revolve_mesh(profile: np.ndarray, segments: int = 96, axis: str = "z", name: str = "revolve",
                 angle_deg: float = 360.0) -> Mesh:
    """Revolve a closed 2D profile [(r, z), ...] around the given axis."""
    prof = np.asarray(profile, dtype=float)
    if not np.allclose(prof[0], prof[-1]):
        prof = np.vstack([prof, prof[0]])
    ang = np.linspace(0, math.radians(angle_deg), segments, endpoint=angle_deg >= 359.999)
    verts = []
    for a in ang:
        c, s = math.cos(a), math.sin(a)
        if axis == "z":
            verts.append(np.column_stack([prof[:, 0] * c, prof[:, 0] * s, prof[:, 1]]))
        elif axis == "y":
            verts.append(np.column_stack([prof[:, 0] * c, prof[:, 1], prof[:, 0] * s]))
        else:
            verts.append(np.column_stack([prof[:, 1], prof[:, 0] * c, prof[:, 0] * s]))
    sections = [np.asarray(v) for v in verts]
    k = len(prof)
    verts_all = np.vstack(sections)
    faces = []
    nseg = len(ang) if angle_deg >= 359.999 else len(ang) - 1
    for s in range(nseg):
        a = s * k
        b = ((s + 1) % len(ang)) * k
        for i in range(k - 1):
            faces.append((a + i, a + i + 1, b + i + 1))
            faces.append((a + i, b + i + 1, b + i))
    mesh = Mesh(verts_all, np.array(faces, dtype=np.int64), name)
    mesh = mesh.weld(1e-7)
    if mesh.volume() < 0:
        mesh.faces = mesh.faces[:, ::-1].copy()
    return mesh


def prism(polygon: np.ndarray, height: float, base_z: float = 0.0, name: str = "prism") -> Mesh:
    """Extrude a closed 2D polygon (in XY) along +Z."""
    poly = np.asarray(polygon, dtype=float)[:, :2]
    if not np.allclose(poly[0], poly[-1]):
        poly = np.vstack([poly, poly[0]])
    k = len(poly) - 1
    bot = np.column_stack([poly[:k], np.full(k, base_z)])
    top = np.column_stack([poly[:k], np.full(k, base_z + height)])
    verts = np.vstack([bot, top])
    faces = []
    # side walls
    for i in range(k):
        j = (i + 1) % k
        faces.append((i, j, k + j))
        faces.append((i, k + j, k + i))
    # triangle-fan caps (k-gons are not valid glTF/STL primitives)
    for i in range(1, k - 1):
        faces.append((0, i + 1, i))                    # bottom, wound downward
        faces.append((k, k + i, k + i + 1))            # top

    mesh = Mesh(verts, np.array(faces, dtype=np.int64), name)
    if mesh.volume() < 0:
        mesh.faces = mesh.faces[:, ::-1].copy()
    return mesh


def merge_by_material(meshes: dict[str, Mesh]) -> Mesh:
    """Merge named component meshes, remembering which faces came from where."""
    names = list(meshes)
    out = meshes[names[0]].merged([meshes[n] for n in names[1:]], name="assembly")
    groups = {}
    off = 0
    v_off = 0
    for n in names:
        m = meshes[n]
        groups[n] = list(range(off, off + len(m.faces)))
        off += len(m.faces)
        v_off += len(m.vertices)
    out.metadata["face_groups"] = groups
    return out
