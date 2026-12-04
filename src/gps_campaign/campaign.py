#!/usr/bin/env python3
"""Campaign GNSS processing in the IMO daily network (BGÓ 2026-12-02).

A survey (``<area>/<date>/survey.yaml``) is processed with GAMIT together with
continuous tie stations and then combined in GLOBK with gamit-p01's FINAL
h-files of that day, exactly as the daily IGb20 solution (``imo.24hr_itrf20``),
so the campaign points land in the frame of the continuous time series.

Steps (each reads survey.yaml; data under the survey dir, untracked):

    campaign.py stage   SURVEY   rovers + ties -> rinex/ (RINEX 2.11, GPS, headers from the yaml)
    campaign.py gamit   SURVEY   one GAMIT procdir gamit/<doy>/ -> h-file
    campaign.py globk   SURVEY   glred with the day's p01 h-files -> globk/, results/coords.csv
    campaign.py track   SURVEY   each occupation by track against bedrock refs -> results/marks.csv
    campaign.py all     SURVEY   the four in turn

Inputs that are frozen per survey (orbits, EOP, p01 tables) are copied under
inputs/ by ``stage``; nothing is written on gamit-p01 or the ananas share.
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

# data tree (surveys + .h/); the code no longer lives inside it
ROOT = Path(os.environ.get("GPS_CAMPAIGNS", Path.home() / "gps-data/campaigns"))
GG = Path.home() / "gg"
P01 = Path("/mnt_data/gamit-p01/data")
RAWGPS = Path("/mnt_data/rawgpsdata")
SVIN_SHORT = Path.home() / "gps-data/gamit/experiments/svin-short/inputs"
SINEX_TOOLS = Path.home() / "gps-data/curation/sinex"
GLOBK_DIR = P01 / "GLOBK/ITRF20_final_24h"
NETS = "glo0|glo1|glo2|ice1|ice2|ice3|ice4|ice5|ice6|semi"

# sestbl. lines changed from p01's for short occupations (svin-short, 2026-11-10)
SESTBL_SHORT = {
    "Decimation Factor": "1",
    "Quick-pre decimation factor": "1",
}
AUTCLN_SHORT = (
    ("   gap_size all 3\n", "   gap_size all 5\n"),
    ("   trim_oneway   1000  10  0.2  50\n", "   trim_oneway   120  8  0.1  24\n"),
    ("   remove_bias 10  3  3600  5\n", "   remove_bias 10  3  600  5\n"),
    ("  max_scan_edit  30\n", "  max_scan_edit  30 10\n"),
)


# ---------------------------------------------------------------- survey


def load(path: str) -> dict[str, Any]:
    """survey.yaml with its area's sites.yaml, defaults filled in."""
    p = Path(path).expanduser().resolve()
    if p.is_dir():
        p = p / "survey.yaml"
    s = yaml.safe_load(p.read_text())
    s["dir"] = p.parent
    s["area_dir"] = p.parent.parent
    sites_file = s["area_dir"] / "sites.yaml"
    s["sites"] = yaml.safe_load(sites_file.read_text())["sites"] if sites_file.exists() else {}
    d = dt.date.fromisoformat(str(s["date"]))
    s["day"] = d
    s["doy"] = d.timetuple().tm_yday
    s["yy"] = d.year % 100
    n = (d - dt.date(1980, 1, 6)).days
    s["week"], s["dow"] = n // 7, n % 7
    s.setdefault("interval", 15)
    s.setdefault("expt", "camp")
    s.setdefault("source_root", "")
    s.setdefault("defaults", {})
    # field name -> mark code (sites.yaml aliases, case-insensitive)
    s["alias"] = {code.lower(): code for code in s["sites"]}
    for code, v in s["sites"].items():
        for a in (v or {}).get("aliases", []):
            s["alias"][str(a).lower()] = code
    s["entries"] = [{**s["defaults"], **o} for o in s["occupations"]]
    # after stage: the resolved occupations (one per mark and file piece)
    manifest = s["dir"] / "rinex" / "occupations.yaml"
    s["occupations"] = yaml.safe_load(manifest.read_text()) if manifest.exists() else []
    s["ties"] = [t.upper() for t in s.get("ties", [])]
    return s


def name(site: str, s: dict[str, Any]) -> str:
    """The GAMIT RINEX name of a site's day: ssssddd0.yyo."""
    return f"{site.lower()}{s['doy']:03d}0.{s['yy']:02d}o"


def run(cmd: list[str] | str, **kw: Any) -> subprocess.CompletedProcess[str]:
    shell = isinstance(cmd, str)
    r = subprocess.run(cmd, shell=shell, text=True, capture_output=True, **kw)
    if r.returncode != 0:
        raise RuntimeError(f"{cmd if shell else ' '.join(map(str, cmd))}: exit {r.returncode}\n{r.stderr[-2000:]}")
    return r


# ---------------------------------------------------------------- stage


#: RINEX 3 -> 2 signal priorities: gfzrnx's GPS default leaves out D
#: (semi-codeless L2, Trimble 5800 C2D/L2D: GAMIT saw single frequency, 2019)
PR3RX2 = "G:12:PWCDSLXYN"
TRM2RINEX = "trm2rinex:cli-light"  # receivers' image (geodesyewsp/trm2rinex:cli-light)


