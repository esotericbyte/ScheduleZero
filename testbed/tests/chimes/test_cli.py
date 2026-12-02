"""The ``sz-testbed`` commands run end to end, silently.

Tier: testbed.
"""
from __future__ import annotations

import textwrap
from pathlib import Path

from typer.testing import CliRunner

from schedule_zero_testbed.cli import app

runner = CliRunner()


def test_plan_prints_the_two_day_plan() -> None:
    result = runner.invoke(app, ["plan", "--start", "2025-10-28T00:00:00"])
    assert result.exit_code == 0, result.output
    assert "bong_20251028_0000" in result.output
    assert "chime_20251029_2345_q3" in result.output
    assert "192 events: 48 hour bongs, 144 quarter chimes" in result.output


def test_sounds_lists_each_file_with_its_licence() -> None:
    result = runner.invoke(app, ["sounds"])
    assert result.exit_code == 0, result.output
    for name in ("hour_bong.ogg", "quarter_1.ogg", "quarter_2.ogg", "quarter_3.ogg"):
        assert name in result.output
    for name in ("bird_blackbird.ogg", "whale_song_1.ogg", "bells_sleigh.ogg", "bell_church.ogg"):
        assert name in result.output
    assert "handbell_Cs6.ogg" in result.output
    assert result.output.count("CC0 1.0") == 9
    assert result.output.count("CC BY 4.0") == 16
    assert result.output.count("CC BY 3.0") == 1
    assert result.output.count("CC BY 2.5") == 2


def test_strike_and_quarter_run_silently() -> None:
    strike = runner.invoke(app, ["strike", "1", "--silent"])
    assert strike.exit_code == 0, strike.output
    assert "'bong_count': 1" in strike.output

    quarter = runner.invoke(app, ["quarter", "2", "--silent"])
    assert quarter.exit_code == 0, quarter.output
    assert "'minute': 30" in quarter.output


def test_strike_takes_a_pause_after_each_sound() -> None:
    strike = runner.invoke(app, ["strike", "2", "--silent", "--pause", "0.01"])
    assert strike.exit_code == 0, strike.output
    assert "'bong_count': 2" in strike.output

    negative = runner.invoke(app, ["strike", "2", "--silent", "--pause", "-1"])
    assert negative.exit_code != 0


def test_chime_runs_a_compressed_plan_and_reports(tmp_path: Path) -> None:
    log = tmp_path / "chime_log.txt"
    result = runner.invoke(
        app, ["chime", "--hours", "2", "--window", "1.5", "--start", "2025-10-28T12:00:00", "--log", str(log)]
    )
    assert result.exit_code == 0, result.output
    assert "planned 8, ran 8, missing 0, failed 0" in result.output
    assert len(log.read_text(encoding="utf-8").splitlines()) == 8


EXAMPLE = "example_birds_whales_bells"


def test_soundscape_plan_is_a_dry_run_of_what_each_chime_would_play() -> None:
    result = runner.invoke(
        app, ["soundscape", "plan", "--soundscape", EXAMPLE, "--date", "2026-06-21", "--hours", "24"]
    )
    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert lines[0].startswith("example-birds-whales-bells: ")
    assert "2026-06-21 Sun 00:00  hour     hour_bong x24, whale_2  (214.5 s)" in lines
    assert "2026-06-21 Sun 03:15  quarter  quarter_1, blackbird  (25.6 s)" in lines
    assert "2026-06-21 Sun 08:30  quarter  cuckoo  (7.1 s)" in lines
    assert "2026-06-21 Sun 09:00  hour     hour_bong x9, church_bell  (88.0 s)" in lines
    assert "2026-06-21 Sun 22:45  quarter  quarter_3, nightingale  (35.3 s)" in lines
    assert "96 chimes, 397 sounds, 66.5 minutes of sound" in lines
    assert "chimes with a rule error: 0" in lines


def test_soundscape_plan_defaults_to_the_default_soundscape() -> None:
    result = runner.invoke(app, ["soundscape", "plan", "--date", "2026-12-25T10:00", "--hours", "2"])
    assert result.exit_code == 0, result.output
    assert result.output.splitlines()[1:9] == [
        "2026-12-25 Fri 10:00  hour     hour_bong x10  (85.0 s)",
        "2026-12-25 Fri 10:15  quarter  quarter_1  (14.0 s)",
        "2026-12-25 Fri 10:30  quarter  quarter_2  (15.0 s)",
        "2026-12-25 Fri 10:45  quarter  quarter_3  (22.0 s)",
        "2026-12-25 Fri 11:00  hour     hour_bong x11  (93.5 s)",
        "2026-12-25 Fri 11:15  quarter  quarter_1  (14.0 s)",
        "2026-12-25 Fri 11:30  quarter  quarter_2  (15.0 s)",
        "2026-12-25 Fri 11:45  quarter  quarter_3  (22.0 s)",
    ]


