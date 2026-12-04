"""track: each occupation against each reference station held at its same-day
network position -> results/track_runs.csv, then marks."""

from __future__ import annotations

import datetime as dt
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from gps_campaign.config import GG, RAWGPS, name
from gps_campaign.marks import marks
from gps_campaign.util import run, write_if_changed

# ---------------------------------------------------------------- track


def stinfo_antenna(s: dict[str, Any], site: str, when: dt.datetime) -> tuple[float, str, str]:
    """(ARP height, antenna, dome) of a continuous station at ``when`` from
    p01's station.info (the columns of :func:`stinfo_row`)."""
    path = s["dir"] / "inputs/meta/station.info.sopac.apr05"
    for ln in path.read_text(errors="replace").splitlines():
        if not ln.startswith(f" {site} "):
            continue

        def t(x: str) -> dt.datetime:
            y, d, h, m, sec = (int(v) for v in x.split())
            if y == 9999:
                return dt.datetime.max
            return dt.datetime(y, 1, 1) + dt.timedelta(days=d - 1, hours=h, minutes=m, seconds=sec)

        if t(ln[25:42]) <= when <= t(ln[44:61]):
            code = ln[72:77].strip()
            if code != "DHARP":
                print(f"track: {site} height code {code} (not DHARP) taken as the ARP height", file=sys.stderr)
            return float(ln[61:70]), ln[170:185].strip(), ln[187:192].strip() or "NONE"
    raise RuntimeError(f"{site}: no station.info row at {when}")


def ref_rinex(s: dict[str, Any], site: str, a: dt.datetime, b: dt.datetime, out: Path, tmp: Path) -> bool:
    """The reference's RINEX over [a, b] at its highest rate: survey.yaml
    track.hr_files.<SITE> (a glob under source_root/..), else the archive's
    1 Hz hourly files, else its 15 s daily file."""
    track_cfg = s.get("track", {})
    files: list[Path] = []
    glob = track_cfg.get("hr_files", {}).get(site)
    if glob:
        # only the hourly files (RINEX 2 names, hour letter a-x) over [a, b]:
        # gfzrnx crashed (-11) splicing all nine 2019 FAGC hours
        hours = {chr(97 + h) for h in range(a.hour, b.hour + 1)}
        files = [
            f
            for f in sorted(Path(os.path.expanduser(glob)).parent.glob(Path(glob).name))
            if f.name[7:8].lower() in hours or not re.match(r"^\w{4}\d{3}[a-x]\.", f.name.lower())
        ]
    if not files:
        mon = a.strftime("%b").lower()
        d = RAWGPS / str(a.year) / mon / site / "1Hz_1hr/rinex"
        for h in range(a.hour, b.hour + 1):
            f = d / f"{site}{s['doy']:03d}{chr(97 + h)}.{s['yy']:02d}D.Z"
            if f.exists():
                # a RINEX-conform name: gfzrnx's -d window needs one
                o = tmp / f"{site.lower()}{s['doy']:03d}{chr(97 + h)}.{s['yy']:02d}o"
                if not o.exists():
                    run(f"zcat '{f}' | CRX2RNX - > '{o}'")
                files.append(o)
    if not files:
        f = s["dir"] / "rinex" / name(site, s)
        if not f.exists():
            return False
        files = [f]
    # no -pr3rx2 here: SKFC's 1 Hz RINEX 3.01 (teqc) has blank signal codes
    # ("L1 ", "L2 ") that the list would drop, leaving code only
    run(
        [
            "gfzrnx",
            "-finp",
            *map(str, files),
            "-fout",
            str(out),
            "-vo",
            "2",
            "-satsys",
            "G",
            "-epo_beg",
            f"{a:%Y-%m-%d_%H:%M:%S}",
            "-d",
            str(int((b - a).total_seconds()) + 1),
            "-f",
            "-q",
        ]
    )
    return out.exists() and out.stat().st_size > 0


def option_sets(s: dict[str, Any], ref: str) -> list[str]:
    """The option-set names of ``ref``: survey.yaml ``track.options.<REF>`` as
    a list of lines is one unnamed set (``[""]``); as a mapping, each key is a
    named set, the FIRST being the primary one (BGÓ 2026-12-04: SP1T fixes
    against SVIN with plain settings where the tuned ones fail, and the other
    way round elsewhere — no single set works for every mark and year)."""
    v = s.get("track", {}).get("options", {}).get(ref)
    return [str(k) for k in v] if isinstance(v, dict) else [""]


