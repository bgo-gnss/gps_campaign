"""globk: glred with the day's p01 h-files, with and without ours -> results/coords.csv, ties_check.csv."""

from __future__ import annotations

import gzip
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from gps_campaign.config import GG, GLOBK_DIR, NETS, P01, ROOT, SINEX_TOOLS
from gps_campaign.gamit import hfile_of
from gps_campaign.util import neu_diff, run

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
                target = new + target[len(old) :]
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
    (overlay / f"icel.gdl.{yy}").write_text(
        "".join(ln + (" +\n" if i < len(hfiles) - 1 else "\n") for i, ln in enumerate(hfiles))
    )
    cmd = GLOBK_DIR / f"icel.cmd.{yy}"
    shutil.copy(cmd if cmd.exists() else GLOBK_DIR / "icel.cmd.25", overlay / f"icel.cmd.{yy}")
    env = {
        **os.environ,
        "GG": str(GG),
        "BASE": str(g / f"work_{tag}"),
        "OUTROOT": str(g / tag),
        "POS_DIR": "/nonexistent",
        "GUARD": "0",
        "REF_FRAME": "",
        "GLOBK_DIR": str(GLOBK_DIR),
        "GLOBK_OVERLAY": str(overlay),
        "GLX_ROOT": str(P01 / "GLX_final"),
        "GDL_PREFIX": "/D/GLX_final",
        "AGENCY": f"IMO0{s['expt'].upper()[:3]}CMP",
    }
    r = subprocess.run(
        [str(SINEX_TOOLS / "make_daily_sinex.sh"), "--force", "--keep", ymd], env=env, text=True, capture_output=True
    )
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
        rows.append(
            {
                "site": label[:4],
                "label": label,
                "mjd": float(head[-10]),
                "x": x,
                "y": y,
                "z": z,
                "sx": sx,
                "sy": sy,
                "sz": sz,
                "lat": float(geo[0]),
                "lon": float(geo[1]),
                "h": float(geo[2]),
                "sn": float(neu[3]),
                "se": float(neu[4]),
                "su": float(neu[5]),
                "kind": "tie" if label[:4] in ties else "rover",
            }
        )
    if not rows:
        raise RuntimeError(f"{org}: no pbo. lines")
    return rows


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
