"""Shared helpers: positions a known local N/E/U offset from a base point."""

from __future__ import annotations

import math
from typing import Any

import pytest

from gps_campaign.util import xyz_to_llh

#: SP2T 2026 (Svínafellsheiði), ECEF [m]
BASE = (2683280.0, -810179.9174, 5711046.7286)


def offset(n: float, e: float, u: float, base: tuple[float, float, float] = BASE) -> dict[str, Any]:
    """A point ``n, e, u`` metres from ``base`` (local frame at base), with
    x/y/z and lat/lon like a marks.csv / coords.csv row."""
    lat, lon, _ = xyz_to_llh(*base)
    la, lo = math.radians(lat), math.radians(lon)
    dx = -math.sin(la) * math.cos(lo) * n - math.sin(lo) * e + math.cos(la) * math.cos(lo) * u
    dy = -math.sin(la) * math.sin(lo) * n + math.cos(lo) * e + math.cos(la) * math.sin(lo) * u
    dz = math.cos(la) * n + math.sin(la) * u
    x, y, z = base[0] + dx, base[1] + dy, base[2] + dz
    plat, plon, _ = xyz_to_llh(x, y, z)
    return {"x": x, "y": y, "z": z, "lat": plat, "lon": plon}


@pytest.fixture
def at() -> Any:
    return offset
