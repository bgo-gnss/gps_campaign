"""Slip of the campaign marks since a landslide onset (BGÓ 2026-12-02).

Method (as Hooper et al. 2011, doi:10.1038/ngeo1269): every mark is assumed to
follow the mean background trajectory of the continuous landslide stations
(their stored detrend curves: plate + line + seasonal + steps, itrf14 records)
until the onset; the curve is put through the mark's first survey, and both
surveys are detrended with it (first = 0). The second survey's residual is the
motion since the onset: a line from (onset, 0) through it gives the rate.

    gps-campaign slip svinafellsheidi/2019-08-08 svinafellsheidi/2026-11-12 \
        --event svinafellsheidi-2026-09-landslide      # -> <area>/events/<id>/
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
from geo_dataread.station_catalog import plate_velocity_neu  # noqa: E402
from gps_analysis.detrend import evaluate_record  # noqa: E402

from gps_campaign.analysis import Analysis  # noqa: E402
from gps_campaign.marks import HORIZONTAL_ONLY, MOTION, checked_settings, up_untrusted  # noqa: E402
from gps_campaign.util import (
    neu_diff,  # noqa: E402
    write_if_changed,
)

CFG = Path.home() / ".config/gpsconfig"


def fyear(d: dt.datetime) -> float:
    y0 = dt.datetime(d.year, 1, 1)
    return d.year + (d - y0).total_seconds() / (dt.datetime(d.year + 1, 1, 1) - y0).total_seconds()


def background(stations: list[str], frame: str = "itrf14") -> dict[str, callable]:
    """Per station t -> NEU [mm] of its trajectory: plate velocity of the frame
    + the stored lineperiodic record (plate removed)."""
    doc = json.load(open(CFG / f"detrend_params.{frame}.json"))
    recs = doc.get("stations", doc)
    ref = {"itrf14": "ITRF2014", "itrf20": "ITRF2020"}[frame]
    out = {}
    for s in stations:
        rec = recs[s]
        v = plate_velocity_neu(s, reference=ref) * 1000  # mm/yr

        def f(t: float, rec=rec, v=v) -> np.ndarray:
            return v * t + evaluate_record(rec, [t])[:, 0]

        out[s] = f
    return out


def pos_series(s: str, frame: str) -> dict[str, np.ndarray]:
    """YYYYMMDD -> dN dE dU [mm] of the station's .pos (sigma < 15 mm)."""
    d = {}
    for ln in open(Path.home() / f"gps-data/pos/{s}.imo.24hr_{frame}.pos"):
        p = ln.split()
        if len(p) > 20 and p[0].isdigit() and len(p[0]) == 8 and max(float(v) for v in p[18:21]) < 0.015:
            d[p[0]] = np.array([float(v) for v in p[15:18]]) * 1000
    return d


def near(d: dict[str, np.ndarray], day: dt.date, k: int = 2) -> np.ndarray:
    v = [
        d[x.strftime("%Y%m%d")] for x in (day + dt.timedelta(i) for i in range(-k, k + 1)) if x.strftime("%Y%m%d") in d
    ]
    if not v:
        raise RuntimeError(f"no .pos solution within {k} d of {day}")
    return np.median(v, axis=0)


def frame_offset(stas: list[str], frame: str, c0: dict, c1: dict, d0: dt.date, d1: dt.date) -> np.ndarray:
    """Our network displacement (IGb20, coords.csv) minus the .pos ``frame``
    displacement of the curve stations over the same days [mm]: the curves are
    in ``frame``, the surveys in IGb20 (2019->2026: 0/1.5/-13.5 mm, Up)."""
    f = lambda r: {k: float(r[k]) for k in ("x", "y", "z", "lat", "lon")}  # noqa: E731
    diffs = []
    for s in stas:
        d = pos_series(s, frame)
        ours = np.array(neu_diff(f(c1[s]), f(c0[s]))) * 1000
        diffs.append(ours - (near(d, d1) - near(d, d0)))
    return np.mean(diffs, axis=0)