def trimble_rinex(src: Path, work: Path) -> Path:
    """RINEX 3.04 of a Trimble .T00/.T01/.T02 with Trimble's convertToRinex
    (wine in the trm2rinex Docker image, as receivers runs it). runpkr00 2.00
    cannot read .T02 (0 records)."""
    work.mkdir(parents=True, exist_ok=True)
    shutil.copy(src, work / src.name)
    (work / "out").mkdir(exist_ok=True)
    setup = 'set -e; cp -a /home/user/.wine "$HOME/.wine"; export WINEPREFIX="$HOME/.wine"; exec "$@"'
    subprocess.run(["docker", "run", "--rm", "--user", f"{os.getuid()}:{os.getgid()}", "-e", "HOME=/tmp",
                    "-v", f"{work}:/data", "--entrypoint", "", TRM2RINEX, "bash", "-c", setup, "_",
                    "/opt/wine/bin/wine", "C:\\Program Files\\Trimble\\convertToRINEX\\convertToRinex.exe",
                    f"Z:\\data\\{src.name}", "-p", "Z:\\data\\out", "-v", "3.04", "-d", "-s"],
                   capture_output=True, text=True, timeout=600)  # fmt: skip
    found = [p for p in (work / "out").iterdir() if re.search(r"\.\d\d[oO]$", p.name)]
    if not found:
        raise RuntimeError(f"convertToRinex made no observation file from {src}")
    return found[0]


def split_occupations(path: Path, out_dir: Path) -> list[dict[str, Any]]:
    """A RINEX 3 file cut at its site-occupation events (flag 3, new marker /
    height / position): one file per static occupation; epochs while the
    antenna moves (flag 2 until the next flag 3) are dropped. Returns per
    piece the marker, height, approximate XYZ and the file."""
    lines = open(path, errors="replace").read().splitlines(keepends=True)
    end = next(i for i, ln in enumerate(lines) if "END OF HEADER" in ln)
    head = lines[: end + 1]

    def meta(hl: list[str], base: dict[str, Any]) -> dict[str, Any]:
        m = dict(base)
        for ln in hl:
            lab = ln[60:].strip()
            if lab == "MARKER NAME":
                m["marker"] = ln[:60].strip()
            elif lab == "ANTENNA: DELTA H/E/N":
                m["height"] = float(ln[:14])
            elif lab == "APPROX POSITION XYZ":
                m["xyz"] = [float(v) for v in ln[:60].split()[:3]]
        return m

    cur = meta(head, {})
    pieces: list[dict[str, Any]] = []
    body: list[str] = []
    static = True

    def close() -> None:
        if body and cur.get("marker"):
            f = out_dir / f"{path.stem}_{len(pieces)}.rnx"
            new_head = []
            for ln in head:
                lab = ln[60:].strip()
                if lab == "MARKER NAME":
                    ln = f"{cur['marker']:<60s}MARKER NAME\n"
                elif lab == "ANTENNA: DELTA H/E/N":
                    ln = f"{cur['height']:14.4f}{0:14.4f}{0:14.4f}{'':18s}ANTENNA: DELTA H/E/N\n"
                elif lab == "APPROX POSITION XYZ" and "xyz" in cur:
                    ln = "".join(f"{v:14.4f}" for v in cur["xyz"]) + f"{'':18s}APPROX POSITION XYZ\n"
                elif lab == "TIME OF FIRST OBS":  # the piece's first epoch
                    y, mo, d, h, mi, sec = body[0][1:30].split()
                    ln = (f"{int(y):6d}{int(mo):6d}{int(d):6d}{int(h):6d}{int(mi):6d}{float(sec):13.7f}"
                          f"     GPS         TIME OF FIRST OBS\n")  # fmt: skip
                elif lab in ("TIME OF LAST OBS", "# OF SATELLITES", "PRN / # OF OBS"):
                    continue  # counts and end of the whole file, not of the piece
                new_head.append(ln)
            f.write_text("".join(new_head + body))
            pieces.append({**cur, "file": f})
        body.clear()

    i = end + 1
    while i < len(lines):
        ln = lines[i]
        if not ln.startswith(">"):
            i += 1
            continue
        flag, n = int(ln[31:32] or 0), int(ln[32:35] or 0)
        if flag in (0, 1, 6):
            if static:
                body.extend(lines[i : i + 1 + n])
            i += 1 + n
        elif flag == 2:  # antenna moving
            close()
            static = False
            i += 1 + n
        elif flag == 3:  # new site occupation: its header lines follow
            close()
            cur = meta(lines[i + 1 : i + 1 + n], cur)
            static = True
            i += 1 + n
        else:  # 4 header info, 5 external event: skip their lines
            i += 1 + n
    close()
    return pieces


def crux(o: dict[str, Any], path: Path) -> None:
    """gfzrnx header edits: the mark code, receiver, antenna and height."""
    path.write_text(
        "update_insert:\n  O - ALL:\n"
        f'    "MARKER NAME": {{ 0: "{o["site"]}" }}\n'
        f'    "REC # / TYPE / VERS": {{ 1: "{o["receiver"]}" }}\n'
        f'    "ANT # / TYPE": {{ 1: "{o["antenna"]}", 2: "{o.get("dome", "NONE")}" }}\n'
        f'    "ANTENNA: DELTA H/E/N": {{ 0: {float(o["height"]):.4f}, 1: 0.0, 2: 0.0 }}\n'
    )


def resolve(s: dict[str, Any], e: dict[str, Any], piece: dict[str, Any]) -> dict[str, Any]:
    """An occupation: the yaml entry's values over the file's (marker -> mark
    code through sites.yaml aliases; height from the file unless given)."""
    o = {**e}
    if "site" not in o:
        marker = str(piece.get("marker", "")).lower()
        if marker not in s["alias"]:
            raise ValueError(f"{e['file']}: marker {piece.get('marker')!r} is no mark in sites.yaml "
                             "(add it, or its alias)")  # fmt: skip
        o["site"] = s["alias"][marker]
    o["site"] = str(o["site"]).upper()
    if len(o["site"]) != 4:
        raise ValueError(f"{o['site']}: mark codes are 4 characters")
    if "height" not in o:
        o["height"] = piece["height"]
    o["marker_in_file"] = piece.get("marker", "")
    return o


