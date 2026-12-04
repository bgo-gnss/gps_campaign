"""gamit: one GAMIT session over the occupations with the tie stations -> h-file."""

from __future__ import annotations

import datetime as dt
import gzip
import math
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from gps_campaign.config import GG, name
from gps_campaign.util import first_last, header, run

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

# ---------------------------------------------------------------- gamit


def setline(text: str, key: str, value: str) -> str:
    lines = text.splitlines()
    hits = [i for i, ln in enumerate(lines) if ln.startswith(f"{key} =")]
    if len(hits) != 1:
        raise ValueError(f"sestbl. {key}: {len(hits)} active lines")
    lines[hits[0]] = f"{key} = {value}"
    return "\n".join(lines) + "\n"


def stinfo_row(o: dict[str, Any], start: dt.datetime, stop: dt.datetime) -> str:
    """A station.info row (the p01 sopac layout) for one occupation."""

    def t(x: dt.datetime) -> str:
        return f"{x.year:4d} {x.timetuple().tm_yday:3d} {x.hour:2d} {x.minute:2d} {x.second:2d}"

    buf = [" "] * 200

    def put(text: str, at: int, end: int | None = None) -> None:
        a = at if end is None else end - len(text)
        buf[a : a + len(text)] = text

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
    return f" {site}_GPS {xyz[0]:14.4f} {xyz[1]:14.4f} {xyz[2]:14.4f}   0.0000   0.0000   0.0000 {epoch:9.4f}"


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
    taken |= {
        ln[1:5]
        for ln in (inp / "meta/station.info.sopac.apr05").read_text(errors="replace").splitlines()
        if ln.startswith(" ")
    }
    if marks_ & taken:
        raise ValueError(
            f"mark codes already used by other sites: {sorted(marks_ & taken)} (change them in sites.yaml)"
        )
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
    lfile = [
        ln
        for ln in (inp / "meta/lfile.").read_text(errors="replace").splitlines()
        if ln[1:5] not in {a[1:5] for a in rover_apr}
    ]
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
        a = min(
            max(a, dt.datetime.combine(s["day"], dt.time())),
            dt.datetime.combine(s["day"], dt.time()) + dt.timedelta(hours=24 - hours),
        )
    n = int(hours * 3600 // s["interval"])
    cmd = (
        f". {GG}/gamit-env.sh && sh_gamit -expt {s['expt']} -d {s['day'].year} {s['doy']} "
        f"-orbit igsf -noftp -eops usno -localeop -sessinfo {s['interval']} {n} {a.hour} {a.minute} "
        f"-minspan 0.02 -update_l N -nopngs -c"
    )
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