def slip_row(
    site: str,
    p0: dict[str, Any],
    p1: dict[str, Any],
    q0: str,
    q1: str,
    t0: dt.datetime,
    t1: dt.datetime,
    curves: list[Callable[[float], np.ndarray]],
    fo: np.ndarray,
    onset: dt.datetime,
    msig: np.ndarray,
    checked_sigma_h: float = 10.0,
    up_untrusted: bool = False,
) -> dict[str, Any]:
    """One mark: the observed change between the surveys (``p0`` -> ``p1``,
    x/y/z/lat/lon) less the mean background change of ``curves`` (each
    t[yr] -> NEU mm) and the frame offset ``fo`` = the slip since ``onset``,
    its σ (two surveys of ``msig`` + the spread of the curves) and the rate
    (a line from (onset, 0) through the second survey)."""
    f = lambda r: {k: float(r[k]) for k in ("x", "y", "z", "lat", "lon")}  # noqa: E731
    d = np.array(neu_diff(f(p1), f(p0))) * 1000  # observed, mm
    per = np.array([c(fyear(t1)) - c(fyear(t0)) for c in curves])  # each station's curve
    b = per.mean(axis=0) + fo
    r = d - b  # detrended second survey = motion since the onset
    days = (t1 - onset).total_seconds() / 86400
    bsig = per.std(axis=0, ddof=1) / math.sqrt(len(curves)) if len(curves) > 1 else np.zeros(3)
    if q0 == "network":
        sig = np.sqrt(2 * np.array([2, 2, 5.0]) ** 2 + bsig**2)
    else:  # each survey's mark sigma; a checked survey has its own horizontal sigma
        s0, s1 = (np.array([checked_sigma_h, checked_sigma_h, msig[2]]) if q == "checked" else msig for q in (q0, q1))
        sig = np.sqrt(s0**2 + s1**2 + bsig**2)
    usable = all(q in (*MOTION, *HORIZONTAL_ONLY, "network") for q in (q0, q1))
    usable_up = all(q in (*MOTION, "network") for q in (q0, q1)) and not up_untrusted
    return {
        "site": site,
        "q0": q0,
        "q1": q1,
        "usable": usable,
        "usable_up": usable_up,
        "lat": round(float(p1["lat"]), 7),
        "lon": round((float(p1["lon"]) + 180) % 360 - 180, 7),
        "t0": t0.isoformat(),
        "t1": t1.isoformat(),
        "days_since_onset": round(days, 2),
        **{f"obs_{k}_mm": round(v, 1) for k, v in zip("neu", d, strict=True)},
        **{f"bg_{k}_mm": round(v, 1) for k, v in zip("neu", b, strict=True)},
        **{f"slip_{k}_mm": round(v, 1) for k, v in zip("neu", r, strict=True)},
        **{f"sig_{k}_mm": round(v, 1) for k, v in zip("neu", sig, strict=True)},
        **{f"rate_{k}_mm_d": round(v / days, 3) for k, v in zip("neu", r, strict=True)},
        "slip_h_mm": round(math.hypot(r[0], r[1]), 1),
        "az_deg": round(math.degrees(math.atan2(r[1], r[0])) % 360),
        "rate_h_mm_d": round(math.hypot(r[0], r[1]) / days, 3),
    }


