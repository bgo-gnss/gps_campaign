"""Slip since an onset (Hooper et al. 2011 method): a synthetic mark that
follows the background until the onset and then slides at a known rate must
give that slip and rate back."""

from __future__ import annotations

import datetime as dt
import math
from typing import Any

import numpy as np
import pytest

from gps_campaign.slip import fyear, slip_row

ONSET = dt.datetime(2026, 9, 27, 12)
T0 = dt.datetime(2019, 8, 8, 11, 0)
T1 = dt.datetime(2026, 11, 12, 11, 0)
V = np.array([16.0, 9.0, 4.0])  # background mm/yr N/E/U
SLIP = np.array([40.0, -15.0, -10.0])  # mm since the onset
ZERO = np.zeros(3)


def curve(dv: np.ndarray = ZERO) -> Any:
    return lambda t: (V + dv) * (t - 2019.0) + 3.0 * np.sin(2 * np.pi * t)  # line + annual


def survey_pair(at: Any, fo: np.ndarray = ZERO) -> tuple[dict[str, Any], dict[str, Any]]:
    c = curve()
    bg = c(fyear(T1)) - c(fyear(T0)) + fo
    d = (bg + SLIP) / 1000
    return at(0, 0, 0), at(*d)


def test_known_slip_and_rate_come_back(at: Any) -> None:
    p0, p1 = survey_pair(at)
    r = slip_row("SP6B", p0, p1, "agree", "agree", T0, T1, [curve()], np.zeros(3), ONSET, np.array([5, 5, 10.0]))
    for k, v in zip("neu", SLIP, strict=True):
        assert r[f"slip_{k}_mm"] == pytest.approx(v, abs=0.15)
    days = (T1 - ONSET).total_seconds() / 86400
    assert r["rate_n_mm_d"] == pytest.approx(SLIP[0] / days, abs=0.005)
    assert r["slip_h_mm"] == pytest.approx(math.hypot(SLIP[0], SLIP[1]), abs=0.2)
    assert r["az_deg"] == round(math.degrees(math.atan2(SLIP[1], SLIP[0])) % 360)
    assert r["usable"] is True


def test_frame_offset_is_removed(at: Any) -> None:
    fo = np.array([0.0, 1.5, -13.5])
    p0, p1 = survey_pair(at, fo)
    r = slip_row("SP6B", p0, p1, "agree", "agree", T0, T1, [curve()], fo, ONSET, np.array([5, 5, 10.0]))
    assert r["slip_u_mm"] == pytest.approx(SLIP[2], abs=0.15)


def test_mean_of_curves_and_their_spread_in_sigma(at: Any) -> None:
    dv = np.array([1.0, 0, 0])
    p0, p1 = survey_pair(at)  # truth = the mean of the two curves below
    curves = [curve(dv), curve(-dv)]
    r = slip_row("SP6B", p0, p1, "agree", "agree", T0, T1, curves, np.zeros(3), ONSET, np.array([5, 5, 10.0]))
    assert r["slip_n_mm"] == pytest.approx(SLIP[0], abs=0.15)
    # two surveys of 5 mm + the curves' spread over 7.26 yr (± 1 mm/yr -> std/sqrt(2) = 7.26 mm)
    years = fyear(T1) - fyear(T0)
    assert r["sig_n_mm"] == pytest.approx(math.sqrt(2 * 25 + years**2), abs=0.1)
    assert r["sig_e_mm"] == pytest.approx(math.sqrt(50), abs=0.1)


def test_unfixed_survey_is_not_usable(at: Any) -> None:
    p0, p1 = survey_pair(at)
    r = slip_row("SP5B", p0, p1, "unfixed", "agree", T0, T1, [curve()], np.zeros(3), ONSET, np.array([5, 5, 10.0]))
    assert r["usable"] is False


def test_checked_is_horizontal_only_with_its_own_sigma(at: Any) -> None:
    p0, p1 = survey_pair(at)
    r = slip_row(
        "ST1N", p0, p1, "checked", "agree", T0, T1, [curve()], np.zeros(3), ONSET, np.array([5, 5, 10.0]), 10.0
    )
    assert r["usable"] is True and r["usable_up"] is False
    assert r["sig_n_mm"] == pytest.approx(math.sqrt(10**2 + 5**2), abs=0.1)
    assert r["sig_u_mm"] == pytest.approx(math.sqrt(2 * 10**2), abs=0.1)


def test_up_untrusted_mark_is_horizontal_only(at: Any) -> None:
    p0, p1 = survey_pair(at)
    r = slip_row(
        "ST2S", p0, p1, "single", "single", T0, T1, [curve()], np.zeros(3), ONSET, np.array([5, 5, 10.0]), 10.0, True
    )
    assert r["usable"] is True and r["usable_up"] is False
    assert r["sig_n_mm"] == pytest.approx(
        math.sqrt(50), abs=0.1
    )  # its own (fixed) horizontal sigma, not the checked one