def stage(s: dict[str, Any]) -> None:
    rinex = s["dir"] / "rinex"
    tmp = s["dir"] / "tmp"
    for d in (rinex, s["dir"] / "rinex_hr"):
        if d.exists():
            shutil.rmtree(d)
    rinex.mkdir()
    tmp.mkdir(exist_ok=True)
    src_root = Path(os.path.expanduser(s["source_root"]))
    by_site: dict[str, list[Path]] = {}
    occs: list[dict[str, Any]] = []
    for e in s["entries"]:
        src = src_root / e["file"]
        fmt = e.get("format", "rinex")
        if fmt == "trimble":
            pieces = split_occupations(trimble_rinex(src, tmp / src.stem), tmp)
        elif fmt == "rinex":
            pieces = [{"marker": header(src).get("MARKER NAME", "").strip(),
                       "height": float(header(src)["ANTENNA: DELTA H/E/N"][:14]), "file": src}]  # fmt: skip
        else:
            raise ValueError(f"{e['file']}: unknown format {fmt}")
        for piece in pieces:
            o = resolve(s, e, piece)
            cx = tmp / f"{o['site']}.crux"
            crux(o, cx)
            out = tmp / f"{o['site']}_{len(by_site.get(o['site'], []))}.o"
            run(["gfzrnx", "-finp", str(piece["file"]), "-fout", str(out), "-vo", "2", "-satsys", "G", "-pr3rx2", PR3RX2,
                 "-smp", str(s["interval"]), "-crux", str(cx), "-f", "-q"])  # fmt: skip
            a, b = first_last(out)
            by_site.setdefault(o["site"], []).append(out)
            # the occupation at its own rate (1 s) for track
            hr = s["dir"] / "rinex_hr" / f"{o['site'].lower()}_{a:%H%M}.o"
            hr.parent.mkdir(exist_ok=True)
            run(["gfzrnx", "-finp", str(piece["file"]), "-fout", str(hr), "-vo", "2", "-satsys", "G", "-pr3rx2", PR3RX2,
                 "-crux", str(cx), "-f", "-q"])  # fmt: skip
            occs.append({**o, "start": a.isoformat(), "end": b.isoformat(), "hr": hr.name})
            print(f"stage: {o['site']} <- {e['file']} ({o['marker_in_file']}, h {float(o['height']):.4f} m, "
                  f"{a:%H:%M}-{b:%H:%M})")  # fmt: skip
    for site, files in by_site.items():
        out = rinex / name(site, s)
        if len(files) == 1:
            shutil.copy(files[0], out)
        else:  # several occupations of one mark in the day: one file
            run(["gfzrnx", "-finp", *map(str, files), "-fout", str(out), "-splice_direct", "-kv", "-f", "-q"])
    (rinex / "occupations.yaml").write_text(yaml.safe_dump(occs, sort_keys=False, allow_unicode=True))
    s["occupations"] = occs
    stage_ties(s, rinex, tmp)
    stage_inputs(s)
    shutil.rmtree(tmp)


def stage_ties(s: dict[str, Any], rinex: Path, tmp: Path) -> None:
    mon = s["day"].strftime("%b").lower()
    for t in s["ties"]:
        d = RAWGPS / str(s["day"].year) / mon / t / "15s_24hr/rinex"
        stem = f"{t}{s['doy']:03d}0.{s['yy']:02d}"
        hat = d / f"{stem}D.Z"
        out = rinex / name(t, s)
        if hat.exists():
            o = tmp / f"{t}.o"
            run(f"zcat '{hat}' | CRX2RNX - > '{o}'")
        elif (d / f"{stem}O.Z").exists():
            o = tmp / f"{t}.o"
            run(f"zcat '{d / (stem + 'O.Z')}' > '{o}'")
        else:
            print(f"stage: tie {t}: no 24 h RINEX in {d}", file=sys.stderr)
            continue
        run(["gfzrnx", "-finp", str(o), "-fout", str(out), "-vo", "2", "-satsys", "G", "-pr3rx2", PR3RX2,
             "-smp", str(s["interval"]), "-f", "-q"])  # fmt: skip
        print(f"stage: tie {t}")


def stage_inputs(s: dict[str, Any]) -> None:
    """Freeze the day's p01 orbit + broadcast and the tables under inputs/."""
    inp = s["dir"] / "inputs"
    for sub in ("igs", "brdc", "eop", "p01", "meta"):
        (inp / sub).mkdir(parents=True, exist_ok=True)
    week = P01 / "WEEKS" / str(s["week"])
    # the final p01 combined its h-files from (igf), else rapid, never ultra-rapid
    sp3 = [p for pre in ("igf", "igs", "igr")
           for p in sorted(week.glob(f"*/{s['doy']:03d}/{pre}{s['week']}{s['dow']}.sp3"))][:1]  # fmt: skip
    if not sp3:
        raise RuntimeError(f"no p01 sp3 for {s['day']} under {week}")
    # sh_gamit -orbit igsf reads igs<wwwwd>.sp3; p01's file (igf…) is the final it used
    shutil.copy(sp3[0], inp / "igs" / f"igs{s['week']}{s['dow']}.sp3")
    brdc = week / "brdc" / f"brdc{s['doy']:03d}0.{s['yy']:02d}n"
    if not brdc.exists():
        brdc = next(week.glob(f"*/{s['doy']:03d}/brdc{s['doy']:03d}0.{s['yy']:02d}n"))
    shutil.copy(brdc, inp / "brdc")
    for f in ("pole.usno", "ut1.usno"):
        shutil.copy(SVIN_SHORT / "eop" / f, inp / "eop")
    for f in ("sestbl.", "autcln.cmd", "process.defaults", "sittbl."):
        shutil.copy(SVIN_SHORT / "p01" / f, inp / "p01")
    shutil.copy(P01 / "DATABASE/GAMIT/station.info.sopac.apr05", inp / "meta")
    shutil.copy(P01 / "DATABASE/GAMIT/lfile.", inp / "meta")
    shutil.copy(SVIN_SHORT / "grids/otl_FES2004.grid", inp / "meta")
    print(f"stage: inputs frozen ({sp3[0].name} as igs{s['week']}{s['dow']}.sp3)")


# ---------------------------------------------------------------- gamit


