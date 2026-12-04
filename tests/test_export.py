"""export: the coordinate file handed out (rows() is pure)."""

from __future__ import annotations

import math

import pytest

from gps_campaign.export import USABLE, decimal_year, isn2016, rows

MARK = {
    "site": "SP2T", "start": "2026-11-12T10:27:45", "quality": "agree",
    "lat": "64.010542969", "lon": "343.199023077", "h": "908.5487",
    "x": "2683280.0", "y": "-810179.9174", "z": "5711046.7286", "used": "SVIN+SVIE",
}  # fmt: skip
SITES = {"SP2T": {"aliases": ["p2t", "P2t"]}}


def test_unfixed_left_out_unless_asked() -> None:
    bad = {**MARK, "site": "SP5B", "quality": "unfixed"}
    assert [r["site"] for r in rows([MARK, bad], SITES)] == ["SP2T"]
    assert [r["site"] for r in rows([MARK, bad], SITES, include_unfixed=True)] == ["SP2T", "SP5B"]
    assert "unfixed" not in USABLE


def test_row_fields() -> None:
    (r,) = rows([MARK], SITES, sigma_mm=(4, 6, 12))
    assert r["field_name"] == "p2t"
    assert float(r["lon"]) == pytest.approx(-16.800976923)  # 0-360 normalised
    assert (r["sn_mm"], r["se_mm"], r["su_mm"]) == ("4", "6", "12")
    assert r["refs"] == "SVIN+SVIE"
    # ISN2016 (Lambert 2016): east Iceland ~ 2.8e6 E, 64.01 N ~ 1.9e5 N
    assert float(r["east_isn2016"]) == pytest.approx(2807546.527, abs=0.002)
    assert float(r["north_isn2016"]) == pytest.approx(191564.952, abs=0.002)


def test_plate_shift_is_the_motion_since_2016_5() -> None:
    xyz = (2683280.0, -810179.9174, 5711046.7286)
    ep = decimal_year(__import__("datetime").datetime(2026, 11, 12, 10, 27))
    e0, n0 = isn2016(xyz, ep)
    e1, n1 = isn2016(xyz, ep, "plate", "EURA")
    # EURA in Iceland ~ 15-20 mm/yr: 10.4 yr back -> 0.15-0.25 m, toward SW-S
    d = math.hypot(e0 - e1, n0 - n1)
    assert 0.15 < d < 0.25
    assert n1 < n0
    with pytest.raises(ValueError):
        isn2016(xyz, ep, "plate", None)
