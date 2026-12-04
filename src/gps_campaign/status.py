"""gps-campaign status AREA: which steps each survey has done, and what is
out of date (an output older than the input it was made from).

Read-only: looks at files and their times, runs nothing.
"""

from __future__ import annotations

import csv
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import yaml

FIGURES = ("ts_full", "ts_event", "rate_map", "total_map", "background_curves", "background_detrended")


@dataclass
class Step:
    """One step of a survey or an event: done or not, a short note, stale or not."""

    name: str
    done: bool
    note: str = ""
    stale: str = ""  # why it is out of date ("" = up to date)


@dataclass
class Report:
    title: str
    steps: list[Step] = field(default_factory=list)


def _mtime(p: Path) -> float:
    return p.stat().st_mtime if p.exists() else 0.0


def _older(out: Path, *inputs: Path) -> str:
    """Names of the inputs newer than ``out`` ("" when none)."""
    if not out.exists():
        return ""
    newer = [i.name for i in inputs if i.exists() and _mtime(i) > _mtime(out)]
    return f"older than {', '.join(newer)}" if newer else ""


def _rows(p: Path) -> list[dict[str, str]]:
    return list(csv.DictReader(line for line in open(p) if not line.startswith("#"))) if p.exists() else []


def _rinex_body(p: Path) -> list[str]:
    """A RINEX file's lines less the converter's run stamps."""
    import gzip

    opener = gzip.open if p.suffix == ".gz" else open
    with opener(p, "rt", errors="replace") as fh:
        return [ln for ln in fh if not ("gfzrnx" in ln and "COMMENT" in ln) and "PGM / RUN BY / DATE" not in ln]


def rinex_changed(d: Path) -> list[str]:
    """The stage RINEX files (rinex/) whose data differ from the copies GAMIT
    ran on (gamit/rinex/), the converters' time stamps aside."""
    out = []
    for f in sorted((d / "rinex").glob("*.[0-9][0-9]o")):
        g = d / "gamit" / "rinex" / f.name
        if not g.exists() or _rinex_body(f) != _rinex_body(g):
            out.append(f.name)
    return out


def survey_report(d: Path) -> Report:
    """The steps of the survey in ``d`` (a dir with survey.yaml)."""
    s = yaml.safe_load((d / "survey.yaml").read_text()) or {}
    res = d / "results"
    steps = []
    occ_file = d / "rinex" / "occupations.yaml"
    occ = yaml.safe_load(occ_file.read_text()) if occ_file.exists() else None
    n_entries = len(s.get("occupations") or [])
    steps.append(
        Step("stage", occ is not None, f"{len(occ or [])} occupations ({n_entries} in survey.yaml)" if occ else "")
    )
    glx = sorted((d / "gamit" / "glbf").glob("h*.glx"))
    hfiles = sorted((d / "gamit").glob("[0-9][0-9][0-9]/h*a.*"))
    h = glx[-1] if glx else (hfiles[-1] if hfiles else None)
    gamit_note, gamit_stale = (h.name if h else ""), ""
    if h is not None and _older(h, occ_file):
        changed = rinex_changed(d)
        if changed:
            gamit_stale = f"stage RINEX changed since GAMIT: {', '.join(changed)}"
        else:
            gamit_note += " (re-staged since, same data)"
    steps.append(Step("gamit", h is not None, gamit_note, gamit_stale))
    coords, ties = res / "coords.csv", res / "ties_check.csv"
    note = ""
    if ties.exists():
        tr = _rows(ties)
        both = [r for r in tr if r.get("in_p01_day") == "yes" and r["dn_mm"]]
        worst = max((max(abs(float(r[k])) for k in ("dn_mm", "de_mm", "du_mm")) for r in both), default=0.0)
        absent = [r["site"] for r in tr if r not in both]
        note = f"{len(_rows(coords))} sites, ties within {worst:.1f} mm of p01"
        if absent:
            note += f" (not in p01's day: {', '.join(absent)})"
    steps.append(Step("globk", coords.exists(), note, _older(coords, h) if h else ""))
    runs = res / "track_runs.csv"
    rr = _rows(runs)
    steps.append(
        Step("track", runs.exists(), f"{len(rr)} runs, refs {'+'.join(sorted({r['ref'] for r in rr}))}" if rr else "",
             _older(runs, coords))
    )  # fmt: skip
    marks = res / "marks.csv"
    q = Counter(r["quality"] for r in _rows(marks))
    steps.append(
        Step("marks", marks.exists(), ", ".join(f"{k} {v}" for k, v in sorted(q.items())), _older(marks, runs))
    )  # fmt: skip
    area = d.parent.name
    exp = res / f"{area}_{s.get('date', d.name)}_coords.csv"
    steps.append(Step("export", exp.exists(), exp.name if exp.exists() else "", _older(exp, marks)))
    return Report(f"{area}/{d.name}", steps)


