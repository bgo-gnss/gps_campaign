"""Coordinate file to hand out: a survey's final mark positions (BGÓ 2026-12-04).

``results/<area>_<date>_coords.csv`` from ``results/marks.csv``: one row per
mark, the mark itself (antenna height removed), IGb20 (≈ ITRF2020) at the
survey epoch as geodetic lat/lon/h (GRS80) and ECEF, plus ISN2016
(Lambert 2016, EPSG:8088) east/north, a realistic σ and the quality label.

ISN2016 follows gpscoord: by default the position of the survey day projected
(``epoch_shift="none"``: where the mark is now, in ISN2016 grid coordinates);
``"plate"`` first takes it back to ISN2016's epoch 2016.5 on the plate's
velocity (ITRF2014 model, the plate from sites.yaml ``plate``). Neither
applies the frame-realisation or deformation-model differences of LMÍ's
ISN2016; the header says which was used.

σ: track's formal σ (< 1 mm on 0.1–1 km) is not the accuracy. The default
5/5/10 mm (N/E/U) is the reference station's daily-solution scatter plus the
spread between references, as in onset_slip.py.
"""

from __future__ import annotations

import csv
import datetime as dt
from pathlib import Path
from typing import Any

import numpy as np

from gps_campaign.util import write_if_changed

#: qualities whose position is a fixed solution; "unfixed" is dm-level
USABLE = ("agree", "outlier", "single", "disagree", "checked")
ISN2016_EPOCH = 2016.5


def decimal_year(t: dt.datetime) -> float:
    y0 = dt.datetime(t.year, 1, 1)
    return t.year + (t - y0).total_seconds() / (dt.datetime(t.year + 1, 1, 1) - y0).total_seconds()


def isn2016(
    xyz: tuple[float, float, float], epoch: float, epoch_shift: str = "none", plate: str | None = None
) -> tuple[float, float]:
    """ISN2016 (east, north) [m] of an IGb20 ECEF position at ``epoch``."""
    from geofunc import local
    from geofunc.coords import transform

    p = np.asarray(xyz, float).reshape(1, 3)
    if epoch_shift == "plate":
        if not plate:
            raise ValueError("epoch_shift plate needs the plate (sites.yaml 'plate', e.g. EURA)")
        from geofunc.plates import plate_velocity

        v = plate_velocity(plate, p, frame="itrf2014").d.reshape(1, 3)
        p = p - v * (epoch - ISN2016_EPOCH)
    elif epoch_shift != "none":
        raise ValueError(f"epoch_shift {epoch_shift!r}: none or plate")
    g = local.ecef_to_geodetic(p)
    e, n, _ = transform(np.degrees(g.lon), np.degrees(g.lat), g.h, src="wgs84", dst="isn2016")
    return float(np.ravel(e)[0]), float(np.ravel(n)[0])


