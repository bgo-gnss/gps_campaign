"""Area settings from sites.yaml and the event onset from events.yaml."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from gps_campaign.analysis import DEFAULT_BEDROCK, event_onset, read_analysis, with_event

SITES = """\
area: testarea
name: Prófsvæði
plate: EURA
analysis:
  frame: itrf20
  background: [svin, SVIE]
  mark_sigma_mm: [4, 4, 8]
map:
  dem: ~/dem.nc
  labels:
    rate: {SP2T: [0.25c/0.15c, LB]}
  background_ylim: {n: [-30, 40]}
sites:
  SP2T: {aliases: [p2t]}
"""

EVENTS = """\
events:
  - id: testarea-2026-09-landslide
    kind: landslide
    region: testarea
    onset: 2026-09-27
"""


def test_read_analysis(tmp_path: Path) -> None:
    (tmp_path / "sites.yaml").write_text(SITES)
    a = read_analysis(tmp_path)
    assert (a.area, a.name, a.frame, a.plate) == ("testarea", "Prófsvæði", "itrf20", "EURA")
    assert a.background == ("SVIN", "SVIE")
    assert a.bedrock == DEFAULT_BEDROCK
    assert a.mark_sigma_mm == (4.0, 4.0, 8.0)
    assert a.dem == Path.home() / "dem.nc"
    assert a.label("rate", "SP2T", ("x", "y")) == ("0.25c/0.15c", "LB")
    assert a.label("total", "SP2T", ("x", "y")) == ("x", "y")
    assert a.background_ylim == {"n": (-30.0, 40.0)}


def test_minimal_sites_yaml(tmp_path: Path) -> None:
    (tmp_path / "sites.yaml").write_text("sites: {}\n")
    a = read_analysis(tmp_path)
    assert a.area == tmp_path.name and a.background == () and a.dem is None
    with pytest.raises(ValueError):
        _ = a.event_dir  # no event yet


def test_event_from_events_yaml(tmp_path: Path) -> None:
    (tmp_path / "sites.yaml").write_text(SITES)
    ev = tmp_path / "events.yaml"
    ev.write_text(EVENTS)
    assert event_onset("testarea-2026-09-landslide", ev) == dt.date(2026, 9, 27)
    a = with_event(read_analysis(tmp_path), "testarea-2026-09-landslide", ev)
    assert a.event_dir == tmp_path / "events" / "testarea-2026-09-landslide"
    with pytest.raises(KeyError):
        event_onset("nope", ev)


def test_survey_path_falls_back_to_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from gps_campaign import config

    (tmp_path / "area" / "2026-11-12").mkdir(parents=True)
    (tmp_path / "area" / "2026-11-12" / "survey.yaml").write_text("date: 2026-11-12\n")
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.chdir(tmp_path / "area")  # somewhere the relative path does not exist
    assert config.survey_path("area/2026-11-12") == tmp_path / "area" / "2026-11-12" / "survey.yaml"
    with pytest.raises(FileNotFoundError, match="GPS_CAMPAIGNS"):
        config.survey_path("area/1999-01-01")


def test_up_untrusted_from_sites_yaml(tmp_path: Path) -> None:
    from gps_campaign.marks import up_untrusted

    (tmp_path / "sites.yaml").write_text("horizontal_only:\n  st2s: Up +72 mm in 46 d\nsites: {}\n")
    assert up_untrusted(tmp_path) == {"ST2S": "Up +72 mm in 46 d"}
    assert up_untrusted(tmp_path / "nowhere") == {}
