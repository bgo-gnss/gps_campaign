"""The background stations with their detrend curves (BGÓ 2026-12-02): the
plate-removed series with each station's stored curve and the MEAN curve the
campaign marks were detrended with (slip.py), and the series detrended with
that mean curve. Each curve is drawn through its station's data (offset =
median of the pre-onset residual), the way a curve is put through a mark's
first survey. Part of ``gps-campaign plot``.
"""

from __future__ import annotations

import datetime as dt
import json

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from gps_analysis.detrend import evaluate_record  # noqa: E402

from gps_campaign import slip as o  # noqa: E402
from gps_campaign.analysis import Analysis  # noqa: E402

#: per background station, in analysis.background order: dots, own curve, grey dots
COLOURS = ("#8c564b", "#ff7f0e", "#2ca02c", "#9467bd")
CURVES = ("0.35", "k", "0.2", "0.5")
GREYS = ("0.8", "0.6", "0.7", "0.5")


def run_background_plots(a: Analysis, end: dt.date) -> None:
    """svie_svin-style figures of ``a.background`` up to ``end`` into ``a.event_dir``."""
    if a.onset is None:
        raise ValueError("no onset: the analysis needs its event (with_event)")
    out, stas, onset = a.event_dir, list(a.background), a.onset
    COL = {s: COLOURS[i % len(COLOURS)] for i, s in enumerate(stas)}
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
    t_first = min(data[s][1][0] for s in stas)
    tg = np.linspace(t_first - 0.05, o.fyear(dt.datetime.combine(end, dt.time())) + 0.08, 3000)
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
                color=CURVES[stas.index(s) % len(CURVES)],
                lw=1.2,
                label=f"{s}: eigin detrend-ferill" if i == 0 else None,
            )
            ax[i].plot(
                tgd,
                g_mean[:, i],
                "--",
                color="purple",
                lw=1.2,
                label=f"meðalferill {'+'.join(stas)} (notaður á mælipunktana)" if i == 0 and s == stas[0] else None,
            )
    for i in range(3):
        ax[i].axvline(onset, color="r", lw=1)
        ax[i].set_ylabel(labels[i])
        ax[i].grid(alpha=0.3)
    ax[0].legend(fontsize=8, ncol=2, loc="lower left")
    ax[0].set_title(
        f"{' og '.join(stas)}, plötuhreyfing fjarlægð ({a.frame}), með detrend-ferlunum "
        f"(lína + árstíð + þrep); rautt: upphaf {onset:%d.%m.%Y}",
        fontsize=10,
    )
    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(out / f"background_curves.{ext}", dpi=150)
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
                color=GREYS[stas.index(s) % len(GREYS)],
                label=f"{s} − eigin ferill" if i == 0 else None,
                zorder=0,
            )
    for i in range(3):
        ax[i].axvline(onset, color="r", lw=1)
        ax[i].axhline(0, color="k", lw=0.5)
        ax[i].set_ylabel(labels[i])
        ax[i].grid(alpha=0.3)
    for i, k in enumerate("neu"):
        if k in a.background_ylim:
            ax[i].set_ylim(*a.background_ylim[k])
    ax[0].legend(fontsize=8, ncol=4, loc="lower left")
    ax[0].set_title(
        f"{' og '.join(stas)} detrendaðar ({a.frame}): litað = með meðalferlinum (eins og mælipunktarnir), "
        f"grátt = með eigin ferli; rautt: upphaf {onset:%d.%m.%Y}",
        fontsize=10,
    )
    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(out / f"background_detrended.{ext}", dpi=150)
    plt.close(fig)
    for s in stas:
        print(s, "rate N/E/U mm/yr:", [round(v, 1) for v in (own[s][-1] - own[s][-500])[:3] / (tg[-1] - tg[-500])])
    print("mean rate N/E/U mm/yr:", [round(v, 1) for v in (mean[-1] - mean[-500]) / (tg[-1] - tg[-500])])