def rows(
    marks: list[dict[str, str]],
    sites: dict[str, Any],
    sigma_mm: tuple[float, float, float] = (5, 5, 10),
    include_unfixed: bool = False,
    epoch_shift: str = "none",
    plate: str | None = None,
    checked_sigma_h_mm: float = 10.0,
    no_up: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Export rows from marks.csv rows (pure: no files)."""
    out = []
    for m in marks:
        if m["quality"] not in USABLE and not include_unfixed:
            continue
        t = dt.datetime.fromisoformat(m["start"])
        hz = m["quality"] == "checked"  # horizontal only: no Up sigma
        up_bad = hz or m["site"] in (no_up or {})
        xyz = (float(m["x"]), float(m["y"]), float(m["z"]))
        ep = decimal_year(t)
        e, n = isn2016(xyz, ep, epoch_shift, plate)
        lon = (float(m["lon"]) + 180) % 360 - 180
        aliases = (sites.get(m["site"]) or {}).get("aliases") or [""]
        out.append(
            {
                "site": m["site"],
                "field_name": aliases[0],
                "epoch": t.strftime("%Y-%m-%dT%H:%M"),
                "epoch_yr": f"{ep:.4f}",
                "lat": f"{float(m['lat']):.9f}",
                "lon": f"{lon:.9f}",
                "h": f"{float(m['h']):.4f}",
                "x": f"{xyz[0]:.4f}",
                "y": f"{xyz[1]:.4f}",
                "z": f"{xyz[2]:.4f}",
                "east_isn2016": f"{e:.3f}",
                "north_isn2016": f"{n:.3f}",
                "sn_mm": f"{checked_sigma_h_mm if hz else sigma_mm[0]:g}",
                "se_mm": f"{checked_sigma_h_mm if hz else sigma_mm[1]:g}",
                "su_mm": "" if up_bad else f"{sigma_mm[2]:g}",
                "quality": m["quality"],
                "refs": m["used"],
            }
        )
    return out


def export(
    s: dict[str, Any],
    sigma_mm: tuple[float, float, float] = (5, 5, 10),
    include_unfixed: bool = False,
    epoch_shift: str = "none",
) -> Path:
    """Write results/<area>_<date>_coords.csv for survey ``s`` (campaign.load)."""
    res = s["dir"] / "results"
    marks = list(csv.DictReader(open(res / "marks.csv")))
    import yaml

    area_yaml = s["area_dir"] / "sites.yaml"
    area = yaml.safe_load(area_yaml.read_text()) if area_yaml.exists() else {}
    name = area.get("area", s["area_dir"].name)
    plate = area.get("plate")
    from gps_campaign.marks import checked_settings

    sig_h = checked_settings(s).get("sigma_h_mm", 10.0)
    from gps_campaign.marks import up_untrusted

    no_up = up_untrusted(s["area_dir"])
    rr = rows(marks, s["sites"], sigma_mm, include_unfixed, epoch_shift, plate, sig_h, no_up)
    dropped = sorted({m["site"] for m in marks} - {r["site"] for r in rr})
    if epoch_shift == "plate":
        isn = (
            f"ISN2016 east/north: taken back to {ISN2016_EPOCH} on the {plate} plate velocity "
            f"(ITRF2014 model), then projected (EPSG:8088)"
        )
    else:
        isn = (
            "ISN2016 east/north: the survey-day position projected (EPSG:8088), no epoch shift: "
            "absolute values differ from ISN2016 (fixed at 2016.5) by the motion since then (~0.2 m)"
        )
    head = [
        f"{name} {s['day']}: campaign GNSS mark coordinates, Veðurstofa Íslands (IMO)",
        "frame: IGb20 (ITRF2020) at the epoch of each occupation; lat/lon/h geodetic on GRS80 (ellipsoidal height)",
        "position of the mark (antenna height removed)",
        isn,
        "method: GAMIT/GLOBK with the daily network for the reference stations, then track (static, 1 Hz) "
        "against nearby continuous stations held at their same-day network position; refs = stations used",
        f"sigma: realistic {sigma_mm[0]:g}/{sigma_mm[1]:g}/{sigma_mm[2]:g} mm N/E/U (not the formal track sigma)",
        "quality: agree = >= 2 references agree; outlier = one reference left out; single = one fixed reference"
        + (
            f"; checked = HORIZONTAL ONLY (< 90 % fixed, confirmed by the GLOBK network solution; sigma {sig_h:g} mm, "
            "h and Up not reliable: su_mm empty)"
            if any(r["quality"] == "checked" for r in rr)
            else ""
        )
        + ("; unfixed = no fixed solution (dm level, do not use)" if include_unfixed else ""),
    ]
    for site, why in sorted(no_up.items()):
        if any(r["site"] == site for r in rr):
            head.append(f"{site}: Up not trusted (su_mm empty): {why}")
    if dropped:
        head.append(f"left out (no fixed solution): {', '.join(dropped)}")
    out = res / f"{name}_{s['day']}_coords.csv"
    with write_if_changed(out) as fh:
        fh.writelines(f"# {h}\n" for h in head)
        w = csv.DictWriter(fh, fieldnames=list(rr[0]) if rr else ["site"])
        w.writeheader()
        w.writerows(rr)
    print(f"export: {len(rr)} marks -> {out}" + (f" (left out: {', '.join(dropped)})" if dropped else ""))
    return out