def track_options(s: dict[str, Any], ref: str, dist: float, opt_set: str = "") -> tuple[str, list[str]]:
    """(mode, extra command lines) for a run from ``ref``: survey.yaml
    ``track.options`` -> ``default`` then the ``<REF>`` lines, or the lines of
    its set ``opt_set`` when ``<REF>`` is a mapping of named sets (a line
    starting with ``mode`` overrides the mode: short below 5 km, else long).
    REF and ROVER in a line become the site names (track_one); a multi-line
    block (atm_stats) must end with an empty line ''."""
    mode = "short" if dist < 5000 else "long"
    extra: list[str] = []
    opts = s.get("track", {}).get("options", {})
    own = opts.get(ref, [])
    if isinstance(own, dict):
        if opt_set not in own:
            raise KeyError(f"track.options.{ref}: no set {opt_set!r} (sets: {', '.join(map(str, own))})")
        own = own[opt_set] or []
    elif opt_set:
        raise KeyError(f"track.options.{ref} is one list, not named sets: no set {opt_set!r}")
    for ln in [*opts.get("default", []), *own]:
        if ln.strip() and ln.split()[0].lower() == "mode":
            mode = ln.split()[1]
        else:
            extra.append(ln)
    return mode, extra


def track_one(
    s: dict[str, Any],
    o: dict[str, Any],
    ref: str,
    refpos: dict[str, Any],
    apr: dict[str, Any],
    d: Path,
    opts: tuple[str, list[str]] | None = None,
    opt_set: str = "",
) -> dict[str, Any] | None:
    """One static track run: ``ref`` held at its network position of the day,
    the occupation's mark estimated with ``ref``'s option set ``opt_set``
    (``opts`` overrides :func:`track_options`)."""
    a, b = dt.datetime.fromisoformat(o["start"]), dt.datetime.fromisoformat(o["end"])
    d.mkdir(parents=True, exist_ok=True)
    rov, rf = o["site"].lower(), ref.lower()
    shutil.copy(s["dir"] / "rinex_hr" / o["hr"], d / f"{rov}.o")
    if not ref_rinex(s, ref, a, b, d / f"{rf}.o", s["dir"] / "track" / "tmp"):
        return None
    rh, rant, rdome = stinfo_antenna(s, ref, a)
    base = (refpos["x"], refpos["y"], refpos["z"])
    dist = math.dist(base, (apr["x"], apr["y"], apr["z"]))
    week = (s["day"] - dt.date(1980, 1, 6)).days
    sp3 = s["dir"] / "inputs/igs" / f"igs{week // 7}{week % 7}.sp3"
    mode, extra = opts or track_options(s, ref, dist, opt_set)
    extra = [ln.replace("ROVER", rov).replace("REF", rf) for ln in extra]
    cmd = f"""obs_file
   {rf} {rf}.o F
   {rov} {rov}.o K

nav_file {sp3} SP3
mode {mode}
ante_off
   {rf} 0 0 {rh:.4f} {rant:<15s} {rdome}
   {rov} 0 0 {float(o["height"]):.4f} {o["antenna"]:<15s} {o.get("dome", "NONE")}

antmod_file {GG}/tables/igs20.atx
site_pos
   {rf} {base[0]:.4f} {base[1]:.4f} {base[2]:.4f}
   {rov} {apr["x"]:.4f} {apr["y"]:.4f} {apr["z"]:.4f}

site_stats
   {rf} 0 0 0 0 0 0
   {rov} 5 5 5 0 0 0

back_type smooth
out_type XYZ
pos_root out
""" + "".join(f"{ln}\n" for ln in extra)
    # GLOBK-style command file: a non-blank first column is a comment
    (d / "track.cmd").write_text("".join(f" {ln}\n" for ln in cmd.splitlines()))
    r = subprocess.run(
        f". {GG}/gamit-env.sh && track -f track.cmd -s",
        shell=True,
        cwd=d,
        capture_output=True,
        text=True,
        timeout=900,
        stdin=subprocess.DEVNULL,
    )
    (d / "track.log").write_text(r.stdout + r.stderr)
    xyz = sorted(d.glob(f"out.XYZ.{rov}.*"))
    rows = [ln.split() for ln in xyz[0].read_text().splitlines() if ln[:1] == " "] if xyz else []
    if not rows:
        return None
    last = rows[-1]
    total = fixed = 0
    for ln in (d / "track.sum").read_text(errors="replace").splitlines():
        p = ln.split()
        if len(p) > 7 and p[1] == rov and p[3] == "PRN":
            total += 1
            fixed += p[7] == "03"
    if not s.get("keep_obs"):
        for f in d.glob("*.o"):
            f.unlink()
    return {
        "site": o["site"],
        "start": o["start"],
        "ref": ref,
        "km": round(dist / 1000, 2),
        "x": float(last[6]),
        "y": float(last[8]),
        "z": float(last[10]),
        "sx": float(last[7]),
        "sy": float(last[9]),
        "sz": float(last[11]),
        "rms_mm": float(last[12]),
        "biases": total,
        "fixed": fixed,
        "mode": mode,
        "opts": opt_set,
    }