def setline(text: str, key: str, value: str) -> str:
    lines = text.splitlines()
    hits = [i for i, ln in enumerate(lines) if ln.startswith(f"{key} =")]
    if len(hits) != 1:
        raise ValueError(f"sestbl. {key}: {len(hits)} active lines")
    lines[hits[0]] = f"{key} = {value}"
    return "\n".join(lines) + "\n"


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


def stinfo_row(o: dict[str, Any], start: dt.datetime, stop: dt.datetime) -> str:
    """A station.info row (the p01 sopac layout) for one occupation."""

    def t(x: dt.datetime) -> str:
        return f"{x.year:4d} {x.timetuple().tm_yday:3d} {x.hour:2d} {x.minute:2d} {x.second:2d}"

    buf = [" "] * 200

    def put(text: str, at: int, end: int | None = None) -> None:
        a = at if end is None else end - len(text)
        buf[a:a + len(text)] = text

    # the column starts (left) and ends (right-aligned numbers) of p01's rows
    put(o["site"], 1)
    put(str(o.get("description", o["site"]))[:16], 7)
    put(t(start), 25)
    put(t(stop), 44)
    put(f"{float(o['height']):.4f}", 0, 70)
    put(o.get("height_code", "DHARP"), 72)
    put("0.0000", 0, 86)
    put("0.0000", 0, 95)
    put(o["receiver"][:20], 97)
    put(str(o.get("firmware", "0.0"))[:20], 119)
    put(str(o.get("firmware", "0.0"))[:5], 0, 145)
    put(str(o.get("receiver_sn", ""))[:20], 148)
    put(o["antenna"][:15], 170)
    put(o.get("dome", "NONE"), 187)
    put(str(o.get("antenna_sn", ""))[:20], 194)
    return "".join(buf).rstrip()


def apr_line(site: str, xyz: tuple[float, float, float], epoch: float) -> str:
    return (f" {site}_GPS {xyz[0]:14.4f} {xyz[1]:14.4f} {xyz[2]:14.4f}"
            f"   0.0000   0.0000   0.0000 {epoch:9.4f}")  # fmt: skip


