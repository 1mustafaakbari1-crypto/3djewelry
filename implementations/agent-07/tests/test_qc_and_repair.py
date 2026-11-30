"""The checkers must FAIL on bad geometry. A validator that only ever says PASS
is indistinguishable from a validator that does nothing."""
import unittest
import numpy as np
from jewelforge.geometry.mesh import Mesh
from jewelforge.validate.checks import check_mesh
from jewelforge.validate.repair import repair_mesh

CUBE_V = np.array([[0,0,0],[10,0,0],[10,10,0],[0,10,0],
                   [0,0,10],[10,0,10],[10,10,10],[0,10,10]], float)
CUBE_F = np.array([[0,2,1],[0,3,2],[4,5,6],[4,6,7],[0,1,5],[0,5,4],
                   [1,2,6],[1,6,5],[2,3,7],[2,7,6],[3,0,4],[3,4,7]])
# CUBE_F is inward in places; the good cube is the one that passes.
def good_cube():
    m = Mesh(CUBE_V.copy(), CUBE_F.copy(), name="cube")
    if m.volume() < 0:
        m = Mesh(CUBE_V.copy(), CUBE_F[:, ::-1].copy(), name="cube")
    return m

def status(res, cid):
    for c in res["checks"]:
        if c["id"] == cid:
            return c["status"]
    raise KeyError(cid)

class CheckerDetectsDefects(unittest.TestCase):
    def setUp(self):
        self.good = good_cube()
        base = check_mesh(self.good, "cube")
        self.assertEqual(base["verdict"], "PASS", base["checks"])

    def test_hole_is_detected(self):
        bad = Mesh(CUBE_V.copy(), CUBE_F[:-1].copy(), name="holed")
        if bad.volume() < 0:
            bad = Mesh(CUBE_V.copy(), CUBE_F[:-1][:, ::-1].copy(), name="holed")
        res = check_mesh(bad, "holed")
        self.assertEqual(status(res, "watertight"), "FAIL")
        self.assertGreater(len(bad.boundary_edges()), 0)
        self.assertEqual(res["verdict"], "FAIL")

    def test_inverted_normals_are_detected(self):
        m = good_cube()
        bad = Mesh(m.vertices, m.faces[:, ::-1], name="inverted")
        res = check_mesh(bad, "inverted")
        self.assertEqual(status(res, "normal_orientation"), "FAIL")
        self.assertLess(bad.volume(), 0)

    def test_thin_wall_is_detected(self):
        # 0.2 mm slab: below the 0.4 mm floor
        thin = Mesh(np.array([[0,0,0],[20,0,0],[20,20,0],[0,20,0],
                              [0,0,0.2],[20,0,0.2],[20,20,0.2],[0,20,0.2]], float),
                    CUBE_F.copy(), name="thin")
        if thin.volume() < 0:
            thin = Mesh(thin.vertices, thin.faces[:, ::-1], name="thin")
        res = check_mesh(thin, "thin", min_wall_mm=0.4)
        self.assertEqual(status(res, "wall_thickness"), "FAIL")
        ev = [c for c in res["checks"] if c["id"] == "wall_thickness"][0]["evidence"]
        # The distribution is bimodal by design: a ray entering through a thin
        # face crosses the thin dimension, one entering a 20 mm side face crosses
        # 20 mm of material. The thin dimension is what the floor is about, so
        # p05 / min are the meaningful statistics here - not the median.
        self.assertAlmostEqual(ev["min_mm"], 0.2, delta=0.02)
        self.assertLess(ev["p05_mm"], 0.4)

    def test_unit_error_is_detected(self):
        # a model in metres must not pass as millimetres
        huge = good_cube().scaled(1000.0)
        self.assertEqual(status(check_mesh(huge, "metres"), "model_scale"), "FAIL")

    def test_millimetre_detail_is_not_flagged(self):
        # regression: a 1 mm pavé stone is valid geometry, not a unit error
        small = good_cube().scaled(0.1)   # 1 mm cube
        self.assertEqual(status(check_mesh(small, "1mm"), "model_scale"), "PASS")

    def test_degenerate_face_is_detected(self):
        verts = np.vstack([self.good.vertices, [[5, 5, 5]]])
        faces = np.vstack([self.good.faces, [[0, 0, 8]]])
        res = check_mesh(Mesh(verts, faces, name="degen"), "degen")
        self.assertEqual(status(res, "degenerate_faces"), "FAIL")

class RepairIsAuditable(unittest.TestCase):
    def test_hole_is_repaired_and_revalidated(self):
        bad = Mesh(CUBE_V.copy(), CUBE_F.copy(), name="holed")
        if bad.volume() < 0:
            bad = Mesh(CUBE_V.copy(), CUBE_F[:, ::-1].copy(), name="holed")
        bad = Mesh(bad.vertices, bad.faces[:-1].copy(), name="holed")
        before = check_mesh(bad, "holed")
        self.assertEqual(before["verdict"], "FAIL")
        out = repair_mesh(bad)
        rec = out.to_dict()
        self.assertTrue(rec["repairs"], "no repair was recorded")
        self.assertEqual(rec["original"]["watertight"], False)
        self.assertEqual(rec["result"]["watertight"], True)
        self.assertEqual(rec["revalidation"]["verdict"], "PASS")
        # the original object is preserved
        self.assertFalse(bad.is_watertight())

    def test_clean_mesh_is_not_modified(self):
        good = good_cube()
        out = repair_mesh(good)
        self.assertEqual(out.records, [])
        self.assertEqual(out.result.faces.shape, good.faces.shape)

if __name__ == "__main__":
    unittest.main()
