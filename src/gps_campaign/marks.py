"""marks: the mark position from its track runs (>= min_fixed, the largest agreeing group) -> results/marks.csv."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from gps_campaign.util import neu_diff, write_if_changed, xyz_to_llh

#: qualities whose position is good for motion in N, E and U, and the ones good
#: horizontally only (the checked tier)
MOTION = ("agree", "single", "outlier")
HORIZONTAL_ONLY = ("checked",)

#: the checked tier (BGÓ 2026-12-04): survey.yaml track.checked overrides
CHECKED = {"min_fixed": 0.75, "nsigma": 2.0, "max_sigma_h_mm": 50.0, "sigma_h_mm": 10.0}


def up_untrusted(area_dir: Any) -> dict[str, str]:
    """sites.yaml ``horizontal_only: {SITE: reason}``: marks whose Up is not
    trusted although their solution passed (BGÓ 2026-12-04: ST2S, Up +72 mm
    in 46 days from one reference). compare/slip/export treat them as checked
    marks: horizontal usable, Up not."""
    from pathlib import Path

    import yaml

    f = Path(area_dir) / "sites.yaml"
    doc = yaml.safe_load(f.read_text()) if f.exists() else {}
    return {str(k).upper(): str(v) for k, v in ((doc or {}).get("horizontal_only") or {}).items()}


def checked_settings(s: dict[str, Any]) -> dict[str, float]:
    """track.checked of the survey over the defaults; ``checked: false`` turns the tier off."""
    v = s.get("track", {}).get("checked", {})
    if v is False:
        return {}
    return {**CHECKED, **{k: float(x) for k, x in (v or {}).items()}}


def check_against_network(r: dict[str, Any], net: dict[str, Any] | None, cfg: dict[str, float]) -> tuple[bool, str]:
    """Does run ``r`` pass the checked tier against the mark's GLOBK network
    position ``net`` (coords.csv row, sn/se in m)? (passed, why)."""
    if not cfg:
        return False, "checked tier off"
    frac = r["fixed"] / max(r["biases"], 1)
    if frac < cfg["min_fixed"]:
        return False, f"{frac:.0%} fixed < {cfg['min_fixed']:.0%}"
    if not net:
        return False, "no network position"
    sn, se = float(net["sn"]) * 1000, float(net["se"]) * 1000
    if max(sn, se) > cfg["max_sigma_h_mm"]:
        return False, f"network sigma {sn:.0f}/{se:.0f} mm > {cfg['max_sigma_h_mm']:.0f}"
    p = {k: float(net[k]) for k in ("x", "y", "z", "lat", "lon")}
    n, e, _ = (1000 * v for v in neu_diff(p, r))
    k = cfg["nsigma"]
    if abs(n) > k * sn or abs(e) > k * se:
        return False, f"network-run N {n:.0f} E {e:.0f} mm beyond {k:g} sigma ({sn:.0f}/{se:.0f})"
    return True, f"network-run N {n:.0f} E {e:.0f} mm within {k:g} sigma ({sn:.0f}/{se:.0f})"


def label(r: dict[str, Any]) -> str:
    """A run's name: its reference, with its option set when it has one (SVIN:plain)."""
    return f"{r['ref']}:{r['opts']}" if r.get("opts") else str(r["ref"])