def gamit(s: dict[str, Any]) -> Path:
    d = s["dir"] / "gamit"
    if d.exists():
        shutil.rmtree(d)
    tables = d / "tables"
    for sub in ("tables", "rinex", "igs", "brdc"):
        (d / sub).mkdir(parents=True)
    inp = s["dir"] / "inputs"
    sest = (inp / "p01/sestbl.").read_text()
    for k, v in {**SESTBL_SHORT, **s.get("sestbl", {})}.items():
        sest = setline(sest, k, str(v))
    (tables / "sestbl.").write_text(sest)
    aut = (inp / "p01/autcln.cmd").read_text()
    for old, new in AUTCLN_SHORT:
        if aut.count(old) != 1:
            raise ValueError(f"autcln.cmd: {old!r}")
        aut = aut.replace(old, new)
    (tables / "autcln.cmd").write_text(aut)
    shutil.copy(inp / "p01/sittbl.", tables / "sittbl.")
    proc = (GG / "tables/process.defaults").read_text()
    proc = re.sub(r"(?m)^ set minxf = .*$", " set minxf = '1'", proc)
    proc = re.sub(r"(?m)^ set aprf = .*$", " set aprf = campaign.apr", proc)
    (tables / "process.defaults").write_text(proc)
    sites = sorted({o["site"] for o in s["occupations"]} | set(s["ties"]))
    have = {p.name[:4].upper() for p in (s["dir"] / "rinex").glob("*o")}
    sites = [x for x in sites if x in have]
    (tables / "sites.defaults").write_text("".join(f" {x.lower()}_gps {s['expt']} localrx xstinfo\n" for x in sites))
    # station.info: p01's rows of the ties, one row per rover occupation day
    st = (inp / "meta/station.info.sopac.apr05").read_text(errors="replace").splitlines()
    rows = [ln for ln in st if ln.startswith("*")]
    rows += [ln for ln in st if ln.startswith(" ") and ln[1:5] in s["ties"]]
    epoch = s["day"].year + (s["doy"] - 0.5) / 365.25
    apr = []
    p01_lfile = (inp / "meta/lfile.").read_text(errors="replace").splitlines()
    for t in s["ties"]:
        apr += [ln for ln in p01_lfile if ln.startswith(f" {t}_GPS")]
    if not s["occupations"]:
        raise RuntimeError("no rinex/occupations.yaml: run stage first")
    # a mark code must be free: an IGS/IMO site of the same code takes its
    # a priori from the L-file (STP1 = St Paul, Minnesota: GRDTAB failed, 2026-12-02)
    marks_ = {o["site"] for o in s["occupations"]}
    taken = {ln[1:5] for ln in (inp / "meta/lfile.").read_text(errors="replace").splitlines() if ln[5:9] == "_GPS"}
    taken |= {ln[1:5] for ln in (inp / "meta/station.info.sopac.apr05").read_text(errors="replace").splitlines()
              if ln.startswith(" ")}  # fmt: skip
    if marks_ & taken:
        raise ValueError(f"mark codes already used by other sites: {sorted(marks_ & taken)} (change them in sites.yaml)")
    for o in sorted(s["occupations"], key=lambda o: (o["site"], o["start"])):
        a, b = dt.datetime.fromisoformat(o["start"]), dt.datetime.fromisoformat(o["end"])
        rows.append(stinfo_row(o, a - dt.timedelta(seconds=30), b + dt.timedelta(seconds=30)))
    for site in sorted({o["site"] for o in s["occupations"]}):
        f = s["dir"] / "rinex" / name(site, s)
        xyz = tuple(float(v) for v in header(f)["APPROX POSITION XYZ"].split()[:3])
        if math.hypot(*xyz) < 6.3e6:
            raise ValueError(f"{site}: no approximate position in its RINEX header")
        apr.append(apr_line(site, xyz, epoch))  # type: ignore[arg-type]
    (tables / "station.info").write_text("\n".join(rows) + "\n")
    (tables / "campaign.apr").write_text("\n".join(apr) + "\n")
    # the rovers' a priori straight into the L-file: sh_setup merges aprf only
    # with -upd_l, and sh_rx2apr's code position came out 0 0 0 on the 2019
    # Trimble files (GRDTAB "geoc_to_geod: Failure to converge", 2026-12-02)
    rover_apr = [a for a in apr if a[1:5] in {o["site"] for o in s["occupations"]}]
    lfile = [ln for ln in (inp / "meta/lfile.").read_text(errors="replace").splitlines()
             if ln[1:5] not in {a[1:5] for a in rover_apr}]  # fmt: skip
    (tables / "lfile.").write_text("\n".join(lfile + rover_apr) + "\n")
    (tables / "antmod.dat").symlink_to(GG / "tables/igs20.atx")
    (tables / "otl.grid").symlink_to(inp / "meta/otl_FES2004.grid")
    for f in ("pole.usno", "ut1.usno"):
        shutil.copy(inp / "eop" / f, tables)
        (d / "igs" / f).symlink_to(Path("../tables") / f)
    for f in (inp / "igs").iterdir():
        shutil.copy(f, d / "igs")
    for f in (inp / "brdc").iterdir():
        shutil.copy(f, d / "brdc")
    for x in sites:
        shutil.copy(s["dir"] / "rinex" / name(x, s), d / "rinex")
    # the session: survey.yaml session: {start: "HH:MM", hours: H}; default the
    # most hours GAMIT's 2880 epochs allow at the interval (12 h at 15 s)
    # centred on the rovers' data, whole hours
    ses = s.get("session", {})
    hours = float(ses.get("hours", min(24.0, 2880 * s["interval"] / 3600)))
    if hours * 3600 / s["interval"] > 2880:
        raise ValueError(f"session {hours} h at {s['interval']} s: more than GAMIT's 2880 epochs")
    if "start" in ses:
        hh, mm = map(int, str(ses["start"]).split(":"))
        a = dt.datetime.combine(s["day"], dt.time(hh, mm))
    else:
        spans = [first_last(s["dir"] / "rinex" / name(o["site"], s)) for o in s["occupations"]]
        mid = min(x[0] for x in spans) + (max(x[1] for x in spans) - min(x[0] for x in spans)) / 2
        a = (mid - dt.timedelta(hours=hours / 2)).replace(minute=0, second=0)
        a = min(max(a, dt.datetime.combine(s["day"], dt.time())),
                dt.datetime.combine(s["day"], dt.time()) + dt.timedelta(hours=24 - hours))  # fmt: skip
    n = int(hours * 3600 // s["interval"])
    cmd = (f". {GG}/gamit-env.sh && sh_gamit -expt {s['expt']} -d {s['day'].year} {s['doy']} "
           f"-orbit igsf -noftp -eops usno -localeop -sessinfo {s['interval']} {n} {a.hour} {a.minute} "
           f"-minspan 0.02 -update_l N -nopngs -c")  # fmt: skip
    print(f"gamit: {len(sites)} sites, session {a:%H:%M} + {n} × {s['interval']} s")
    with open(d / "run.log", "w") as fh:
        r = subprocess.run(["bash", "-c", cmd], cwd=d, stdout=fh, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    day = d / f"{s['doy']:03d}"
    fatal = day / "GAMIT.fatal"
    if fatal.exists():
        raise RuntimeError(f"GAMIT.fatal:\n{fatal.read_text()[-1500:]}")
    hfile = hfile_of(s, d)
    print(f"gamit: exit {r.returncode}, h-file {hfile}")
    return hfile


def hfile_of(s: dict[str, Any], d: Path) -> Path:
    """The run's GLOBK h-file (glbf/), made with htoglb from the GAMIT h-file if absent."""
    glbf = d / "glbf"
    found = sorted(glbf.glob("h*.glx")) if glbf.exists() else []
    if found:
        return found[-1]
    day = d / f"{s['doy']:03d}"
    hs = sorted(p for p in day.glob(f"h{s['expt']}a.*") if not p.name.endswith(".gz"))
    if not hs:
        gz = sorted(day.glob(f"h{s['expt']}a.*.gz"))
        if not gz:
            raise RuntimeError(f"no GAMIT h-file in {day}")
        with gzip.open(gz[-1], "rb") as fi, open(day / gz[-1].stem, "wb") as fo:
            shutil.copyfileobj(fi, fo)
        hs = [day / gz[-1].stem]
    glbf.mkdir(exist_ok=True)
    run(f". {GG}/gamit-env.sh && htoglb . /dev/null ../{s['doy']:03d}/{hs[-1].name}", cwd=glbf)
    found = sorted(glbf.glob("h*.glx"))
    if not found:
        raise RuntimeError(f"htoglb made no .glx from {hs[-1]}")
    return found[-1]


# ---------------------------------------------------------------- globk


def globk(s: dict[str, Any]) -> Path:
    hfile = hfile_of(s, s["dir"] / "gamit")
    g = s["dir"] / "globk"
    if g.exists():
        shutil.rmtree(g)
    g.mkdir(parents=True)
    y = s["day"].year
    ymd = s["day"].strftime("%y%m%d")
    glx = P01 / "GLX_final" / str(y)
    env = {**os.environ, "NETS": NETS, "GDL_PREFIX": "/D/GLX_final"}
    lines = run([str(SINEX_TOOLS / "make_gdl.sh"), str(y), str(glx)], env=env).stdout.splitlines()
    day = [local_hfile(ln.rstrip(" +")) for ln in lines if f"/h{ymd}1200_" in ln]
    if not day:
        raise RuntimeError(f"no p01 final h-files for {s['day']}")
    # our h-file under the same epoch label, so make_daily_sinex picks it with
    # the day; glred reads gdl paths only up to 80 characters, so it sits at a
    # short absolute path (campaigns/.h/, the expt in the name keeps it apart)
    ours = ROOT / ".h" / f"h{ymd}1200_{s['expt']}.glx"
    ours.parent.mkdir(exist_ok=True)
    shutil.copy(hfile, ours)
    if len(str(ours)) > 79:
        raise RuntimeError(f"{ours}: longer than glred's 80 characters")
    org = combine(s, g, "out", [*day, str(ours)])
    # the check: the same day without our net (p01's daily solution)
    ref = combine(s, g, "ref", day)
    coords(s, org, ref)
    return org


#: p01's newer h-files are links into its ananas /gps mount; here that is /mnt_data/gps
LINK_ROOTS = (("/mnt/ananas_gps/", "/mnt_data/gps/"),)


def local_hfile(gdl_line: str) -> str:
    """A gdl line's h-file (/D/GLX_final/...) as a readable local path: through
    the p01 mount, following p01's links into its ananas mount."""
    path = gdl_line.split()[0].replace("/D/GLX_final/", f"{P01}/GLX_final/", 1)
    p = Path(path)
    if p.is_symlink():
        target = os.readlink(p)
        for old, new in LINK_ROOTS:
            if target.startswith(old):
                target = new + target[len(old):]
        path = target
    if not Path(path).is_file():
        raise RuntimeError(f"h-file not readable: {gdl_line.split()[0]} -> {path}")
    return " ".join([path, *gdl_line.split()[1:]])


def combine(s: dict[str, Any], g: Path, tag: str, hfiles: list[str]) -> Path:
    """One glred + glorg of the day's ``hfiles`` (make_daily_sinex.sh, p01's
    command file) -> its .org.gz."""
    y, yy, ymd = s["day"].year, f"{s['yy']:02d}", s["day"].strftime("%y%m%d")
    overlay = g / f"overlay_{tag}"
    overlay.mkdir(parents=True)
    (overlay / f"icel.gdl.{yy}").write_text("".join(ln + (" +\n" if i < len(hfiles) - 1 else "\n")
                                                    for i, ln in enumerate(hfiles)))  # fmt: skip
    cmd = GLOBK_DIR / f"icel.cmd.{yy}"
    shutil.copy(cmd if cmd.exists() else GLOBK_DIR / "icel.cmd.25", overlay / f"icel.cmd.{yy}")
    env = {**os.environ, "GG": str(GG), "BASE": str(g / f"work_{tag}"), "OUTROOT": str(g / tag),
           "POS_DIR": "/nonexistent", "GUARD": "0", "REF_FRAME": "", "GLOBK_DIR": str(GLOBK_DIR),
           "GLOBK_OVERLAY": str(overlay), "GLX_ROOT": str(P01 / "GLX_final"),
           "GDL_PREFIX": "/D/GLX_final", "AGENCY": f"IMO0{s['expt'].upper()[:3]}CMP"}  # fmt: skip
    r = subprocess.run([str(SINEX_TOOLS / "make_daily_sinex.sh"), "--force", "--keep", ymd],
                       env=env, text=True, capture_output=True)  # fmt: skip
    ok = [ln for ln in r.stdout.splitlines() if ": OK " in ln or "FAIL" in ln]
    print(f"globk {tag}: {len(hfiles)} h-files; " + (ok[-1].split(" ", 1)[1] if ok else r.stdout[-800:]))
    orgs = sorted((g / tag / str(y)).glob("*.org.gz"))
    if r.returncode != 0 or not orgs:
        raise RuntimeError(f"globk {tag} failed (see {g}/work_{tag}):\n{r.stdout[-1500:]}{r.stderr[-800:]}")
    return orgs[-1]


def pbo(org: Path, want: set[str], ties: list[str]) -> list[dict[str, Any]]:
    """The glorg PBOP lines of the sites in ``want``."""
    text = gzip.open(org, "rt", errors="replace").read()
    rows = []
    # glorg PBOP: "pbo. SITE_xxx name yyyy mm dd hh mm mjd X Y Z sX sY sZ rXY rXZ rYZ |
    #              lat lon h ... | N E U sN sE sU ..."
    for ln in text.splitlines():
        if not ln.startswith("pbo. "):
            continue
        parts = ln.split("|")
        head, geo, neu = parts[0].split(), parts[1].split(), parts[2].split()
        label = head[1]
        if label[:4] not in want:
            continue
        try:
            x, y, z, sx, sy, sz = map(float, head[-9:-3])
        except ValueError:  # glorg's "****" overflow (σ of a far, loose site)
            continue
        rows.append({"site": label[:4], "label": label, "mjd": float(head[-10]),
                     "x": x, "y": y, "z": z, "sx": sx, "sy": sy, "sz": sz,
                     "lat": float(geo[0]), "lon": float(geo[1]), "h": float(geo[2]),
                     "sn": float(neu[3]), "se": float(neu[4]), "su": float(neu[5]),
                     "kind": "tie" if label[:4] in ties else "rover"})  # fmt: skip
    if not rows:
        raise RuntimeError(f"{org}: no pbo. lines")
    return rows


def neu_diff(a: dict[str, Any], b: dict[str, Any]) -> tuple[float, float, float]:
    """a − b in local N, E, U [m] at a's position."""
    la, lo = math.radians(a["lat"]), math.radians(a["lon"])
    dx, dy, dz = a["x"] - b["x"], a["y"] - b["y"], a["z"] - b["z"]
    n = -math.sin(la) * math.cos(lo) * dx - math.sin(la) * math.sin(lo) * dy + math.cos(la) * dz
    e = -math.sin(lo) * dx + math.cos(lo) * dy
    u = math.cos(la) * math.cos(lo) * dx + math.cos(la) * math.sin(lo) * dy + math.sin(la) * dz
    return n, e, u


def coords(s: dict[str, Any], org: Path, ref: Path | None = None) -> None:
    """results/coords.csv: the campaign sites and ties from the glorg output;
    with ``ref`` (the day without our net) results/ties_check.csv: each tie's
    shift caused by adding the campaign [mm]."""
    want = {o["site"] for o in s["occupations"]} | set(s["ties"])
    rows = pbo(org, want, s["ties"])
    out = s["dir"] / "results"
    out.mkdir(exist_ok=True)
    keys = list(rows[0])
    with open(out / "coords.csv", "w") as fh:
        fh.write(",".join(keys) + "\n")
        for r in sorted(rows, key=lambda r: (r["kind"], r["site"])):
            fh.write(",".join(f"{r[k]:.5f}" if isinstance(r[k], float) else str(r[k]) for k in keys) + "\n")
    got = {r["site"] for r in rows}
    print(f"globk: {len(got)} of {len(want)} sites -> {out / 'coords.csv'}; missing: {sorted(want - got) or 'none'}")
    if ref is None:
        return
    base = {r["site"]: r for r in pbo(ref, set(s["ties"]), s["ties"])}
    with open(out / "ties_check.csv", "w") as fh:
        fh.write("site,dn_mm,de_mm,du_mm,in_p01_day\n")
        for r in sorted(rows, key=lambda r: r["site"]):
            if r["kind"] != "tie":
                continue
            b = base.get(r["site"])
            if b is None:
                fh.write(f"{r['site']},,,,no\n")
                continue
            n, e, u = (1000 * v for v in neu_diff(r, b))
            fh.write(f"{r['site']},{n:.1f},{e:.1f},{u:.1f},yes\n")
            print(f"  tie {r['site']}: with − without the campaign {n:+.1f} {e:+.1f} {u:+.1f} mm (N E U)")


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
        files = [f for f in sorted(Path(os.path.expanduser(glob)).parent.glob(Path(glob).name))
                 if f.name[7:8].lower() in hours or not re.match(r"^\w{4}\d{3}[a-x]\.", f.name.lower())]  # fmt: skip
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
    run(["gfzrnx", "-finp", *map(str, files), "-fout", str(out), "-vo", "2", "-satsys", "G",
         "-epo_beg", f"{a:%Y-%m-%d_%H:%M:%S}", "-d", str(int((b - a).total_seconds()) + 1), "-f", "-q"])  # fmt: skip
    return out.exists() and out.stat().st_size > 0


def track_options(s: dict[str, Any], ref: str, dist: float) -> tuple[str, list[str]]:
    """(mode, extra command lines) for a run from ``ref``: survey.yaml
    ``track.options`` -> ``default`` then ``<REF>`` lists (a line starting
    with ``mode`` overrides the mode: short below 5 km, else long). REF and
    ROVER in a line become the site names (track_one); a multi-line block
    (atm_stats) must end with an empty line ''."""
    mode = "short" if dist < 5000 else "long"
    extra: list[str] = []
    opts = s.get("track", {}).get("options", {})
    for ln in [*opts.get("default", []), *opts.get(ref, [])]:
        if ln.strip() and ln.split()[0].lower() == "mode":
            mode = ln.split()[1]
        else:
            extra.append(ln)
    return mode, extra


def track_one(s: dict[str, Any], o: dict[str, Any], ref: str, refpos: dict[str, Any],
              apr: dict[str, Any], d: Path, opts: tuple[str, list[str]] | None = None) -> dict[str, Any] | None:
    """One static track run: ``ref`` held at its network position of the day,
    the occupation's mark estimated (``opts`` overrides :func:`track_options`)."""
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
    mode, extra = opts or track_options(s, ref, dist)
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
    r = subprocess.run(f". {GG}/gamit-env.sh && track -f track.cmd -s", shell=True, cwd=d,
                       capture_output=True, text=True, timeout=900, stdin=subprocess.DEVNULL)  # fmt: skip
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
    return {"site": o["site"], "start": o["start"], "ref": ref, "km": round(dist / 1000, 2),
            "x": float(last[6]), "y": float(last[8]), "z": float(last[10]),
            "sx": float(last[7]), "sy": float(last[9]), "sz": float(last[11]),
            "rms_mm": float(last[12]), "biases": total, "fixed": fixed, "mode": mode}  # fmt: skip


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
    pos = {r["site"]: {k: (float(v) if k in "x y z lat lon h".split() else v) for k, v in r.items()}
           for r in csv.DictReader(open(res / "coords.csv"))}  # fmt: skip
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
            jobs.append((o, ref))

    def one(job: tuple[dict[str, Any], str]) -> dict[str, Any] | None:
        o, ref = job
        d = s["dir"] / "track" / f"{o['site']}_{o['start'][11:16].replace(':', '')}" / ref
        shutil.rmtree(d, ignore_errors=True)
        try:
            r = track_one(s, o, ref, pos[ref], pos[o["site"]], d)
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
            print(f"track: {o['site']} vs {ref}: failed: {str(exc)[:200]}", file=sys.stderr)
            return None
        if r is None:
            print(f"track: {o['site']} vs {ref}: no solution (see {d})", file=sys.stderr)
            return None
        r["role"] = "ref" if ref in refs else "check"
        print(f"track: {o['site']} {o['start'][11:16]} vs {ref} ({r['km']} km, {r['mode']}): "
              f"fixed {r['fixed']}/{r['biases']}, rms {r['rms_mm']} mm")  # fmt: skip
        return r

    with ThreadPoolExecutor(int(cfg.get("workers", 6))) as ex:
        runs = [r for r in ex.map(one, jobs) if r]
    shutil.rmtree(tmp, ignore_errors=True)
    keys = list(runs[0])
    with open(res / "track_runs.csv", "w") as fh:
        fh.write(",".join(keys) + "\n")
        for r in runs:
            fh.write(",".join(str(r[k]) for k in keys) + "\n")
    marks(s, runs, pos)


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
        row = {"site": key[0], "start": key[1], "quality": quality, "lat": round(lat, 9), "lon": round(lon, 9),
               "h": round(h, 4), "x": round(m["x"], 4), "y": round(m["y"], 4), "z": round(m["z"], 4),
               "used": "+".join(r["ref"] for r in group),
               "maxdev_n_mm": round(sd[0], 1), "maxdev_e_mm": round(sd[1], 1), "maxdev_u_mm": round(sd[2], 1)}  # fmt: skip
        for r in rr:  # every run: fixed fraction and its offset from the mark position
            n, e, u = (1000 * v for v in neu_diff({**r, **geo}, m))
            row[f"{r['ref']}"] = f"{r['fixed']}/{r['biases']} {n:.0f}/{e:.0f}/{u:.0f}"
        for c in (r for r in runs if (r["site"], r["start"]) == key and r["role"] == "check"):
            n, e, u = (1000 * v for v in neu_diff({**c, **geo}, m))
            row[f"{c['ref']}_minus_mean_mm"] = f"{n:.1f}/{e:.1f}/{u:.1f}"
        out.append(row)
    keys = list(dict.fromkeys(k for r in out for k in r))
    with open(s["dir"] / "results" / "marks.csv", "w") as fh:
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
    runs = [{k: (float(v) if k in num else int(v) if k in ("biases", "fixed") else v) for k, v in r.items()}
            for r in csv.DictReader(open(res / "track_runs.csv"))]  # fmt: skip
    marks(s, runs, {})


def compare(s0: dict[str, Any], s1: dict[str, Any], bedrock: list[str]) -> Path:
    """<area>/compare_<d0>_<d1>.csv: each mark's motion between two surveys
    (marks.csv), and the continuous stations' (coords.csv), relative to the
    mean motion of ``bedrock`` stations over the same days (plate motion and
    the regional uplift removed; their spread is the floor of the comparison,
    mostly in Up). The quality of both surveys is carried: a mark that is not
    agree/single in both is not a motion."""
    import csv

    def load(p: Path) -> dict[str, dict[str, Any]]:
        return {r["site"]: {k: (float(v) if k in ("x", "y", "z", "lat", "lon") else v) for k, v in r.items()}
                for r in csv.DictReader(open(p))}  # fmt: skip

    c0, c1 = load(s0["dir"] / "results/coords.csv"), load(s1["dir"] / "results/coords.csv")
    m0, m1 = load(s0["dir"] / "results/marks.csv"), load(s1["dir"] / "results/marks.csv")
    bed = [neu_diff(c1[b], c0[b]) for b in bedrock if b in c0 and b in c1]
    if not bed:
        raise RuntimeError(f"no bedrock station of {bedrock} in both coords.csv")
    ref = [sum(v[i] for v in bed) / len(bed) for i in range(3)]
    spread = [max(v[i] for v in bed) - min(v[i] for v in bed) for i in range(3)]
    years = (s1["day"] - s0["day"]).days / 365.25
    rows = []
    pairs = [(k, m0[k], m1[k], m0[k]["quality"], m1[k]["quality"]) for k in m1 if k in m0]
    pairs += [(k, c0[k], c1[k], "network", "network") for k in sorted(c1) if k in c0 and k not in m1
              and k not in bedrock and k in s1.get("track", {}).get("refs", [])]  # fmt: skip
    for site, a, b, qa, qb in pairs:
        n, e, u = (1000 * (d - r) for d, r in zip(neu_diff(b, a), ref))
        ok = qa in ("agree", "single", "outlier", "network") and qb in ("agree", "single", "outlier", "network")
        rows.append({"site": site, "q0": qa, "q1": qb, "usable": ok, "dn_mm": round(n), "de_mm": round(e),
                     "du_mm": round(u), "h_mm": round(math.hypot(n, e)), "az_deg": round(math.degrees(math.atan2(e, n)) % 360),
                     "h_mm_yr": round(math.hypot(n, e) / years, 1), "du_mm_yr": round(u / years, 1)})  # fmt: skip
    out = s1["dir"].parent / f"compare_{s0['day']}_{s1['day']}.csv"
    with open(out, "w") as fh:
        fh.write(f"# {s0['day']} -> {s1['day']} ({years:.2f} yr), relative to the mean of {'+'.join(bedrock)}: "
                 f"N {ref[0] * 1000:.0f} E {ref[1] * 1000:.0f} U {ref[2] * 1000:.0f} mm, their spread "
                 f"N {spread[0] * 1000:.0f} E {spread[1] * 1000:.0f} U {spread[2] * 1000:.0f} mm\n")  # fmt: skip
        fh.write(",".join(rows[0]) + "\n")
        for r in rows:
            fh.write(",".join(str(v) for v in r.values()) + "\n")
    print(out.read_text())
    return out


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


# ---------------------------------------------------------------- main


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=("stage", "gamit", "globk", "track", "marks", "compare", "export", "all"))
    ap.add_argument("survey", help="survey dir or its survey.yaml")
    ap.add_argument("later", nargs="?", help="compare: the later survey")
    ap.add_argument("--bedrock", default="FAGC,SKFC,KVSK", help="compare: stations whose mean motion is removed")
    ap.add_argument("--sigma", default="5,5,10", help="export: realistic sigma N,E,U [mm]")
    ap.add_argument("--with-unfixed", action="store_true", help="export: keep marks with no fixed solution")
    ap.add_argument("--epoch-shift", choices=("none", "plate"), default="none",
                    help="export: ISN2016 of the survey-day position (none) or taken back to 2016.5 (plate)")
    a = ap.parse_args()
    s = load(a.survey)
    if a.step == "export":
        from gps_campaign.export import export

        sig = tuple(float(v) for v in a.sigma.split(","))
        export(s, (sig[0], sig[1], sig[2]), a.with_unfixed, a.epoch_shift)
        return
    if a.step == "compare":
        if not a.later:
            ap.error("compare needs two surveys")
        compare(s, load(a.later), a.bedrock.split(","))
        return
    if a.step in ("stage", "all"):
        stage(s)
    if a.step in ("gamit", "all"):
        gamit(s)
    if a.step in ("globk", "all"):
        globk(s)
    if a.step in ("track", "all"):
        track(s)
    if a.step == "marks":
        remarks(s)


if __name__ == "__main__":
    main()
