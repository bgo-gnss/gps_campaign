#!/usr/bin/env python3
"""SVIE/SVIN with their detrend curves (BGÓ 2026-12-02): the plate-removed
series with each station's stored curve and the MEAN curve the campaign marks
were detrended with (onset_slip.py), and the series detrended with that mean
curve. Each curve is drawn through its station's data (offset = median of the
pre-onset residual), the way a curve is put through a mark's first survey.

    python3 tools/onset_bg_plots.py svinafellsheidi/onset_2026 --onset 2026-09-27
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from gps_analysis.detrend import evaluate_record  # noqa: E402

from gps_campaign import onset_slip as o  # noqa: E402

COL = {"SVIE": "#ff7f0e", "SVIN": "#8c564b"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--stations", default="SVIE,SVIN")
    ap.add_argument("--onset", default="2026-09-27")
    ap.add_argument("--frame", default="itrf14")
    a = ap.parse_args()
    out = Path(a.out)
    stas = a.stations.split(",")
    onset = dt.date.fromisoformat(a.onset)
    recs = json.load(open(o.CFG / f"detrend_params.{a.frame}.json"))
    recs = recs.get("stations", recs)
    data = {}
    for s in stas:
        d = o.pos_series(s, a.frame)
        days = sorted(d)
        t = np.array([dt.datetime.strptime(k, "%Y%m%d") + dt.timedelta(hours=12) for k in days])
        ty = np.array([o.fyear(x) for x in t])
        x = np.array([d[k] for k in days])
        v = o.plate_velocity_neu(s, reference={"itrf14": "ITRF2014", "itrf20": "ITRF2020"}[a.frame]) * 1000
        x = x - np.outer(ty - ty[0], v)  # plate removed, as gpsplot --ref plate
        x = x - x[: min(20, len(x))].mean(axis=0)  # zero at the start, as gpsplot stack
        data[s] = (t, ty, x)
    tg = np.linspace(2018.4, 2026.95, 3000)
    tgd = [dt.datetime(int(y), 1, 1) + dt.timedelta(days=(y - int(y)) * 365.25) for y in tg]
    own = {s: evaluate_record(recs[s], tg).T for s in stas}  # plate removed model, N E U
    mean = np.mean([own[s] for s in stas], axis=0)
    pre = {s: data[s][0] < dt.datetime.combine(onset, dt.time()) for s in stas}

    def through(s: str, model: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """the model at the station's epochs and on the grid, offset onto its pre-onset data."""
        t, ty, x = data[s]
        m = np.array([np.interp(ty, tg, model[:, i]) for i in range(3)]).T
        off = np.median((x - m)[pre[s]], axis=0)
        return m + off, model + off

    labels = ("North [mm]", "East [mm]", "Up [mm]")
    # 1: series + curves
    fig, ax = plt.subplots(3, 1, figsize=(11, 11), sharex=True)
    for s in stas:
        t, ty, x = data[s]
        _, g_own = through(s, own[s])
        _, g_mean = through(s, mean)
        for i in range(3):
            ax[i].plot(t, x[:, i], ".", ms=2.5, color=COL[s], alpha=0.6, label=s if i == 0 else None)
            ax[i].plot(
                tgd,
                g_own[:, i],
                "-",
                color="k" if s == "SVIE" else "0.35",
                lw=1.2,
                label=f"{s}: eigin detrend-ferill" if i == 0 else None,
            )
            ax[i].plot(
                tgd,
                g_mean[:, i],
                "--",
                color="purple",
                lw=1.2,
                label="meðalferill SVIN+SVIE (notaður á mælipunktana)" if i == 0 and s == stas[0] else None,
            )
    for i in range(3):
        ax[i].axvline(onset, color="r", lw=1)
        ax[i].set_ylabel(labels[i])
        ax[i].grid(alpha=0.3)
    ax[0].legend(fontsize=8, ncol=2, loc="lower left")
    ax[0].set_title(
        f"SVIE og SVIN, plötuhreyfing fjarlægð ({a.frame}), með detrend-ferlunum "
        f"(lína + árstíð + þrep 2021.67); rautt: upphaf {onset:%d.%m.%Y}",
        fontsize=10,
    )
    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(out / f"svie_svin_curves.{ext}", dpi=150)
    plt.close(fig)
    # 2: detrended with the mean curve (as the marks) and with their own
    fig, ax = plt.subplots(3, 1, figsize=(11, 11), sharex=True)
    for s in stas:
        t, ty, x = data[s]
        m_mean, _ = through(s, mean)
        m_own, _ = through(s, own[s])
        for i in range(3):
            ax[i].plot(
                t,
                (x - m_mean)[:, i],
                ".",
                ms=2.5,
                color=COL[s],
                alpha=0.7,
                label=f"{s} − meðalferill" if i == 0 else None,
            )
            ax[i].plot(
                t,
                (x - m_own)[:, i],
                ".",
                ms=1.2,
                color="0.6" if s == "SVIE" else "0.8",
                label=f"{s} − eigin ferill" if i == 0 else None,
                zorder=0,
            )
    for i in range(3):
        ax[i].axvline(onset, color="r", lw=1)
        ax[i].axhline(0, color="k", lw=0.5)
        ax[i].set_ylabel(labels[i])
        ax[i].grid(alpha=0.3)
    ax[0].set_ylim(-30, 40)
    ax[1].set_ylim(-50, 30)
    ax[2].set_ylim(-100, 60)
    ax[0].legend(fontsize=8, ncol=4, loc="lower left")
    ax[0].set_title(
        f"SVIE og SVIN detrendaðar ({a.frame}): litað = með meðalferlinum (eins og mælipunktarnir), "
        f"grátt = með eigin ferli; rautt: upphaf {onset:%d.%m.%Y}",
        fontsize=10,
    )
    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(out / f"svie_svin_detrended_mean.{ext}", dpi=150)
    plt.close(fig)
    for s in stas:
        print(s, "rate N/E/U mm/yr:", [round(v, 1) for v in (own[s][-1] - own[s][-500])[:3] / (tg[-1] - tg[-500])])
    print("mean rate N/E/U mm/yr:", [round(v, 1) for v in (mean[-1] - mean[-500]) / (tg[-1] - tg[-500])])


if __name__ == "__main__":
    main()
