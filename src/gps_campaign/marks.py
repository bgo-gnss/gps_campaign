"""marks: the mark position from its track runs (>= min_fixed, the largest agreeing group) -> results/marks.csv."""

from __future__ import annotations

import math
from typing import Any

from gps_campaign.util import neu_diff, write_if_changed, xyz_to_llh


def agreeing(rr: list[dict[str, Any]], tol_h: float, tol_u: float) -> list[dict[str, Any]]:
    """The largest subset of runs that agree pairwise (horizontal <= tol_h,
    |Up| <= tol_u, metres); ties broken by the higher fixed fraction."""
    import itertools

    def ok(a: dict[str, Any], b: dict[str, Any]) -> bool:
        lat, lon, _ = xyz_to_llh(a["x"], a["y"], a["z"])
        n, e, u = neu_diff({**a, "lat": lat, "lon": lon}, b)
        return math.hypot(n, e) <= tol_h and abs(u) <= tol_u

    for k in range(len(rr), 1, -1):
        sets = [c for c in itertools.combinations(rr, k) if all(ok(a, b) for a, b in itertools.combinations(c, 2))]
        if sets:
            return list(max(sets, key=lambda c: sum(r["fixed"] / r["biases"] for r in c)))
    return []


def marks(s: dict[str, Any], runs: list[dict[str, Any]], pos: dict[str, Any]) -> None:
    """results/marks.csv: per occupation the mark position (IGb20 at the
    survey day) from its reference runs.

    BGÓ 2026-12-02: a run counts only with >= ``track.min_fixed`` (0.9) of
    its ambiguities fixed, and fixed runs must agree with each other: a
    "fixed" run can still be wrong (2019 ST10: FAGC 26/27 fixed, 15 cm from
    SVIN and SVIE, which agree). The position is the mean of the largest
    agreeing group (``track.agree_mm: {h: 30, u: 60}``); ``quality``:
    agree (>= 2 agree, none left out), outlier (>= 2 agree, a fixed run
    left out), single (one fixed run), disagree (fixed runs, none agree:
    the best-fixed run is given), unfixed (no run fixed: the best-fixed run
    is given; dm-level, do not use for motion)."""
    cfg = s.get("track", {})
    min_fixed = float(cfg.get("min_fixed", 0.9))
    tol = cfg.get("agree_mm", {})
    tol_h, tol_u = float(tol.get("h", 30)) / 1000, float(tol.get("u", 60)) / 1000
    out = []
    for key in sorted({(r["site"], r["start"]) for r in runs}, key=lambda k: k[1]):
        rr = [r for r in runs if (r["site"], r["start"]) == key and r["role"] == "ref"]
        if not rr:
            continue
        frac = {id(r): r["fixed"] / max(r["biases"], 1) for r in rr}
        good = [r for r in rr if frac[id(r)] >= min_fixed]
        best = max(rr, key=lambda r: frac[id(r)])
        group = agreeing(good, tol_h, tol_u) if len(good) > 1 else good
        if len(group) >= 2:
            quality = "agree" if len(group) == len(good) else "outlier"
        elif len(good) == 1:
            quality = "single"
        elif good:
            quality, group = "disagree", [max(good, key=lambda r: frac[id(r)])]
        else:
            quality, group = "unfixed", [best]
        m = {c: sum(r[c] for r in group) / len(group) for c in "xyz"}
        lat, lon, h = xyz_to_llh(m["x"], m["y"], m["z"])
        geo = {"lat": lat, "lon": lon}
        if len(group) > 1:
            dev = [neu_diff({**r, **geo}, m) for r in group]
            sd = [max(abs(v[i]) for v in dev) * 1000 for i in range(3)]
        else:
            sd = [float("nan")] * 3
        row = {
            "site": key[0],
            "start": key[1],
            "quality": quality,
            "lat": round(lat, 9),
            "lon": round(lon, 9),
            "h": round(h, 4),
            "x": round(m["x"], 4),
            "y": round(m["y"], 4),
            "z": round(m["z"], 4),
            "used": "+".join(r["ref"] for r in group),
            "maxdev_n_mm": round(sd[0], 1),
            "maxdev_e_mm": round(sd[1], 1),
            "maxdev_u_mm": round(sd[2], 1),
        }
        for r in rr:  # every run: fixed fraction and its offset from the mark position
            n, e, u = (1000 * v for v in neu_diff({**r, **geo}, m))
            row[f"{r['ref']}"] = f"{r['fixed']}/{r['biases']} {n:.0f}/{e:.0f}/{u:.0f}"
        for c in (r for r in runs if (r["site"], r["start"]) == key and r["role"] == "check"):
            n, e, u = (1000 * v for v in neu_diff({**c, **geo}, m))
            row[f"{c['ref']}_minus_mean_mm"] = f"{n:.1f}/{e:.1f}/{u:.1f}"
        out.append(row)
    keys = list(dict.fromkeys(k for r in out for k in r))
    with write_if_changed(s["dir"] / "results" / "marks.csv") as fh:
        fh.write(",".join(keys) + "\n")
        for r in out:
            fh.write(",".join(str(r.get(k, "")) for k in keys) + "\n")
    print(f"track: {len(out)} occupations -> {s['dir'] / 'results' / 'marks.csv'}")
    for r in out:
        print(f"  {r['site']} {r['start'][11:16]} {r['quality']:8s} {r['used']}")


def remarks(s: dict[str, Any]) -> None:
    """marks.csv again from results/track_runs.csv (after changing the rule)."""
    import csv

    res = s["dir"] / "results"
    num = {"km", "x", "y", "z", "sx", "sy", "sz", "rms_mm"}
    runs = [
        {k: (float(v) if k in num else int(v) if k in ("biases", "fixed") else v) for k, v in r.items()}
        for r in csv.DictReader(open(res / "track_runs.csv"))
    ]
    marks(s, runs, {})
