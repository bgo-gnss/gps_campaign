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
gps-campaign compare  svinafellsheidi/2019-08-08 svinafellsheidi/2026-11-12
gps-campaign-slip     svinafellsheidi/2019-08-08 svinafellsheidi/2026-11-12 --out svinafellsheidi/onset_2026
gps-campaign-onset-plots svinafellsheidi/onset_2026
gps-campaign-bg-plots    svinafellsheidi/onset_2026
```

Run from `~/gps-data/campaigns` (survey paths are relative). Processing details,
the track settings and the marks rule: `docs/processing.md`. Roadmap: `PLAN.md`.

External tools: GAMIT/GLOBK 10.71 (`~/gg`), track, gfzrnx, trm2rinex (docker),
read-only mounts of gamit-p01 `/data` and rawgpsdata.
