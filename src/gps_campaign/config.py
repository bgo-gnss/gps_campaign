"""Paths of the tools and archives, and the survey loader (survey.yaml + sites.yaml)."""

from __future__ import annotations

import datetime as dt
import os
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

# ---------------------------------------------------------------- survey


def survey_path(path: str | Path) -> Path:
    """The survey.yaml of ``path``: a survey dir or its survey.yaml, as given
    or, when relative and not found from here, under ROOT ($GPS_CAMPAIGNS):
    ``svinafellsheidi/2026-11-12`` works from any directory."""
    p = Path(path).expanduser()
    if not p.exists() and not p.is_absolute() and (ROOT / p).exists():
        p = ROOT / p
    p = p.resolve()
    if p.is_dir():
        p = p / "survey.yaml"
    if not p.exists():
        raise FileNotFoundError(f"no survey {path!r}: not {p} nor under {ROOT} ($GPS_CAMPAIGNS)")
    return p


def load(path: str | Path) -> dict[str, Any]:
    """survey.yaml with its area's sites.yaml, defaults filled in."""
    p = survey_path(path)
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
