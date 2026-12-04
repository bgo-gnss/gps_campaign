#!/usr/bin/env python3
"""Figures of onset_slip.py's slip.csv: time series (marks + the continuous
stations detrended with the same mean curve) and a rate map (mm/day).

    python3 tools/onset_plots.py svinafellsheidi/onset_2026 --onset 2026-09-27
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import math
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

from gps_campaign import onset_slip as o  # noqa: E402

DEM = Path.home() / "gps-data/gis/dem/arcticdem_2m_ll/svinafellsheidi.nc"


def series(stas: list[str], frame: str, t0: dt.datetime) -> dict[str, tuple[list[dt.date], np.ndarray]]:
    """Each continuous station's .pos detrended with the MEAN curve, zero at t0."""
    bg = o.background(stas, frame)
    out = {}
    for s in stas:
        d = o.pos_series(s, frame)
        days = sorted(d)
        t = [dt.datetime.strptime(k, "%Y%m%d") + dt.timedelta(hours=12) for k in days]
        mean = np.array([np.mean([bg[x](o.fyear(ti)) for x in stas], axis=0) for ti in t])
        r = np.array([d[k] for k in days]) - mean
        r0 = o.near({k: v for k, v in zip(days, r, strict=True)}, t0.date(), 3)
        out[s] = ([ti.date() for ti in t], r - r0)
    return out


def ts_figure(
    rows: list[dict], onset: dt.datetime, out: Path, stas: list[str], frame: str, start: dt.date, name: str
) -> None:
    t2019 = dt.datetime.fromisoformat(rows[0]["t0"])
    # the full view: the stations zeroed at the first survey (as the marks);
    # the zoom: at the onset, so their dots compare with the marks' lines
    cont = series(stas, frame, t2019 if start.year < 2026 else onset)
    fig, ax = plt.subplots(3, 1, figsize=(10, 10), sharex=True)
    marks = [r for r in rows if r["q0"] != "network"]
    cmap = plt.get_cmap("tab10")
    for i, comp in enumerate("neu"):
        a = ax[i]
        for s, (t, r) in cont.items():
            m = np.array([x >= start for x in t])
            a.plot(
                np.array(t)[m],
                r[m, i],
                ".",
                ms=2,
                color="0.55" if s == "SVIE" else "0.8",
                label=f"{s} (dagslausnir, 0 við {'upphaf' if start.year == 2026 else 'mælingu 2019'})"
                if i == 0
                else None,
                zorder=1,
            )
        for k, r in enumerate(marks):
            col = cmap(k % 10)
            ls = "-" if r["usable"] == "True" else ":"
            t0, t1 = dt.datetime.fromisoformat(r["t0"]), dt.datetime.fromisoformat(r["t1"])
            v = float(r[f"slip_{comp}_mm"])
            sg = float(r[f"sig_{comp}_mm"])
            a.plot([max(t0.date(), start), onset.date(), t1.date()], [0, 0, v], ls, color=col, lw=1.2, zorder=2)
            a.errorbar(
                [t1.date()],
                [v],
                yerr=[sg],
                fmt="o" if r["usable"] == "True" else "o",
                mfc=col if r["usable"] == "True" else "white",
                color=col,
                ms=5,
                capsize=2,
                zorder=3,
                label=(r["site"] + ("" if r["usable"] == "True" else " (2019 óleyst)")) if i == 0 else None,
            )
            if t0.date() >= start:
                a.plot([t0.date()], [0], "o", color=col, ms=5, zorder=3)
        for r in (x for x in rows if x["q0"] == "network"):
            t1 = dt.datetime.fromisoformat(r["t1"])
            a.plot(
                [t1.date()],
                [float(r[f"slip_{comp}_mm"])],
                "s",
                mfc="none",
                color="k",
                ms=7,
                zorder=4,
                label="SVIN/SVIE, sama aðferð" if i == 0 and r["site"] == stas[0] else None,
            )
        a.axvline(onset.date(), color="r", lw=1)
        a.axhline(0, color="0.5", lw=0.5)
        a.set_ylabel({"n": "North", "e": "East", "u": "Up"}[comp] + " [mm]")
        a.grid(alpha=0.3)
    ax[0].set_title(
        f"Færsla mælipunkta á Svínafellsheiði frá upphafi skriðs {onset:%d.%m.%Y}\n"
        f"bakgrunnur = meðalferill {'+'.join(stas)} (detrend, {frame}) í gegnum mælingu "
        f"{t2019:%d.%m.%Y}",
        fontsize=10,
    )
    ax[0].legend(fontsize=7, ncol=4, loc="upper left")
    if start.year < 2026:
        ax[2].xaxis.set_major_locator(mdates.YearLocator())
        ax[2].xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    else:
        ax[2].xaxis.set_major_locator(mdates.DayLocator(bymonthday=(1, 15)))
        ax[2].xaxis.set_major_formatter(mdates.DateFormatter("%d.%m"))
    ax[2].set_xlim(start, dt.date(2026, 12, 10))
    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(out / f"{name}.{ext}", dpi=150)
    plt.close(fig)


