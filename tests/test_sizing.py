import pytest
from jf import sizing


def test_iso_identity():
    s = sizing.resolve("iso", 54)
    assert abs(s.inner_circumference_mm - 54.0) < 1e-9
    assert abs(s.inner_diameter_mm - 54 / 3.141592653589793) < 1e-9


def test_us_linear_formula():
    assert abs(sizing.us_to_circumference(7) - 54.35) < 1e-9
    assert abs(sizing.circumference_to_us(54.35) - 7.0) < 1e-9


@pytest.mark.parametrize("us,circ,dia", [(4, 46.8, 14.9), (5, 49.3, 15.7), (7, 54.4, 17.3),
                                        (10, 62.1, 19.8)])
def test_published_reference_rows(us, circ, dia):
    s = sizing.resolve("us", us)
    assert abs(s.inner_circumference_mm - circ) < 0.6
    assert abs(s.inner_diameter_mm - dia) < 0.25


def test_reference_table_report_passes():
    r = sizing.reference_table_report()
    assert r["pass_circumference_tol_0_6mm"]
    assert r["pass_diameter_tol_0_25mm"]


def test_uk_roundtrip():
    for uk in ("J", "N", "P 1/2"):
        c = sizing.uk_to_circumference(uk)
        assert sizing.circumference_to_uk(c) == (uk if "1/2" in uk else uk)


def test_impossible_size_rejected():
    with pytest.raises(ValueError):
        sizing.resolve("circumference", 5.0)   # 5 mm ring
    with pytest.raises(ValueError):
        sizing.resolve("circumference", 500.0)


def test_systems_agree():
    """US 7, ISO 54 and UK N must describe nearly the same ring."""
    us = sizing.resolve("us", 7).inner_circumference_mm
    iso = sizing.resolve("iso", 54).inner_circumference_mm
    uk = sizing.resolve("uk", "N").inner_circumference_mm
    assert abs(us - iso) < 0.6
    assert abs(us - uk) < 0.6
