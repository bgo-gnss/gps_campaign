# gps_campaign

Campaign GNSS processing (survey marks) in the IMO daily network. Created 2026-12-03
from `~/gps-data/campaigns/tools/` (first commit = those files verbatim).

- **Code here, data in `~/gps-data/campaigns/`** (`GPS_CAMPAIGNS`): `<area>/sites.yaml`,
  `<area>/<date>/survey.yaml`, `results/{coords,track_runs,marks,ties_check}.csv`.
  Never put survey data or results in this repo.
- Modules (split 2026-12-04, PLAN step 2): `config` (paths, `load`), `util` (run, RINEX header,
  `neu_diff`, `xyz_to_llh`), `stage`, `gamit`, `globk`, `track`, `marks`, `compare`, `export`,
  `cli` (`gps-campaign`); `onset_slip` / `onset_plots` / `onset_bg_plots` = slip since an event
  and its figures (separate scripts until PLAN step 4). `PLAN.md` = roadmap.
- `marks.csv` is the coordinate product (track, ≥ min_fixed, largest agreeing group);
  `coords.csv` (GLOBK) is reference only (σ cm–dm on short occupations).
- Refactors must reproduce `marks.csv`, `compare_*.csv` and `slip.csv` byte for byte.
- Install in the `gpslibrary` mamba env: `python -m pip install -e . --no-deps`.
- Processing details and BGÓ's decisions: `docs/processing.md`.
