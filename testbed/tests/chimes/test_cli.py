"""The ``sz-testbed`` commands run end to end, silently.

Tier: testbed.
"""
from __future__ import annotations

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
    assert result.output.count("CC0 1.0") == 4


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
