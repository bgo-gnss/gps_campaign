"""The settings of an area's analysis, from ``<area>/sites.yaml``, and the
event an analysis refers to, from events.yaml (BGÓ 2026-12-04: no area,
station, date or figure placement in code).

sites.yaml::

    area: svinafellsheidi
    name: Svínafellsheiði          # in figure titles
    plate: EURA                    # export --epoch-shift plate
    analysis:
      frame: itrf14                # the stored detrend records used as background
      background: [SVIN, SVIE]     # the mean curve the marks follow before an event
      bedrock: [FAGC, SKFC, KVSK]  # compare: mean motion removed
      mark_sigma_mm: [5, 5, 10]    # one survey's mark position, N/E/U
    map:
      dem: ~/gps-data/gis/dem/arcticdem_2m_ll/svinafellsheidi.nc
      labels:                      # site: [offset, justify] per map
        rate: {SP2T: [0.25c/0.15c, LB]}
        total: {SP2T: [0.3c/0.15c, LB]}
        unresolved: {ST1N: [0.25c/0.2c, LB]}
      background_ylim: {n: [-30, 40], e: [-50, 30], u: [-100, 60]}
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

DEFAULT_FRAME = "itrf14"
DEFAULT_BEDROCK = ("FAGC", "SKFC", "KVSK")
DEFAULT_MARK_SIGMA = (5.0, 5.0, 10.0)


@dataclass(frozen=True)
class Analysis:
    """An area's analysis settings (sites.yaml) and, for slip, its event."""

    area: str
    name: str
    area_dir: Path
    frame: str = DEFAULT_FRAME
    background: tuple[str, ...] = ()
    bedrock: tuple[str, ...] = DEFAULT_BEDROCK
    mark_sigma_mm: tuple[float, float, float] = DEFAULT_MARK_SIGMA
    plate: str | None = None
    dem: Path | None = None
    labels: dict[str, dict[str, tuple[str, str]]] = field(default_factory=dict)
    background_ylim: dict[str, tuple[float, float]] = field(default_factory=dict)
    event_id: str | None = None
    onset: dt.date | None = None

    @property
    def event_dir(self) -> Path:
        """``<area>/events/<event id>/``: slip.csv, slip.json and the figures."""
        if not self.event_id:
            raise ValueError("no event: pass --event <events.yaml id>")
        return self.area_dir / "events" / self.event_id

    def label(self, figure: str, site: str, default: tuple[str, str]) -> tuple[str, str]:
        """(offset, justify) of a site's label on ``figure`` (rate|total|unresolved)."""
        return self.labels.get(figure, {}).get(site, default)


def read_analysis(area_dir: Path) -> Analysis:
    """The analysis settings of the area at ``area_dir`` (its sites.yaml)."""
    doc: dict[str, Any] = yaml.safe_load((area_dir / "sites.yaml").read_text()) or {}
    an = doc.get("analysis") or {}
    mp = doc.get("map") or {}
    labels = {
        fig: {site: (str(v[0]), str(v[1])) for site, v in (sites or {}).items()}
        for fig, sites in (mp.get("labels") or {}).items()
    }
    ylim = {k: (float(v[0]), float(v[1])) for k, v in (mp.get("background_ylim") or {}).items()}
    sig = tuple(float(v) for v in an.get("mark_sigma_mm", DEFAULT_MARK_SIGMA))
    return Analysis(
        area=str(doc.get("area", area_dir.name)),
        name=str(doc.get("name", doc.get("area", area_dir.name))),
        area_dir=area_dir,
        frame=str(an.get("frame", DEFAULT_FRAME)),
        background=tuple(str(s).upper() for s in an.get("background", [])),
        bedrock=tuple(str(s).upper() for s in an.get("bedrock", DEFAULT_BEDROCK)),
        mark_sigma_mm=(sig[0], sig[1], sig[2]),
        plate=doc.get("plate"),
        dem=Path(str(mp["dem"])).expanduser() if mp.get("dem") else None,
        labels=labels,
        background_ylim=ylim,
    )


def event_onset(event_id: str, events_file: str | Path | None = None) -> dt.date:
    """The onset of ``event_id`` in events.yaml (None: the deployed catalog)."""
    from geo_dataread.events import read_events

    for ev in read_events(events_file):
        if ev.id == event_id:
            return ev.onset
    raise KeyError(f"event {event_id!r} is not in events.yaml")


def with_event(a: Analysis, event_id: str, events_file: str | Path | None = None) -> Analysis:
    """``a`` with its event and the event's onset from events.yaml."""
    from dataclasses import replace

    return replace(a, event_id=event_id, onset=event_onset(event_id, events_file))