def map_figure(rows: list[dict], out: Path, onset: dt.datetime, stas: list[str]) -> None:
    import pygmt

    lon = [float(r["lon"]) for r in rows]
    lat = [float(r["lat"]) for r in rows]
    region = [min(lon) - 0.004, max(lon) + 0.004, min(lat) - 0.0016, max(lat) + 0.0028]
    fig = pygmt.Figure()
    pygmt.config(
        MAP_FRAME_TYPE="plain", FORMAT_GEO_MAP="D", FORMAT_FLOAT_MAP="%.3f", FONT_ANNOT_PRIMARY="8p", FONT_LABEL="9p"
    )
    proj = "M16c"
    pygmt.makecpt(cmap="gray", series=[300, 1100], reverse=True)
    fig.grdimage(grid=str(DEM), region=region, projection=proj, cmap=True, shading="+a315+nt0.8", transparency=55)
    fig.grdcontour(
        grid=str(DEM),
        region=region,
        projection=proj,
        levels=20,
        annotation="100+f6p,gray30",
        pen=["a0.5p,gray40", "c0.2p,gray55"],
    )
    fig.basemap(region=region, projection=proj, frame=["WSne", "xa0.01", "ya0.002"])
    scale = 1.0  # cm per mm/day
    dlon = (region[1] - region[0]) / 16.0
    for r in rows:
        x, y = float(r["lon"]), float(r["lat"])
        if r["usable"] != "True" and r["q0"] != "network":
            unresolved(fig, r, x, y)
            continue
        vn, ve, vu = float(r["rate_n_mm_d"]), float(r["rate_e_mm_d"]), float(r["rate_u_mm_d"])
        days = float(r["days_since_onset"])
        sn, se = float(r["sig_n_mm"]) / days, float(r["sig_e_mm"]) / days
        good = r["usable"] == "True"
        net = r["q0"] == "network"
        col = "black" if net else ("red3" if good else "gray50")
        fig.velo(
            data=np.array([[x, y, ve, vn, se, sn, 0]]),
            spec=f"e{scale}c/0.39/0",
            vector="0.35c+p1p+e+gred",
            pen=f"1.6p,{col}",
            fill=col,
            uncertaintyfill="red@70" if good else "gray@80",
        )
        draw_vertical(fig, x, y, vu, float(r["sig_u_mm"]) / days, scale, dlon)
        fig.plot(x=[x], y=[y], style="c0.22c" if not net else "s0.3c", fill="white", pen=f"1p,{col}")
        # labels beside the mark; the crowded SE corner gets its own sides
        side = {
            "SP2T": ("0.25c/0.15c", "LB"),
            "SP4T": ("-0.25c/0.15c", "RB"),
            "SP1T": ("0.25c/-0.2c", "LT"),
            "SP3B": ("-0.25c/-0.1c", "RT"),
            "ST2S": ("0c/-0.35c", "CT"),
            "ST2N": ("-0.25c/0.1c", "RB"),
        }.get(r["site"], ("0.2c/-0.3c", "LT"))
        fig.text(
            x=x,
            y=y,
            text=f"{r['site']} U{vu:+.1f}",
            offset=side[0],
            justify=side[1],
            font="7p,Helvetica-Bold,black",
            fill="white@30",
        )
    # SVIN/SVIE from their daily solutions over the SAME period (onset ->
    # the second survey's day), detrended with the same mean curve: blue
    t1 = dt.datetime.fromisoformat(rows[0]["t1"])
    days = (t1 - onset).total_seconds() / 86400
    for s, (t, r) in series(stas, "itrf14", onset).items():
        v = o.near({ti.strftime("%Y%m%d"): ri for ti, ri in zip(t, r, strict=True)}, t1.date(), 1) / days
        row = next(x for x in rows if x["site"] == s)
        fig.velo(
            data=np.array([[float(row["lon"]), float(row["lat"]), v[1], v[0], 0, 0, 0]]),
            spec=f"e{scale}c/0.39/0",
            vector="0.3c+p1p+e+gblue",
            pen="1.4p,blue3",
            fill="blue3",
        )
        print(
            f"{s} daily series {onset:%d.%m}-{t1:%d.%m}: N {v[0]:.2f} E {v[1]:.2f} U {v[2]:.2f} mm/d; "
            f"survey method N {float(row['rate_n_mm_d']):.2f} E {float(row['rate_e_mm_d']):.2f} U {float(row['rate_u_mm_d']):.2f}"
        )
    # legend
    lx, ly = region[0] + 0.0015, region[3] - 0.0012
    fig.velo(
        data=np.array([[lx, ly, 1.0, 0, 0, 0, 0]]),
        spec=f"e{scale}c/0.39/0",
        vector="0.35c+p1p+e+gred",
        pen="1.6p,red3",
        fill="red3",
    )
    fig.text(
        x=lx, y=ly, text="1 mm/dag lárétt", offset="0c/0.3c", justify="LB", font="8p,Helvetica-Bold", fill="white@20"
    )
    draw_vertical(fig, lx + 2.4 * dlon, ly - 0.0003, 1.0, 0.0, scale, dlon)
    fig.text(
        x=lx + 2.4 * dlon,
        y=ly,
        text="1 mm/dag upp",
        offset="0.25c/0c",
        justify="LM",
        font="8p,Helvetica-Bold",
        fill="white@20",
    )
    for k, line in enumerate(
        (
            f"Hraði frá {onset:%d.%m.%Y} til 12.11.2026 (46 d): rautt lárétt, appelsínugult lóðrétt (upp = norður), 1σ sporbaugar/strik",
            "svart: SVIN/SVIE, sama aðferð; blátt: SVIN/SVIE úr dagslausnum, sama tímabil; grátt: 2019 óleyst, engin færsla",
        )
    ):
        fig.text(
            position="BL",
            offset=f"0.2c/{0.2 + 0.4 * (1 - k)}c",
            font="7p,Helvetica,black",
            fill="white@20",
            justify="BL",
            text=line,
        )
    fig.savefig(str(out / "onset_rate_map.png"), dpi=200)
    fig.savefig(str(out / "onset_rate_map.pdf"))


