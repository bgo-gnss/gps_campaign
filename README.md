# gps_campaign

Campaign (survey-mark) GNSS processing in the IMO daily network. A survey is
processed with GAMIT, combined in GLOBK with gamit-p01's daily h-files, and each
short occupation is resolved with track against the continuous stations at their
same-day network position. Two surveys are then compared relative to bedrock, or
reduced to slip and rate since an event (Hooper et al. 2011 method).

Code lives here; the data tree (one `<area>/sites.yaml`, one
`<area>/<date>/survey.yaml` per survey, and every result) lives in
`~/gps-data/campaigns/` (override with `GPS_CAMPAIGNS`).

```bash
gps-campaign stage|gamit|globk|track|all  svinafellsheidi/2026-11-12
gps-campaign marks    svinafellsheidi/2026-11-12
gps-campaign export   svinafellsheidi/2026-11-12 [--epoch-shift plate] [--with-unfixed]  # → results/<area>_<date>_coords.csv
gps-campaign compare  svinafellsheidi/2019-08-08 svinafellsheidi/2026-11-12
gps-campaign slip     svinafellsheidi/2019-08-08 svinafellsheidi/2026-11-12 --event svinafellsheidi-2026-09-landslide
gps-campaign plot     svinafellsheidi/2019-08-08 svinafellsheidi/2026-11-12 --event svinafellsheidi-2026-09-landslide
gps-campaign status   svinafellsheidi     # each survey's steps, events, what is out of date
```

`slip` and `plot` write to `<area>/events/<event id>/`: slip.csv, slip.json (what it was
made from: surveys, detrend records, frame offset, version), ts_full, ts_event, rate_map,
total_map, background_curves, background_detrended (png + pdf). The onset comes from
events.yaml; the background stations, bedrock, frame, plate, mark σ, DEM and map label
placement from the area's `sites.yaml` (`analysis:` and `map:` blocks, see
`src/gps_campaign/analysis.py`).

The file to hand out is `export`'s `results/<area>_<date>_coords.csv`: the mark (antenna height
removed), IGb20 at the survey epoch (lat/lon/h GRS80 + ECEF), ISN2016 east/north (survey-day
position by default, or back to 2016.5 on the plate from sites.yaml `plate`), realistic σ
5/5/10 mm, quality; unfixed marks left out. `marks.csv` is the internal product.

Survey and area paths may be given relative to `~/gps-data/campaigns` from any directory.
Result files are rewritten only when their content changes, so `status` can trust file times. Processing details,
the track settings and the marks rule: `docs/processing.md`. Roadmap: `PLAN.md`.

External tools: GAMIT/GLOBK 10.71 (`~/gg`), track, gfzrnx, trm2rinex (docker),
read-only mounts of gamit-p01 `/data` and rawgpsdata.