def test_soundscape_plan_shows_a_failing_rule_and_exits_with_1(tmp_path: Path) -> None:
    settings = tmp_path / "broken.yaml"
    settings.write_text(
        textwrap.dedent(
            """
            soundscape: broken
            rules:
              - name: at-eleven
                lua: |
                  function(t)
                    if t.hour == 11 and t.event == "hour" then return {after = "robin"} end
                  end
            """
        ),
        encoding="utf-8",
    )
    result = runner.invoke(app, ["soundscape", "plan", "--soundscape", str(settings), "--date", "2026-12-25T10:00", "--hours", "2"])
    assert result.exit_code == 1, result.output
    lines = result.output.splitlines()
    index = lines.index("2026-12-25 Fri 11:00  hour     hour_bong x11  (93.5 s)")
    assert lines[index + 1] == (
        "    ! rule 'at-eleven': after names the unknown sound 'robin'; this chime plays its slots with no rule applied"
    )
    assert "chimes with a rule error: 1" in lines


def test_a_bad_soundscape_is_a_usage_error_naming_the_key(tmp_path: Path) -> None:
    settings = tmp_path / "bad.yaml"
    settings.write_text("soundscape: bad\nslots:\n  after_hour: [whale]\n", encoding="utf-8")

    for command in (["soundscape", "plan"], ["strike", "1", "--silent"], ["chime", "--hours", "1", "--window", "1"]):
        result = runner.invoke(app, [*command, "--soundscape", str(settings)])
        assert result.exit_code == 2, result.output
        assert "slots.after_hour[0]" in result.output
        assert "unknown sound 'whale'" in result.output

    missing = runner.invoke(app, ["soundscape", "plan", "--soundscape", "no-such-soundscape"])
    assert missing.exit_code == 2
    assert "no such settings file" in missing.output


def test_soundscape_plan_wants_a_whole_hour() -> None:
    result = runner.invoke(app, ["soundscape", "plan", "--date", "2026-12-25T10:20"])
    assert result.exit_code == 2
    assert "whole hour" in result.output


def test_soundscape_list_and_check() -> None:
    listed = runner.invoke(app, ["soundscape", "list"])
    assert listed.exit_code == 0, listed.output
    assert "default: Westminster quarters and a single repeated gong on the hour." in listed.output
    assert f"{EXAMPLE}: Example." in listed.output
    assert "example_handbells: Example." in listed.output

    checked = runner.invoke(app, ["soundscape", "check", EXAMPLE])
    assert checked.exit_code == 0, checked.output
    assert "    whale_1: whale_song_1.ogg, 12.5 s, CC BY 2.5; Night hours" in checked.output
    assert "    hour_strike: hour_bong" in checked.output
    assert "rules: dawn-chorus, spring-cuckoo, nightingale, whales-at-night, december-glee-bells, church-bell" in checked.output


def test_soundscape_check_prints_the_error_and_exits_with_1(tmp_path: Path) -> None:
    settings = tmp_path / "bad.yaml"
    settings.write_text("soundscape: bad\nvolume: 11\n", encoding="utf-8")

    result = runner.invoke(app, ["soundscape", "check", str(settings)])

    assert result.exit_code == 1
    assert f"{settings}: volume: unknown key" in result.output


def test_strike_quarter_and_chime_take_a_soundscape(tmp_path: Path) -> None:
    strike = runner.invoke(app, ["strike", "23", "--silent", "--soundscape", EXAMPLE])
    assert strike.exit_code == 0, strike.output
    assert "'bong_count': 23" in strike.output

    quarter = runner.invoke(app, ["quarter", "2", "--silent", "--soundscape", EXAMPLE])
    assert quarter.exit_code == 0, quarter.output

    log = tmp_path / "chime_log.txt"
    chime = runner.invoke(
        app,
        ["chime", "--hours", "2", "--window", "1.5", "--start", "2026-06-21T03:00:00", "--soundscape", EXAMPLE, "--log", str(log)],
    )
    assert chime.exit_code == 0, chime.output
    assert "planned 8, ran 8, missing 0, failed 0" in chime.output
    assert len(log.read_text(encoding="utf-8").splitlines()) == 8
