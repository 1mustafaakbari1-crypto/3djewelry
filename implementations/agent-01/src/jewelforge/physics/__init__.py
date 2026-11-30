"""Physics & engineering simulation layer for JewelForge Industrial."""

from .mass import compute_mass_properties
from .mechanics import (
    compute_assembly_clearance,
    compute_optical_physics,
    compute_thermal_and_casting_physics,
    run_full_physics_analysis,
    solve_ring_shank_curved_beam,
    solve_tapered_prong_fea,
)

__all__ = [
    "compute_mass_properties",
    "compute_assembly_clearance",
    "compute_optical_physics",
    "compute_thermal_and_casting_physics",
    "run_full_physics_analysis",
    "solve_ring_shank_curved_beam",
    "solve_tapered_prong_fea",
]
