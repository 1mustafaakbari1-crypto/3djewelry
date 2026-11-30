"""Every export must survive an independent read-back before it is 'verified'."""
import json, math, tempfile, unittest
from pathlib import Path
from jewelforge.cad.ring import RingSpec, build_ring
from jewelforge import export as X

class Exports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.asm = build_ring(RingSpec(head="solitaire", carat=1.0))
        cls.tmp = Path(tempfile.mkdtemp(prefix="jf_test_"))
        cls.metal = cls.asm.metal_mesh()

    def test_stl_round_trip(self):
        p = self.tmp / "m.stl"
        w = X.write_stl(self.metal, p)
        r = X.read_stl(p)
        self.assertTrue(r["ok"], r)
        self.assertTrue(r["bytes"] == r["expected_bytes"], "STL size does not match its header")
        # STL stores float32, so geometry is compared through the bounding box
        import numpy as np
        lo, hi = self.metal.bounds()
        self.assertTrue(np.allclose(r["bbox_min"], lo, atol=0.01), (r["bbox_min"], lo))
        self.assertTrue(np.allclose(r["bbox_max"], hi, atol=0.01), (r["bbox_max"], hi))

    def test_obj_with_mtl(self):
        p = self.tmp / "m.obj"
        X.write_obj(self.metal, p)
        self.assertTrue((self.tmp / "m.mtl").exists())
        r = X.read_obj(p)
        self.assertEqual(r["vertices"] , len(self.metal.vertices))
        self.assertEqual(r["faces"], len(self.metal.faces))

    def test_glb_has_materials_and_transmission(self):
        p = self.tmp / "m.glb"
        info = X.write_glb(self.asm, p)
        r = X.read_glb(p)
        self.assertTrue(r["magic_ok"])
        self.assertTrue(r["length_ok"])
        self.assertGreaterEqual(r["meshes"], 2, "metal + stone meshes expected")
        self.assertIn("gold_18k_yellow", r["materials"])
        self.assertIn("diamond", r["materials"])
        self.assertIn("KHR_materials_transmission", r["extensions"])
        self.assertEqual(r["units"], "millimetres")

    def test_3mf_is_a_valid_package(self):
        p = self.tmp / "m.3mf"
        X.write_3mf(self.asm, p)
        r = X.read_3mf(p)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["unit"], "millimeter")
        self.assertGreater(r["triangles"], 100)
        self.assertIn("3D/3dmodel.model", r["parts"])

    def test_step_round_trip_volume(self):
        p = self.tmp / "m.step"
        info = X.write_step(self.asm, p)
        self.assertTrue(info["ok"], info)
        r = X.read_step(p)
        self.assertTrue(r["readable"])
        self.assertGreater(r["solids"], 0)
        if r.get("volume_mm3"):
            self.assertAlmostEqual(r["volume_mm3"], info["volume_mm3"],
                                   delta=0.01 * info["volume_mm3"])

    def test_manufacturing_stl_contains_metal_only(self):
        p = self.tmp / "metal_only.stl"
        X.write_stl(self.metal, p, header="metal only")
        r = X.read_stl(p)
        full = self.tmp / "full.stl"
        X.write_stl(self.asm.merged_mesh(), full)
        r_full = X.read_stl(full)
        # compare geometry, not file size: the fused metal body and the per-component
        # view are tessellated at different tolerances, so a byte comparison measures
        # the tessellator, not the content. What matters is that the pattern file holds
        # exactly the metal body and stops below the stones.
        self.assertEqual(r["triangles"], len(self.metal.faces))
        self.assertLess(r["bbox_max"][1], r_full["bbox_max"][1],
                        "crown must sit above the metal in the full assembly")
        gems = self.asm.gem_mesh()
        self.assertGreater(len(gems.faces), 0)
        self.assertGreater(gems.bounds()[1][1], self.metal.bounds()[1][1],
                           "the test is vacuous if the stones do not rise above the metal")

if __name__ == "__main__":
    unittest.main()
