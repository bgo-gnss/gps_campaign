"""Campaign GNSS processing in the IMO daily network (BGÓ 2026-12-02).

A survey (``<area>/<date>/survey.yaml``) is processed with GAMIT together with
continuous tie stations and then combined in GLOBK with gamit-p01's FINAL
h-files of that day, exactly as the daily IGb20 solution (``imo.24hr_itrf20``),
so the campaign points land in the frame of the continuous time series.

Steps (each reads survey.yaml; data under the survey dir, untracked):

    gps-campaign stage   SURVEY   rovers + ties -> rinex/ (RINEX 2.11, GPS, headers from the yaml)
    gps-campaign gamit   SURVEY   one GAMIT procdir gamit/<doy>/ -> h-file
    gps-campaign globk   SURVEY   glred with the day's p01 h-files -> globk/, results/coords.csv
    gps-campaign track   SURVEY   each occupation by track against bedrock refs -> results/marks.csv
    gps-campaign all     SURVEY   the four in turn
    gps-campaign marks   SURVEY   results/marks.csv again from track_runs.csv
    gps-campaign export  SURVEY   results/<area>_<date>_coords.csv: the file to hand out (ISN2016 too)
    gps-campaign compare EARLIER LATER            motion between surveys relative to bedrock
    gps-campaign slip    EARLIER LATER --event ID slip + rate since the event onset -> <area>/events/<ID>/
    gps-campaign plot    EARLIER LATER --event ID its figures (time series, rate map, total map, background)
    gps-campaign status  AREA                     what each survey/event has done, what is out of date

Area settings (background stations, bedrock, frame, plate, DEM, label
placement) are in <area>/sites.yaml; event onsets in events.yaml.

Inputs that are frozen per survey (orbits, EOP, p01 tables) are copied under
inputs/ by ``stage``; nothing is written on gamit-p01 or the ananas share.
"""

from __future__ import annotations

import argparse

from gps_campaign.analysis import read_analysis, with_event
from gps_campaign.compare import compare
from gps_campaign.config import load
from gps_campaign.gamit import gamit
from gps_campaign.globk import globk
from gps_campaign.marks import remarks
from gps_campaign.stage import stage
from gps_campaign.track import track


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    steps = ("stage", "gamit", "globk", "track", "marks", "compare", "export", "slip", "plot", "status", "all")
    ap.add_argument("step", choices=steps)
    ap.add_argument("survey", help="survey dir or its survey.yaml (status: the area)")
    ap.add_argument("later", nargs="?", help="compare/slip/plot: the later survey")
    ap.add_argument("--bedrock", help="compare: stations whose mean motion is removed (default: sites.yaml)")
    ap.add_argument("--event", help="slip/plot: the events.yaml id")
    ap.add_argument("--events-file", help="slip/plot: events.yaml (default: the deployed one)")
    ap.add_argument("--sigma", help="export: realistic sigma N,E,U [mm] (default: sites.yaml mark_sigma_mm)")
    ap.add_argument("--with-unfixed", action="store_true", help="export: keep marks with no fixed solution")
    ap.add_argument(
        "--epoch-shift",
        choices=("none", "plate"),
        default="none",
        help="export: ISN2016 of the survey-day position (none) or taken back to 2016.5 (plate)",
    )
    a = ap.parse_args()
    if a.step == "status":
        from gps_campaign.status import status

        print(status(a.survey))
        return
    s = load(a.survey)
    an = read_analysis(s["area_dir"])
    if a.step == "export":
        from gps_campaign.export import export

        sig = tuple(float(v) for v in a.sigma.split(",")) if a.sigma else an.mark_sigma_mm
        export(s, (sig[0], sig[1], sig[2]), a.with_unfixed, a.epoch_shift)
        return
    if a.step in ("compare", "slip", "plot"):
        if not a.later:
            ap.error(f"{a.step} needs two surveys")
        s1 = load(a.later)
        if a.step == "compare":
            compare(s, s1, a.bedrock.split(",") if a.bedrock else list(an.bedrock))
            return
        if not a.event:
            ap.error(f"{a.step} needs --event <events.yaml id>")
        ev = with_event(an, a.event, a.events_file)
        if a.step == "slip":
            from gps_campaign.slip import run_slip

            run_slip(s, s1, ev)
        else:
            from gps_campaign.background_plots import run_background_plots
            from gps_campaign.slip_plots import run_plots

            run_plots(ev)
            run_background_plots(ev, s1["day"])
            print(f"plot: {sorted(p.name for p in ev.event_dir.iterdir())}")
        return
    if a.step in ("stage", "all"):
        stage(s)
    if a.step in ("gamit", "all"):
        gamit(s)
    if a.step in ("globk", "all"):
        globk(s)
    if a.step in ("track", "all"):
        track(s)
    if a.step == "marks":
        remarks(s)


if __name__ == "__main__":
    main()