def event_report(e: Path, surveys: list[Path]) -> Report:
    """An event dir ``<area>/events/<id>/``: slip.csv, slip.json, figures."""
    slip = e / "slip.csv"
    rows = _rows(slip)
    used: list[Path] = []
    meta = e / "slip.json"
    if meta.exists():
        import json

        used = [Path(p) for p in json.loads(meta.read_text()).get("marks", [])]
    marks = used or [s / "results" / "marks.csv" for s in surveys]
    n_ok = sum(r.get("usable") == "True" for r in rows)
    steps = [
        Step("slip", slip.exists(), f"{len(rows)} rows, {n_ok} usable" if rows else "", _older(slip, *marks)),
        Step("slip.json", meta.exists(), "" if meta.exists() else "provenance missing (made before 2026-12-04?)"),
    ]
    figs = [f for f in FIGURES if (e / f"{f}.png").exists()]
    stale = [f for f in figs if _mtime(e / f"{f}.png") < _mtime(slip)]
    steps.append(
        Step("plot", len(figs) == len(FIGURES), f"{len(figs)}/{len(FIGURES)} figures",
             f"older than slip.csv: {', '.join(stale)}" if stale else "")
    )  # fmt: skip
    return Report(f"event {e.name}", steps)


def area_reports(area_dir: Path) -> list[Report]:
    surveys = sorted(p.parent for p in area_dir.glob("*/survey.yaml"))
    out = [survey_report(d) for d in surveys]
    for c in sorted(area_dir.glob("compare_*.csv")):
        d0, d1 = c.stem.removeprefix("compare_").split("_")
        ins = [area_dir / d / "results" / "marks.csv" for d in (d0, d1)]
        out.append(Report(c.name, [Step("compare", True, f"{len(_rows(c))} rows", _older(c, *ins))]))
    for e in sorted((area_dir / "events").glob("*/")):
        out.append(event_report(e, surveys))
    return out


def format_reports(reports: list[Report]) -> str:
    lines = []
    for r in reports:
        lines.append(r.title)
        for s in r.steps:
            mark = "✗" if not s.done else ("!" if s.stale else "✓")
            text = f"  {mark} {s.name:9s} {s.note}"
            if s.stale:
                text += f"   [OUT OF DATE: {s.stale}]"
            lines.append(text.rstrip())
    return "\n".join(lines)


def status(area: str | Path) -> str:
    """The status text of an area (a path, or a name under $GPS_CAMPAIGNS)."""
    from gps_campaign.config import ROOT

    p = Path(area).expanduser()
    if not (p / "sites.yaml").exists() and (ROOT / p / "sites.yaml").exists():
        p = ROOT / p
    if not (p / "sites.yaml").exists():
        raise FileNotFoundError(f"no area {area!r}: no sites.yaml there nor under {ROOT}")
    return format_reports(area_reports(p.resolve()))
