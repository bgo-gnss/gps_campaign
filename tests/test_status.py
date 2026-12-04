"""gps-campaign status: steps found, stale outputs, re-staged-but-same RINEX;
write_if_changed keeps a file (and its time) when the text is the same."""

from __future__ import annotations

import os
from pathlib import Path

from gps_campaign.status import area_reports, format_reports, rinex_changed
from gps_campaign.util import write_if_changed


def touch(p: Path, text: str = "x\n", t: float | None = None) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    if t is not None:
        os.utime(p, (t, t))
    return p


def survey(area: Path, date: str = "2026-11-12") -> Path:
    d = area / date
    touch(d / "survey.yaml", f"date: {date}\noccupations: [{{}}, {{}}]\n")
    return d


def test_write_if_changed_keeps_the_time(tmp_path: Path) -> None:
    p = touch(tmp_path / "a.csv", "a,b\r\n1,2\r\n", t=1000.0)
    with write_if_changed(p) as fh:
        fh.write("a,b\r\n1,2\r\n")
    assert p.stat().st_mtime == 1000.0
    with write_if_changed(p) as fh:
        fh.write("a,b\r\n1,3\r\n")
    assert p.read_text(newline="") == "a,b\r\n1,3\r\n"
    assert p.stat().st_mtime > 1000.0


def test_missing_and_done_steps(tmp_path: Path) -> None:
    area = tmp_path / "area"
    touch(area / "sites.yaml", "sites: {}\n")
    d = survey(area)
    touch(d / "rinex" / "occupations.yaml", "- {site: SP1T}\n- {site: SP2T}\n", t=100)
    touch(d / "results" / "track_runs.csv", "site,ref\nSP1T,SVIE\nSP1T,SVIN\n", t=200)
    touch(d / "results" / "marks.csv", "site,quality\nSP1T,agree\n", t=150)  # older than track_runs
    text = format_reports(area_reports(area))
    assert "✗ gamit" in text and "✗ globk" in text
    assert "✓ stage     2 occupations (2 in survey.yaml)" in text
    assert "2 runs, refs SVIE+SVIN" in text
    assert "! marks" in text and "OUT OF DATE: older than track_runs.csv" in text


def test_ties_absent_from_p01_are_named(tmp_path: Path) -> None:
    area = tmp_path / "area"
    touch(area / "sites.yaml", "sites: {}\n")
    d = survey(area)
    touch(d / "results" / "coords.csv", "site\nA\nB\n")
    touch(d / "results" / "ties_check.csv", "site,dn_mm,de_mm,du_mm,in_p01_day\nA,1.0,-2.5,0.3,yes\nB,,,,no\n")
    text = format_reports(area_reports(area))
    assert "ties within 2.5 mm of p01 (not in p01's day: B)" in text


def test_restaged_rinex_with_the_same_data_is_not_stale(tmp_path: Path) -> None:
    d = tmp_path / "s"
    body = "     2.11           OBSERVATION DATA    G                   RINEX VERSION / TYPE\n 26 11 12 10  0  0.0\n"
    touch(
        d / "gamit" / "rinex" / "sp1t3160.26o",
        "gfzrnx-1.15-8044    FILE CONVERSION     20261202 132340 UTC COMMENT\n" + body,
    )
    touch(d / "rinex" / "sp1t3160.26o", "gfzrnx-1.15-8044    FILE CONVERSION     20261202 133644 UTC COMMENT\n" + body)
    assert rinex_changed(d) == []
    touch(d / "rinex" / "sp1t3160.26o", body + " 26 11 12 10  0 15.0\n")
    assert rinex_changed(d) == ["sp1t3160.26o"]