UP_COLOUR = "darkorange3"


def draw_vertical(fig, x: float, y: float, u: float, su: float, scale: float, dlon: float) -> None:  # noqa: ANN001
    """The vertical at the mark: an arrow from it, up drawn north, down
    south (``scale`` cm per unit), its 1-σ as a black bar about the tip."""
    k = scale * dlon * math.cos(math.radians(y))  # degrees of latitude per unit
    fig.plot(
        data=np.array([[x, y, 90 if u >= 0 else -90, abs(u) * scale]]),
        style="v0.2c+e+a40",
        pen=f"1.2p,{UP_COLOUR}",
        fill=UP_COLOUR,
    )
    fig.plot(x=[x, x], y=[y + (u - su) * k, y + (u + su) * k], pen="0.8p,black")


def unresolved(fig, r: dict, x: float, y: float) -> None:  # noqa: ANN001
    """A mark whose first survey did not fix (dm-m): no displacement drawn,
    a grey circle and its name only (BGÓ 2026-12-02)."""
    fig.plot(x=[x], y=[y], style="c0.22c", fill="white", pen="1p,gray50")
    off, just = ("0.25c/0.2c", "LB") if r["site"] == "ST1N" else ("0.3c/-0.15c", "LT")
    fig.text(
        x=x,
        y=y,
        text=f"{r['site']} (2019 óleyst)",
        offset=off,
        justify=just,
        font="6p,Helvetica,gray30",
        fill="white@40",
    )


