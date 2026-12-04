# gps_campaign

Campaign GNSS processing (survey marks) in the IMO daily network. Created 2026-12-03
from `~/gps-data/campaigns/tools/` (first commit = those files verbatim).

- **Code here, data in `~/gps-data/campaigns/`** (`GPS_CAMPAIGNS`): `<area>/sites.yaml`,
  `<area>/<date>/survey.yaml`, `results/{coords,track_runs,marks,ties_check}.csv`.
  Never put survey data or results in this repo.
- Modules: `config` (paths, `load`), `util`, `stage`, `gamit`, `globk`, `track`, `marks`,
  `compare`, `export`, `analysis` (sites.yaml `analysis:`/`map:` + events.yaml onset),
  `slip` (Hooper-style slip, `slip_row` pure), `slip_plots`, `background_plots`, `status`
  (read-only: steps done, outputs older than inputs; GAMIT vs re-staged RINEX by content), `cli`.
  Result csvs go through `util.write_if_changed` (same text = file and mtime untouched).
  No area, station, date or label placement in code: they live in `<area>/sites.yaml`.
  `PLAN.md` = roadmap.
- `marks.csv` is the coordinate product (track, ≥ min_fixed, largest agreeing group);
  `coords.csv` (GLOBK) is reference only (σ cm–dm on short occupations).
- Refactors must reproduce `marks.csv`, `compare_*.csv` and `slip.csv` byte for byte.
- Install in the `gpslibrary` mamba env: `python -m pip install -e . --no-deps`.
- Processing details and BGÓ's decisions: `docs/processing.md`.