def track(s: dict[str, Any]) -> None:
    """Every occupation against each reference (survey.yaml ``track.refs``,
    held at its network position of the day from results/coords.csv) ->
    results/track_runs.csv and results/marks.csv (:func:`marks`).

    BGÓ 2026-12-02: the moving SVIN/SVIE are refs too: their position is the
    day's network estimate (measured that day, not assumed), and only they
    (0.1–1 km) fix 10–36 min occupations; bedrock (FAGC 17 km) is the
    independent check. ``track.checks`` (optional) are reported only.
    Per-reference settings in ``track.options`` (:func:`track_options`)."""
    import csv
    from concurrent.futures import ThreadPoolExecutor

    cfg = s.get("track", {})
    refs = [r.upper() for r in cfg.get("refs", [])]
    checks = [r.upper() for r in cfg.get("checks", [])]
    if not refs:
        raise RuntimeError("survey.yaml track.refs: no reference stations")
    res = s["dir"] / "results"
    pos = {
        r["site"]: {k: (float(v) if k in "x y z lat lon h".split() else v) for k, v in r.items()}
        for r in csv.DictReader(open(res / "coords.csv"))
    }
    tmp = s["dir"] / "track" / "tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    jobs = []
    for o in s["occupations"]:
        a, b = dt.datetime.fromisoformat(o["start"]), dt.datetime.fromisoformat(o["end"])
        for ref in refs + checks:
            if ref not in pos:
                print(f"track: {ref} not in coords.csv (no network position that day)", file=sys.stderr)
                continue
            ref_rinex(s, ref, a, b, tmp / "warm.o", tmp)  # archive hours decompressed once, not raced
            jobs += [(o, ref, opt_set) for opt_set in option_sets(s, ref)]

    def one(job: tuple[dict[str, Any], str, str]) -> dict[str, Any] | None:
        o, ref, opt_set = job
        name = f"{ref}:{opt_set}" if opt_set else ref
        d = s["dir"] / "track" / f"{o['site']}_{o['start'][11:16].replace(':', '')}" / name.replace(":", "_")
        shutil.rmtree(d, ignore_errors=True)
        try:
            r = track_one(s, o, ref, pos[ref], pos[o["site"]], d, opt_set=opt_set)
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
            print(f"track: {o['site']} vs {name}: failed: {str(exc)[:200]}", file=sys.stderr)
            return None
        if r is None:
            print(f"track: {o['site']} vs {name}: no solution (see {d})", file=sys.stderr)
            return None
        r["role"] = "ref" if ref in refs else "check"
        print(
            f"track: {o['site']} {o['start'][11:16]} vs {name} ({r['km']} km, {r['mode']}): "
            f"fixed {r['fixed']}/{r['biases']}, rms {r['rms_mm']} mm"
        )
        return r

    with ThreadPoolExecutor(int(cfg.get("workers", 6))) as ex:
        runs = [r for r in ex.map(one, jobs) if r]
    shutil.rmtree(tmp, ignore_errors=True)
    keys = list(runs[0])
    with write_if_changed(res / "track_runs.csv") as fh:
        fh.write(",".join(keys) + "\n")
        for r in runs:
            fh.write(",".join(str(r[k]) for k in keys) + "\n")
    marks(s, runs, pos)