TOTAL_PEN = "1.6p,purple"  # as gps_plot maps.TOTAL_PEN (SEY/ISA totals, T bar)
TOTAL_BAR = "0.25c"


def total_map(rows: list[dict], out: Path, onset: dt.datetime, stas: list[str]) -> None:
    """The displacement since the onset: purple T lines (horizontal, 1-σ
    ellipse at the end) and the vertical as an arrow beside the mark (up drawn
    north, down south, 1-σ bar in black), as the SEY/ISA track maps."""
    import pygmt

    lon = [float(r["lon"]) for r in rows]
    lat = [float(r["lat"]) for r in rows]
    region = [min(lon) - 0.0055, max(lon) + 0.0065, min(lat) - 0.0016, max(lat) + 0.0028]
    width = 16.0
    fig = pygmt.Figure()
    pygmt.config(MAP_FRAME_TYPE="plain", FORMAT_GEO_MAP="D", FORMAT_FLOAT_MAP="%.3f", FONT_ANNOT_PRIMARY="8p")
    proj = f"M{width}c"
    pygmt.makecpt(cmap="gray", series=[300, 1100], reverse=True)
    fig.grdimage(grid=str(DEM), region=region, projection=proj, cmap=True, shading="+a315+nt0.8", transparency=55)
    fig.grdcontour(
        grid=str(DEM),
        region=region,
        projection=proj,
        levels=20,
        annotation="100+f6p,gray30",
        pen=["a0.5p,gray40", "c0.2p,gray55"],
    )
    fig.basemap(region=region, projection=proj, frame=["WSne", "xa0.01", "ya0.002"])
    scale = 0.025  # cm per mm: 100 mm = 2.5 cm
    dlon = (region[1] - region[0]) / width  # degrees of longitude per cm

    def tip(x: float, y: float, e_mm: float, n_mm: float) -> tuple[float, float]:
        return x + e_mm * scale * dlon, y + n_mm * scale * dlon * math.cos(math.radians(y))

    t1 = dt.datetime.fromisoformat(rows[0]["t1"])
    cont = series(stas, "itrf14", onset)
    for r in rows:
        x, y = float(r["lon"]), float(r["lat"])
        if r["usable"] != "True" and r["q0"] != "network":
            unresolved(fig, r, x, y)
            continue
        n, e, u = (float(r[f"slip_{k}_mm"]) for k in "neu")
        sn, se, su = (float(r[f"sig_{k}_mm"]) for k in "neu")
        good, net = r["usable"] == "True", r["q0"] == "network"
        col = "purple" if (good or net) else "gray50"
        # horizontal: T line + 1-sigma ellipse at its end
        fig.plot(
            data=np.array([[x, y, math.degrees(math.atan2(n, e)), math.hypot(n, e) * scale]]),
            style=f"v{TOTAL_BAR}+et",
            pen=TOTAL_PEN.replace("purple", col),
        )
        tx, ty = tip(x, y, e, n)
        fig.plot(
            data=np.array([[tx, ty, 0 if se >= sn else 90, 2 * max(se, sn) * scale, 2 * min(se, sn) * scale]]),
            style="e",
            pen=f"0.6p,{col}",
            fill=f"{'purple' if col == 'purple' else 'gray'}@80",
        )
        if net:  # the station's daily series over the same period, thin blue T
            tt, rr = cont[r["site"]]
            v = o.near({ti.strftime("%Y%m%d"): ri for ti, ri in zip(tt, rr, strict=True)}, t1.date(), 1)
            fig.plot(
                data=np.array([[x, y, math.degrees(math.atan2(v[0], v[1])), math.hypot(v[0], v[1]) * scale]]),
                style=f"v{TOTAL_BAR}+et",
                pen="0.9p,blue3",
            )
        draw_vertical(fig, x, y, u, su, scale, dlon)
        fig.plot(x=[x], y=[y], style="s0.3c" if net else "c0.22c", fill="white", pen=f"1p,{'black' if net else col}")
        side = {
            "SP2T": ("0.3c/0.15c", "LB"),
            "SP4T": ("-0.25c/0.15c", "RB"),
            "SP1T": ("0.3c/-0.2c", "LT"),
            "SP3B": ("-0.25c/-0.1c", "RT"),
            "ST2S": ("0c/-0.35c", "CT"),
            "ST2N": ("0.35c/0.05c", "LM"),
            "ST1N": ("0.3c/-0.15c", "LT"),
        }.get(r["site"], ("0.3c/-0.25c", "LT"))
        fig.text(
            x=x,
            y=y,
            text=f"{r['site']} {math.hypot(n, e):.0f} mm, U{u:+.0f}",
            offset=side[0],
            justify=side[1],
            font="7p,Helvetica-Bold,black",
            fill="white@30",
        )
    # legend: 50 mm T line and a 50 mm up arrow
    lx, ly = region[0] + 0.0012, region[3] - 0.0010
    fig.plot(data=np.array([[lx, ly, 0, 50 * scale]]), style=f"v{TOTAL_BAR}+et", pen=TOTAL_PEN)
    fig.text(x=lx, y=ly, text="50 mm lárétt", offset="0c/0.3c", justify="LB", font="8p,Helvetica-Bold", fill="white@20")
    draw_vertical(fig, lx + 2.6 * dlon, ly - 0.0003, 50.0, 0.0, scale, dlon)
    fig.text(
        x=lx + 2.6 * dlon,
        y=ly,
        text="50 mm upp",
        offset="0.25c/0c",
        justify="LM",
        font="8p,Helvetica-Bold",
        fill="white@20",
    )
    for k, line in enumerate(
        (
            f"Færsla frá {onset:%d.%m.%Y} til {t1:%d.%m.%Y} ({(t1 - onset).total_seconds() / 86400:.0f} d): fjólublátt lárétt (T), "
            "appelsínugult lóðrétt (upp = norður), 1σ sporbaugar/strik",
            "ferningar SVIN/SVIE, sama aðferð; blátt: SVIN/SVIE úr dagslausnum; grátt: 2019 óleyst, engin færsla",
        )
    ):
        fig.text(
            position="BL",
            offset=f"0.2c/{0.2 + 0.4 * (1 - k)}c",
            font="7p,Helvetica,black",
            fill="white@20",
            justify="BL",
            text=line,
        )
    fig.savefig(str(out / "onset_total_map.png"), dpi=200)
    fig.savefig(str(out / "onset_total_map.pdf"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("--onset", default="2026-09-27")
    ap.add_argument("--stations", default="SVIN,SVIE")
    ap.add_argument("--frame", default="itrf14")
    a = ap.parse_args()
    out = Path(a.dir)
    rows = list(csv.DictReader(line for line in open(out / "slip.csv") if not line.startswith("#")))
    onset = dt.datetime.fromisoformat(a.onset) + dt.timedelta(hours=12)
    stas = a.stations.split(",")
    ts_figure(rows, onset, out, stas, a.frame, dt.date(2019, 6, 1), "onset_ts_full")
    ts_figure(rows, onset, out, stas, a.frame, dt.date(2026, 8, 1), "onset_ts_2026")
    map_figure(rows, out, onset, stas)
    total_map(rows, out, onset, stas)
    print(sorted(p.name for p in out.iterdir()))


if __name__ == "__main__":
    main()
