"""track settings per reference from survey.yaml (track_options)."""

from __future__ import annotations

from typing import Any

from gps_campaign.track import track_options


def survey(options: dict[str, Any]) -> dict[str, Any]:
    return {"track": {"options": options}}


def test_mode_by_distance() -> None:
    assert track_options(survey({}), "SVIE", 150)[0] == "short"
    assert track_options(survey({}), "FAGC", 17000)[0] == "long"


def test_default_then_reference_lines_in_order() -> None:
    s = survey({"default": ["bf_set 5 20"], "SVIN": ["amb_cycle 20 8"], "SVIE": ["other"]})
    assert track_options(s, "SVIN", 800) == ("short", ["bf_set 5 20", "amb_cycle 20 8"])


def test_mode_line_overrides_and_is_not_passed_on() -> None:
    s = survey({"FAGC": ["mode short", "bf_set 5 20"]})
    assert track_options(s, "FAGC", 17000) == ("short", ["bf_set 5 20"])


def test_atm_stats_block_keeps_its_closing_blank_line() -> None:
    # a multi-line block must end with '' or track swallows the next commands
    block = ["bf_set 5 20", "atm_stats", "  REF 0 0 0", "  ROVER 0 0 0", ""]
    mode, extra = track_options(survey({"FAGC": block}), "FAGC", 17000)
    assert extra == block
    assert extra[-1] == ""


def test_named_option_sets() -> None:
    from gps_campaign.track import option_sets

    s = survey({"default": ["d"], "SVIN": {"tuned": ["bf_set 5 20", "amb_cycle 20 8"], "plain": []}, "SVIE": ["x"]})
    assert option_sets(s, "SVIN") == ["tuned", "plain"]  # the first is the primary
    assert option_sets(s, "SVIE") == [""]
    assert option_sets(s, "FAGC") == [""]
    assert track_options(s, "SVIN", 800, "tuned") == ("short", ["d", "bf_set 5 20", "amb_cycle 20 8"])
    assert track_options(s, "SVIN", 800, "plain") == ("short", ["d"])


def test_unknown_option_set_is_an_error() -> None:
    import pytest

    s = survey({"SVIN": {"tuned": []}, "SVIE": ["x"]})
    with pytest.raises(KeyError, match="no set 'plain'"):
        track_options(s, "SVIN", 800, "plain")
    with pytest.raises(KeyError, match="one list"):
        track_options(s, "SVIE", 800, "plain")