def agreeing(
    rr: list[dict[str, Any]], tol_h: float, tol_u: float, primary: Callable[[dict[str, Any]], bool] | None = None
) -> list[dict[str, Any]]:
    """The largest subset of runs from DISTINCT reference stations that agree
    pairwise (horizontal <= tol_h, |Up| <= tol_u, metres): two option sets of
    one station are not two confirmations. Ties go to more runs of a primary
    option set (``primary``), then to the higher fixed fraction."""
    import itertools

    is_primary = primary or (lambda r: True)

    def ok(a: dict[str, Any], b: dict[str, Any]) -> bool:
        lat, lon, _ = xyz_to_llh(a["x"], a["y"], a["z"])
        n, e, u = neu_diff({**a, "lat": lat, "lon": lon}, b)
        return math.hypot(n, e) <= tol_h and abs(u) <= tol_u

    for k in range(len(rr), 1, -1):
        sets = [
            c
            for c in itertools.combinations(rr, k)
            if len({r["ref"] for r in c}) == k and all(ok(a, b) for a, b in itertools.combinations(c, 2))
        ]
        if sets:
            return list(
                max(sets, key=lambda c: (sum(is_primary(r) for r in c), sum(r["fixed"] / r["biases"] for r in c)))
            )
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
    is given; dm-level, do not use for motion).

    BGÓ 2026-12-04, the checked tier: when no run passes min_fixed, the
    best run with >= ``track.checked.min_fixed`` (0.75) fixed whose horizontal
    position agrees with the mark's GLOBK network solution within ``nsigma``
    (2) of a network sigma <= ``max_sigma_h_mm`` (50) is ``checked``:
    HORIZONTAL ONLY (the network rules out wide-lane/L1 cycle errors, not the
    last cm, and long-baseline Up moved 10-30 cm between settings), with
    sigma ``sigma_h_mm`` (10) in export/compare/slip; Up is not usable.

    BGÓ 2026-12-04: a reference may run several option sets (track.options
    .<REF> as named sets, the first primary). Counting is by STATION: a group
    holds at most one run per station, "single" means one station fixed
    (whichever of its sets), and a primary set wins a tie, so a mark that
    the primary settings resolve keeps that solution."""
    cfg = s.get("track", {})
    min_fixed = float(cfg.get("min_fixed", 0.9))
    tol = cfg.get("agree_mm", {})
    tol_h, tol_u = float(tol.get("h", 30)) / 1000, float(tol.get("u", 60)) / 1000
    from gps_campaign.track import option_sets

    first = {ref: option_sets(s, ref)[0] for ref in {r["ref"] for r in runs}}

    def primary(r: dict[str, Any]) -> bool:
        return str(r.get("opts", "")) == first[r["ref"]]

    chk = checked_settings(s)
    net = pos or _network(s)
    out = []
    for key in sorted({(r["site"], r["start"]) for r in runs}, key=lambda k: k[1]):
        rr = [r for r in runs if (r["site"], r["start"]) == key and r["role"] == "ref"]
        if not rr:
            continue
        frac = {id(r): r["fixed"] / max(r["biases"], 1) for r in rr}
        good = [r for r in rr if frac[id(r)] >= min_fixed]
        check_note = ""
        best = max(rr, key=lambda r: frac[id(r)])
        stations = {r["ref"] for r in good}
        top = max(good, key=lambda r: (primary(r), frac[id(r)])) if good else best
        group = agreeing(good, tol_h, tol_u, primary) if len(stations) > 1 else [top]
        if len(group) >= 2:
            quality = "agree" if {r["ref"] for r in group} == stations else "outlier"
        elif len(stations) == 1:
            quality, group = "single", [top]
        elif good:
            quality, group = "disagree", [top]
        else:
            quality, group = "unfixed", [best]
            fixable = sorted(rr, key=lambda r: -frac[id(r)])
            for cand in fixable:
                ok, why = check_against_network(cand, net.get(key[0]), chk)
                if ok:
                    quality, group, check_note = "checked", [cand], why
                    break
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
            "used": "+".join(label(r) for r in group),
            "maxdev_n_mm": round(sd[0], 1),
            "maxdev_e_mm": round(sd[1], 1),
            "maxdev_u_mm": round(sd[2], 1),
        }
        if check_note:
            row["network_check"] = check_note
        for r in rr:  # every run: fixed fraction and its offset from the mark position
            n, e, u = (1000 * v for v in neu_diff({**r, **geo}, m))
            row[label(r)] = f"{r['fixed']}/{r['biases']} {n:.0f}/{e:.0f}/{u:.0f}"
        for c in (r for r in runs if (r["site"], r["start"]) == key and r["role"] == "check"):
            n, e, u = (1000 * v for v in neu_diff({**c, **geo}, m))
            row[f"{label(c)}_minus_mean_mm"] = f"{n:.1f}/{e:.1f}/{u:.1f}"
        out.append(row)
    keys = list(dict.fromkeys(k for r in out for k in r))
    with write_if_changed(s["dir"] / "results" / "marks.csv") as fh:
        fh.write(",".join(keys) + "\n")
        for r in out:
            fh.write(",".join(str(r.get(k, "")) for k in keys) + "\n")
    print(f"track: {len(out)} occupations -> {s['dir'] / 'results' / 'marks.csv'}")
    for r in out:
        print(f"  {r['site']} {r['start'][11:16]} {r['quality']:8s} {r['used']}")


def _network(s: dict[str, Any]) -> dict[str, Any]:
    """The GLOBK network positions (results/coords.csv) by site, {} without it."""
    import csv

    f = s["dir"] / "results" / "coords.csv"
    if not f.exists():
        return {}
    return {r["site"]: r for r in csv.DictReader(open(f))}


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
