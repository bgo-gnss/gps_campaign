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

Inputs that are frozen per survey (orbits, EOP, p01 tables) are copied under
inputs/ by ``stage``; nothing is written on gamit-p01 or the ananas share.
"""

from __future__ import annotations

import argparse

from gps_campaign.compare import compare
from gps_campaign.config import load
from gps_campaign.gamit import gamit
from gps_campaign.globk import globk
from gps_campaign.marks import remarks
from gps_campaign.stage import stage
from gps_campaign.track import track


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=("stage", "gamit", "globk", "track", "marks", "compare", "export", "all"))
    ap.add_argument("survey", help="survey dir or its survey.yaml")
    ap.add_argument("later", nargs="?", help="compare: the later survey")
    ap.add_argument("--bedrock", default="FAGC,SKFC,KVSK", help="compare: stations whose mean motion is removed")
    ap.add_argument("--sigma", default="5,5,10", help="export: realistic sigma N,E,U [mm]")
    ap.add_argument("--with-unfixed", action="store_true", help="export: keep marks with no fixed solution")
    ap.add_argument(
        "--epoch-shift",
        choices=("none", "plate"),
        default="none",
        help="export: ISN2016 of the survey-day position (none) or taken back to 2016.5 (plate)",
    )
    a = ap.parse_args()
    s = load(a.survey)
    if a.step == "export":
        from gps_campaign.export import export

        sig = tuple(float(v) for v in a.sigma.split(","))
        export(s, (sig[0], sig[1], sig[2]), a.with_unfixed, a.epoch_shift)
        return
    if a.step == "compare":
        if not a.later:
            ap.error("compare needs two surveys")
        compare(s, load(a.later), a.bedrock.split(","))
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
