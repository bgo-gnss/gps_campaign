# gps_campaign

Campaign GNSS processing (survey marks) in the IMO daily network. Created 2026-12-03
from `~/gps-data/campaigns/tools/` (first commit = those files verbatim).

- **Code here, data in `~/gps-data/campaigns/`** (`GPS_CAMPAIGNS`): `<area>/sites.yaml`,
  `<area>/<date>/survey.yaml`, `results/{coords,track_runs,marks,ties_check}.csv`.
  Never put survey data or results in this repo.
- Modules: `campaign.py` (stage → gamit → globk → track → marks, compare),
  `onset_slip.py` (slip since an event), `onset_plots.py` / `onset_bg_plots.py` (figures).
  `PLAN.md` = roadmap (split campaign.py into modules, tests, yaml instead of hard-coding).
- `marks.csv` is the coordinate product (track, ≥ min_fixed, largest agreeing group);
  `coords.csv` (GLOBK) is reference only (σ cm–dm on short occupations).
- Refactors must reproduce `marks.csv`, `compare_*.csv` and `slip.csv` byte for byte.
- Install in the `gpslibrary` mamba env: `python -m pip install -e . --no-deps`.
- Processing details and BGÓ's decisions: `docs/processing.md`.
