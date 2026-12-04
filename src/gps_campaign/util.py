"""Small shared helpers: shell runs, RINEX header reading, local NEU differences, ECEF to geodetic."""

from __future__ import annotations

import datetime as dt
import io
import math
import re
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any


def run(cmd: list[str] | str, **kw: Any) -> subprocess.CompletedProcess[str]:
    shell = isinstance(cmd, str)
    r = subprocess.run(cmd, shell=shell, text=True, capture_output=True, **kw)
    if r.returncode != 0:
        raise RuntimeError(f"{cmd if shell else ' '.join(map(str, cmd))}: exit {r.returncode}\n{r.stderr[-2000:]}")
    return r


def header(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    with open(path, errors="replace") as fh:
        for ln in fh:
            out.setdefault(ln[60:].strip(), ln[:60])
            if "END OF HEADER" in ln:
                break
    return out


def first_last(path: Path) -> tuple[dt.datetime, dt.datetime]:
    """Epochs of the first and last record of a RINEX 2 obs file."""
    epochs = []
    pat = re.compile(r"^ (\d\d) +(\d+) +(\d+) +(\d+) +(\d+) +(\d+\.\d+) +0")
    with open(path, errors="replace") as fh:
        for ln in fh:
            m = pat.match(ln)
            if m:
                y, mo, d, h, mi, sec = m.groups()
                epochs.append(dt.datetime(2000 + int(y), int(mo), int(d), int(h), int(mi), int(float(sec))))
    return epochs[0], epochs[-1]


def neu_diff(a: dict[str, Any], b: dict[str, Any]) -> tuple[float, float, float]:
    """a − b in local N, E, U [m] at a's position."""
    la, lo = math.radians(a["lat"]), math.radians(a["lon"])
    dx, dy, dz = a["x"] - b["x"], a["y"] - b["y"], a["z"] - b["z"]
    n = -math.sin(la) * math.cos(lo) * dx - math.sin(la) * math.sin(lo) * dy + math.cos(la) * dz
    e = -math.sin(lo) * dx + math.cos(lo) * dy
    u = math.cos(la) * math.cos(lo) * dx + math.cos(la) * math.sin(lo) * dy + math.sin(la) * dz
    return n, e, u


def xyz_to_llh(x: float, y: float, z: float) -> tuple[float, float, float]:
    """WGS84/GRS80 geodetic lat, lon [deg] and ellipsoidal height [m]."""
    a, f = 6378137.0, 1 / 298.257222101
    e2 = f * (2 - f)
    lon = math.atan2(y, x)
    p = math.hypot(x, y)
    lat = math.atan2(z, p * (1 - e2))
    for _ in range(6):
        n = a / math.sqrt(1 - e2 * math.sin(lat) ** 2)
        h = p / math.cos(lat) - n
        lat = math.atan2(z, p * (1 - e2 * n / (n + h)))
    return math.degrees(lat), math.degrees(lon), h


@contextmanager
def write_if_changed(path: Path) -> Iterator[io.StringIO]:
    """Write ``path`` only when its text changes, so file times mean
    something (``gps-campaign status``): a re-run that gives the same result
    leaves the file and its time alone."""
    buf = io.StringIO(newline="")
    yield buf
    text = buf.getvalue()
    if path.exists() and path.read_text(newline="") == text:
        return
    with open(path, "w", newline="") as fh:
        fh.write(text)
