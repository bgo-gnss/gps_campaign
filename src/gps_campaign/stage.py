"""stage: field files (Emlid UBX, Trimble T02) and tie stations -> RINEX 2.11
under rinex/; inputs (orbits, EOP, p01 tables) frozen under inputs/."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

from gps_campaign.config import P01, RAWGPS, SVIN_SHORT, name
from gps_campaign.util import first_last, header, run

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
    subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--user",
            f"{os.getuid()}:{os.getgid()}",
            "-e",
            "HOME=/tmp",
            "-v",
            f"{work}:/data",
            "--entrypoint",
            "",
            TRM2RINEX,
            "bash",
            "-c",
            setup,
            "_",
            "/opt/wine/bin/wine",
            "C:\\Program Files\\Trimble\\convertToRINEX\\convertToRinex.exe",
            f"Z:\\data\\{src.name}",
            "-p",
            "Z:\\data\\out",
            "-v",
            "3.04",
            "-d",
            "-s",
        ],
        capture_output=True,
        text=True,
        timeout=600,
    )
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
                    ln = (
                        f"{int(y):6d}{int(mo):6d}{int(d):6d}{int(h):6d}{int(mi):6d}{float(sec):13.7f}"
                        f"     GPS         TIME OF FIRST OBS\n"
                    )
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
            raise ValueError(
                f"{e['file']}: marker {piece.get('marker')!r} is no mark in sites.yaml (add it, or its alias)"
            )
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
            pieces = [
                {
                    "marker": header(src).get("MARKER NAME", "").strip(),
                    "height": float(header(src)["ANTENNA: DELTA H/E/N"][:14]),
                    "file": src,
                }
            ]
        else:
            raise ValueError(f"{e['file']}: unknown format {fmt}")
        for piece in pieces:
            o = resolve(s, e, piece)
            cx = tmp / f"{o['site']}.crux"
            crux(o, cx)
            out = tmp / f"{o['site']}_{len(by_site.get(o['site'], []))}.o"
            run(
                [
                    "gfzrnx",
                    "-finp",
                    str(piece["file"]),
                    "-fout",
                    str(out),
                    "-vo",
                    "2",
                    "-satsys",
                    "G",
                    "-pr3rx2",
                    PR3RX2,
                    "-smp",
                    str(s["interval"]),
                    "-crux",
                    str(cx),
                    "-f",
                    "-q",
                ]
            )
            a, b = first_last(out)
            by_site.setdefault(o["site"], []).append(out)
            # the occupation at its own rate (1 s) for track
            hr = s["dir"] / "rinex_hr" / f"{o['site'].lower()}_{a:%H%M}.o"
            hr.parent.mkdir(exist_ok=True)
            run(
                [
                    "gfzrnx",
                    "-finp",
                    str(piece["file"]),
                    "-fout",
                    str(hr),
                    "-vo",
                    "2",
                    "-satsys",
                    "G",
                    "-pr3rx2",
                    PR3RX2,
                    "-crux",
                    str(cx),
                    "-f",
                    "-q",
                ]
            )
            occs.append({**o, "start": a.isoformat(), "end": b.isoformat(), "hr": hr.name})
            print(
                f"stage: {o['site']} <- {e['file']} ({o['marker_in_file']}, h {float(o['height']):.4f} m, "
                f"{a:%H:%M}-{b:%H:%M})"
            )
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
        run(
            [
                "gfzrnx",
                "-finp",
                str(o),
                "-fout",
                str(out),
                "-vo",
                "2",
                "-satsys",
                "G",
                "-pr3rx2",
                PR3RX2,
                "-smp",
                str(s["interval"]),
                "-f",
                "-q",
            ]
        )
        print(f"stage: tie {t}")


def stage_inputs(s: dict[str, Any]) -> None:
    """Freeze the day's p01 orbit + broadcast and the tables under inputs/."""
    inp = s["dir"] / "inputs"
    for sub in ("igs", "brdc", "eop", "p01", "meta"):
        (inp / sub).mkdir(parents=True, exist_ok=True)
    week = P01 / "WEEKS" / str(s["week"])
    # the final p01 combined its h-files from (igf), else rapid, never ultra-rapid
    sp3 = [
        p
        for pre in ("igf", "igs", "igr")
        for p in sorted(week.glob(f"*/{s['doy']:03d}/{pre}{s['week']}{s['dow']}.sp3"))
    ][:1]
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