def run_slip(s0: dict[str, Any], s1: dict[str, Any], a: Analysis) -> Path:
    """slip.csv + slip.json of the marks between surveys ``s0`` and ``s1``
    (campaign.load) since ``a``'s event onset -> ``a.event_dir``."""
    if a.onset is None:
        raise ValueError("no onset: the analysis needs its event (with_event)")
    if not a.background:
        raise ValueError(f"{a.area_dir / 'sites.yaml'}: analysis.background lists no station")
    stas = list(a.background)
    bg = background(stas, a.frame)
    m0 = {r["site"]: r for r in csv.DictReader(open(s0["dir"] / "results/marks.csv"))}
    m1 = {r["site"]: r for r in csv.DictReader(open(s1["dir"] / "results/marks.csv"))}
    c0 = {r["site"]: r for r in csv.DictReader(open(s0["dir"] / "results/coords.csv"))}
    c1 = {r["site"]: r for r in csv.DictReader(open(s1["dir"] / "results/coords.csv"))}
    onset = dt.datetime.combine(a.onset, dt.time(12))
    msig = np.array(a.mark_sigma_mm)
    no_up = up_untrusted(a.area_dir)
    sig_h = max(checked_settings(s0).get("sigma_h_mm", 10.0), checked_settings(s1).get("sigma_h_mm", 10.0))
    sig_text = ",".join(f"{v:g}" for v in a.mark_sigma_mm)
    fo = frame_offset(stas, a.frame, c0, c1, s0["day"], s1["day"])
    print(f"frame offset (IGb20 - {a.frame}) over the surveys: N {fo[0]:.1f} E {fo[1]:.1f} U {fo[2]:.1f} mm")
    rows = []
    pairs = [(k, m0[k], m1[k], m0[k]["quality"], m1[k]["quality"]) for k in m1 if k in m0]
    pairs += [(k, c0[k], c1[k], "network", "network") for k in stas if k in c0 and k in c1]
    for site, p0, p1, q0, q1 in pairs:
        t0 = dt.datetime.fromisoformat(p0.get("start", s0["day"].isoformat() + "T12:00:00")[:19])
        t1 = dt.datetime.fromisoformat(p1.get("start", s1["day"].isoformat() + "T12:00:00")[:19])
        rows.append(
            slip_row(site, p0, p1, q0, q1, t0, t1, [bg[s] for s in stas], fo, onset, msig, sig_h, site in no_up)
        )
    out = a.event_dir
    out.mkdir(parents=True, exist_ok=True)
    with write_if_changed(out / "slip.csv") as fh:
        fh.write(
            f"# background: mean of {'+'.join(stas)} stored {a.frame} curves (plate + line + seasonal + steps); "
            f"+ frame offset IGb20-{a.frame} {fo.round(1).tolist()} mm; onset {a.onset}; "
            f"sig = 2 surveys x mark sigma {sig_text} mm + spread of the station curves; "
            f"checked = horizontal only (sigma {sig_h:g} mm), usable_up False"
            + (f"; Up not trusted (sites.yaml horizontal_only): {', '.join(sorted(no_up))}" if no_up else "")
            + "\n"
        )
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    meta = out / "slip.json"
    if not meta.exists() or meta.stat().st_mtime < (out / "slip.csv").stat().st_mtime:
        meta.write_text(json.dumps(provenance(s0, s1, a, fo), indent=2, ensure_ascii=False) + "\n")
    for r in rows:
        print(
            f"{r['site']} {r['q0'][:6]:6s}/{r['q1'][:6]:6s} slip N {r['slip_n_mm']:6.1f} E {r['slip_e_mm']:6.1f} "
            f"U {r['slip_u_mm']:6.1f} ± {r['sig_n_mm']}/{r['sig_e_mm']}/{r['sig_u_mm']}  H {r['slip_h_mm']:5.1f} mm "
            f"{r['az_deg']:3d}°  {r['rate_h_mm_d']:.2f} mm/d  (bg {r['bg_n_mm']}/{r['bg_e_mm']}/{r['bg_u_mm']})"
        )
    print(f"slip: {len(rows)} -> {out / 'slip.csv'}")
    return out


def provenance(s0: dict[str, Any], s1: dict[str, Any], a: Analysis, fo: np.ndarray) -> dict[str, Any]:
    """What slip.csv was made from, so the figures can be re-made later even
    after the detrend records change (slip.json)."""
    from importlib.metadata import version

    doc = json.load(open(CFG / f"detrend_params.{a.frame}.json"))
    recs = doc.get("stations", doc)
    keep = ("model", "fitted_at", "window", "frame", "version", "params", "param_names", "steps")
    return {
        "event": a.event_id,
        "onset": a.onset.isoformat() if a.onset else None,
        "surveys": [str(s0["dir"]), str(s1["dir"])],
        "marks": [str(s0["dir"] / "results/marks.csv"), str(s1["dir"] / "results/marks.csv")],
        "background": list(a.background),
        "frame": a.frame,
        "frame_offset_igb20_minus_frame_mm": [round(float(v), 2) for v in fo],
        "mark_sigma_mm": list(a.mark_sigma_mm),
        "detrend_records": {s: {k: v for k, v in recs[s].items() if k in keep} for s in a.background if s in recs},
        "detrend_params_file": str(CFG / f"detrend_params.{a.frame}.json"),
        "gps_campaign": version("gps_campaign"),
        "made": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
    }
