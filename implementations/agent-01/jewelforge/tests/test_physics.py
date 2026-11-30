"""Physics tests: closed-form validation of the mechanics models."""
from __future__ import annotations

import math
import unittest

import numpy as np

from core.physics import statics as S
from core.physics import properties as P
from core.geometry.mesh import MeshData
from tests.test_utils import assert_close


class TestBandBending(unittest.TestCase):
    def test_matches_closed_form(self):
        r = S.ring_band_bending(inner_diameter_mm=17.3, width_mm=2.2, thickness_mm=1.6,
                                youngs_modulus_gpa=80.0, force_n=10.0)
        R = 17.3 / 2 + 0.8
        I = 2.2 * 1.6 ** 3 / 12
        E = 80000.0
        expected = 0.1488 * 10.0 * R ** 3 / (E * I)
        assert_close(r.deflection_mm, expected, rel=1e-4, msg="ring deflection")

    def test_deflection_scales_with_thickness_cubed(self):
        # The centroidal radius R = d/2 + t/2 changes with thickness, so this is
        # NOT a pure t^3 law; verify against the closed form evaluated directly.
        a = S.ring_band_bending(inner_diameter_mm=17.3, width_mm=2.2, thickness_mm=1.6,
                                youngs_modulus_gpa=80.0, force_n=10.0)
        b = S.ring_band_bending(inner_diameter_mm=17.3, width_mm=2.2, thickness_mm=3.2,
                                youngs_modulus_gpa=80.0, force_n=10.0)
        def closed(d, b_, t_):
            R = d / 2 + t_ / 2
            I = b_ * t_ ** 3 / 12
            return 0.1488 * 10.0 * R ** 3 / (80000.0 * I)
        assert_close(a.deflection_mm, closed(17.3, 2.2, 1.6), rel=1e-4)
        assert_close(b.deflection_mm, closed(17.3, 2.2, 3.2), rel=1e-4)
        self.assertGreater(a.deflection_mm / b.deflection_mm, 6.0)   # ~6.27 measured: R grows with t, so not a pure t^3 law


class TestProng(unittest.TestCase):
    def test_constant_section_reduces_to_euler_bernoulli(self):
        L, d, E = 3.0, 0.85, 80000.0
        r = S.prong_cantilever(length_mm=L, base_diameter_mm=d, tip_diameter_mm=d,
                               youngs_modulus_gpa=E / 1000.0, force_n=2.0)
        I = math.pi * d ** 4 / 64.0
        expected = 2.0 * L ** 3 / (3 * E * I)
        assert_close(r.tip_deflection_mm, expected, rel=2e-3, msg="prong deflection")

    def test_tapered_prong_is_more_compliant(self):
        straight = S.prong_cantilever(length_mm=3, base_diameter_mm=0.85,
                                     tip_diameter_mm=0.85, youngs_modulus_gpa=80)
        tapered = S.prong_cantilever(length_mm=3, base_diameter_mm=0.85,
                                     tip_diameter_mm=0.6, youngs_modulus_gpa=80)
        self.assertGreater(tapered.tip_deflection_mm, straight.tip_deflection_mm)

    def test_stress_ratio_requires_yield_data(self):
        out = S.gate_stress_ratio(120.0, None)
        self.assertIsNone(out["ratio"])
        self.assertIn("UNKNOWN", out["verdict"])
        out2 = S.gate_stress_ratio(120.0, 200.0)
        self.assertAlmostEqual(out2["ratio"], 0.6, places=4)


class TestThermal(unittest.TestCase):
    def test_expansion(self):
        r = S.thermal_expansion(length_mm=17.3, alpha_per_K=13.9e-6, delta_t_k=50.0)
        assert_close(r["expansion_mm"], 13.9e-6 * 17.3 * 50, rel=1e-4)

    def test_ring_size_change_is_small_but_real(self):
        r = S.ring_thermal_size_change(inner_diameter_mm=17.3, alpha_per_K=13.9e-6,
                                       delta_t_k=40.0)
        self.assertGreater(r["expansion_mm"], 0.005)
        self.assertLess(r["expansion_mm"], 0.05)


class TestMeshMassProperties(unittest.TestCase):
    def test_unit_cube_volume_and_inertia(self):
        # a 10 mm cube: volume 1000 mm^3, mass at 1 g/cm^3 = 1 g
        v = np.array([[0, 0, 0], [10, 0, 0], [10, 10, 0], [0, 10, 0],
                      [0, 0, 10], [10, 0, 10], [10, 10, 10], [0, 10, 10]], float)
        f = np.array([[0, 2, 1], [0, 3, 2],          # bottom (-z)
                      [4, 5, 6], [4, 6, 7],          # top (+z)
                      [0, 1, 5], [0, 5, 4],          # y=0
                      [1, 2, 6], [1, 6, 5],          # x=10
                      [2, 3, 7], [2, 7, 6],          # y=10
                      [3, 0, 4], [3, 4, 7]], np.int32)  # x=0
        m = MeshData(v, f)
        props = P.mesh_inertia(m, 0.001)   # g/mm^3 => 1 g/cm^3
        assert_close(props["volume_mm3"], 1000.0, rel=1e-9, msg="cube volume")
        assert_close(props["mass_g"], 1.0, rel=1e-9, msg="cube mass")
        for k in ("Ixx", "Iyy", "Izz"):
            # solid cube: I = m (a^2 + a^2)/12 = 1*(100+100)/12 g*mm^2
            assert_close(props["inertia_g_mm2"][k], 200.0 / 12.0, rel=1e-3, msg=k)
        for k in ("Ixy", "Ixz", "Iyz"):
            self.assertAlmostEqual(props["inertia_g_mm2"][k], 0.0, places=4)
        assert_close(props["centre_of_mass_mm"][0], 5.0, rel=1e-9)
        assert_close(props["centre_of_mass_mm"][2], 5.0, rel=1e-9)

    def test_sphere_inertia(self):
        # icosphere approximation of a 10 mm radius sphere
        import trimesh
        tm = trimesh.creation.icosphere(subdivisions=5, radius=10.0)
        m = MeshData(np.asarray(tm.vertices), np.asarray(tm.faces))
        props = P.mesh_inertia(m, 0.001)
        vol_exact = 4 / 3 * math.pi * 1000
        assert_close(props["volume_mm3"], vol_exact, rel=1e-3, msg="sphere volume")
        # solid sphere I = 2/5 m r^2
        m_g = props["mass_g"]
        assert_close(props["inertia_g_mm2"]["Izz"], 0.4 * m_g * 100, rel=5e-3, msg="sphere I")


if __name__ == "__main__":
    unittest.main()
