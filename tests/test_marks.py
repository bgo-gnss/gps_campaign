"""The marks rule (BGÓ 2026-12-02): a run counts with >= min_fixed of its
ambiguities fixed; the mark is the mean of the largest pairwise-agreeing group
(30 mm H / 60 mm U); quality agree / outlier / single / disagree / unfixed."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

import pytest

from gps_campaign.marks import agreeing, marks
from gps_campaign.util import neu_diff

START = "2026-11-12T10:27:45"


def run(at: Any, ref: str, n: float, e: float, u: float, fixed: int, biases: int = 16) -> dict[str, Any]:
    p = at(n, e, u)
    return {"site": "SP2T", "start": START, "ref": ref, "role": "ref", "fixed": fixed, "biases": biases, **p}


def survey(tmp_path: Path, **track: Any) -> dict[str, Any]:
    (tmp_path / "results").mkdir(parents=True)
    return {"dir": tmp_path, "track": {"min_fixed": 0.9, "agree_mm": {"h": 30, "u": 60}, **track}}


def result(s: dict[str, Any]) -> dict[str, str]:
    (row,) = csv.DictReader(open(s["dir"] / "results" / "marks.csv"))
    return row


def test_agreeing_picks_the_largest_group(at: Any) -> None:
    a, b = run(at, "SVIN", 0, 0, 0, 16), run(at, "SVIE", 0.002, 0.001, 0.003, 16)
    c = run(at, "FAGC", 0.15, 0, 0, 16)  # 15 cm off (2019 ST10)
    assert {r["ref"] for r in agreeing([a, b, c], 0.03, 0.06)} == {"SVIN", "SVIE"}


def test_agreeing_respects_both_tolerances(at: Any) -> None:
    a = run(at, "SVIN", 0, 0, 0, 16)
    assert len(agreeing([a, run(at, "SVIE", 0.029, 0, 0, 16)], 0.03, 0.06)) == 2
    assert agreeing([a, run(at, "SVIE", 0.031, 0, 0, 16)], 0.03, 0.06) == []
    assert agreeing([a, run(at, "SVIE", 0, 0, 0.07, 16)], 0.03, 0.06) == []


def test_agree_is_the_mean(tmp_path: Path, at: Any) -> None:
    s = survey(tmp_path)
    marks(s, [run(at, "SVIN", 0.002, 0, 0.004, 16), run(at, "SVIE", -0.002, 0, -0.004, 15)], {})
    r = result(s)
    assert (r["quality"], r["used"]) == ("agree", "SVIN+SVIE")
    n, e, u = neu_diff({k: float(r[k]) for k in ("x", "y", "z", "lat", "lon")}, at(0, 0, 0))
    assert max(abs(n), abs(e), abs(u)) < 1e-4
    assert float(r["maxdev_n_mm"]) == pytest.approx(2.0, abs=0.05)
    assert float(r["maxdev_u_mm"]) == pytest.approx(4.0, abs=0.05)


def test_fixed_but_wrong_is_an_outlier(tmp_path: Path, at: Any) -> None:
    s = survey(tmp_path)
    runs = [run(at, "SVIN", 0, 0, 0, 16), run(at, "SVIE", 0.001, 0, 0, 16), run(at, "FAGC", 0.15, 0, 0, 26, 27)]
    marks(s, runs, {})
    r = result(s)
    assert (r["quality"], r["used"]) == ("outlier", "SVIN+SVIE")
    assert r["FAGC"].startswith("26/27 ")


def test_below_min_fixed_does_not_count(tmp_path: Path, at: Any) -> None:
    s = survey(tmp_path)
    marks(s, [run(at, "SVIN", 0.08, 0, 0, 3, 13), run(at, "SVIE", 0, 0, 0, 12, 12)], {})  # SP1T 2026
    r = result(s)
    assert (r["quality"], r["used"]) == ("single", "SVIE")
    assert r["maxdev_n_mm"] == "nan"


def test_min_fixed_from_the_survey(tmp_path: Path, at: Any) -> None:
    s = survey(tmp_path, min_fixed=0.2)
    marks(s, [run(at, "SVIN", 0.001, 0, 0, 3, 13), run(at, "SVIE", 0, 0, 0, 12, 12)], {})
    assert result(s)["quality"] == "agree"


def test_disagree_gives_the_best_fixed(tmp_path: Path, at: Any) -> None:
    s = survey(tmp_path)
    marks(s, [run(at, "SVIN", 0.1, 0, 0, 15, 16), run(at, "SVIE", 0, 0, 0, 16, 16)], {})
    r = result(s)
    assert (r["quality"], r["used"]) == ("disagree", "SVIE")


def test_unfixed_gives_the_best_run(tmp_path: Path, at: Any) -> None:
    s = survey(tmp_path)
    marks(s, [run(at, "SVIN", 0, 0, 0, 2, 16), run(at, "FAGC", 0.2, 0, 0, 5, 16)], {})
    r = result(s)
    assert (r["quality"], r["used"]) == ("unfixed", "FAGC")


def test_check_runs_are_reported_not_used(tmp_path: Path, at: Any) -> None:
    s = survey(tmp_path)
    chk = {**run(at, "KVSK", 0.01, 0, 0, 16), "role": "check"}
    marks(s, [run(at, "SVIN", 0, 0, 0, 16), run(at, "SVIE", 0, 0, 0, 16), chk], {})
    r = result(s)
    assert r["used"] == "SVIN+SVIE"
    assert r["KVSK_minus_mean_mm"].startswith("10.0/")


SETS = {"options": {"SVIN": {"tuned": ["bf_set 5 20"], "plain": []}}}


def setrun(at: Any, ref: str, opts: str, n: float, fixed: int, biases: int = 16) -> dict[str, Any]:
    return {**run(at, ref, n, 0, 0, fixed, biases), "opts": opts}


def test_two_sets_of_one_station_are_one_confirmation(tmp_path: Path, at: Any) -> None:
    s = survey(tmp_path, **SETS)
    marks(s, [setrun(at, "SVIN", "tuned", 0, 16), setrun(at, "SVIN", "plain", 0.001, 16)], {})
    r = result(s)
    assert (r["quality"], r["used"]) == ("single", "SVIN:tuned")  # the primary set
    assert set(r) >= {"SVIN:tuned", "SVIN:plain"}


def test_a_fallback_set_resolves_what_the_primary_cannot(tmp_path: Path, at: Any) -> None:
    # SP1T 2026: SVIN tuned 3/13 (and 8 cm off), SVIN plain 54/58 agrees with SVIE
    s = survey(tmp_path, **SETS)
    runs = [setrun(at, "SVIN", "tuned", 0.08, 3, 13), setrun(at, "SVIN", "plain", 0.006, 54, 58),
            {**run(at, "SVIE", 0, 0, 0, 12, 12), "opts": ""}]  # fmt: skip
    marks(s, runs, {})
    r = result(s)
    assert (r["quality"], r["used"]) == ("agree", "SVIN:plain+SVIE")


def test_primary_set_wins_a_tie(tmp_path: Path, at: Any) -> None:
    s = survey(tmp_path, **SETS)
    runs = [setrun(at, "SVIN", "tuned", 0.002, 15), setrun(at, "SVIN", "plain", -0.002, 16),
            {**run(at, "SVIE", 0, 0, 0, 16), "opts": ""}]  # fmt: skip
    marks(s, runs, {})
    r = result(s)
    assert (r["quality"], r["used"]) == ("agree", "SVIN:tuned+SVIE")  # plain fixes more, tuned is primary


def network(at: Any, n: float, e: float, sn: float = 0.034, se: float = 0.014) -> dict[str, Any]:
    """A coords.csv row (GLOBK) n/e metres from the base point, sigma in m."""
    return {**{k: str(v) for k, v in at(n, e, 0).items()}, "sn": str(sn), "se": str(se), "su": "0.1"}


def test_checked_tier_rescues_a_near_fixed_run_the_network_confirms(tmp_path: Path, at: Any) -> None:
    # ST1N 2019: FAGC 15/19 fixed (79 %), the short refs fixed less and sit 84 cm east
    s = survey(tmp_path)
    runs = [run(at, "SVIN", 0, 0.84, 0, 4, 8), run(at, "SVIE", 0, 0.84, 0, 3, 8), run(at, "FAGC", 0, 0, 0, 15, 19)]
    marks(s, runs, {"SP2T": network(at, 0.054, -0.003)})
    r = result(s)
    assert (r["quality"], r["used"]) == ("checked", "FAGC")
    assert "within 2 sigma" in r["network_check"]


def test_checked_needs_the_network_to_agree(tmp_path: Path, at: Any) -> None:
    s = survey(tmp_path)
    marks(s, [run(at, "FAGC", 0, 0, 0, 15, 19)], {"SP2T": network(at, 0.1, 0)})  # 3 sigma N
    assert result(s)["quality"] == "unfixed"


def test_checked_needs_enough_fixed_and_a_tight_network(tmp_path: Path, at: Any) -> None:
    s = survey(tmp_path)
    marks(s, [run(at, "FAGC", 0, 0, 0, 7, 10)], {"SP2T": network(at, 0, 0)})  # 70 % < 75 %
    assert result(s)["quality"] == "unfixed"
    s = survey(tmp_path / "b")
    marks(s, [run(at, "FAGC", 0, 0, 0, 8, 10)], {"SP2T": network(at, 0, 0, 0.101, 0.118)})  # ST2N's sigma
    assert result(s)["quality"] == "unfixed"


def test_checked_tier_can_be_turned_off(tmp_path: Path, at: Any) -> None:
    s = survey(tmp_path, checked=False)
    marks(s, [run(at, "FAGC", 0, 0, 0, 15, 19)], {"SP2T": network(at, 0.01, 0)})
    assert result(s)["quality"] == "unfixed"
