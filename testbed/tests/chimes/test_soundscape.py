"""Soundscapes: the settings file, its checks, and what rules may do to a chime.

Tier: testbed.  Nothing here plays audio or involves a scheduler; a soundscape
is asked directly which sounds a chime would play.
"""
from __future__ import annotations

import logging
import shutil
import textwrap
import time
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from schedule_zero_testbed.chime_plan import bong_count, build_chime_plan
from schedule_zero_testbed.ding_dong import DingDongHandler
from schedule_zero_testbed.players import SilentPlayer
from schedule_zero_testbed.sounds import HOUR_BONG, QUARTER_CHIMES, SOUND_DIR, read_attribution
from schedule_zero_testbed.soundscape import (
    DEFAULT_FILE,
    MAX_RULE_SOUNDS,
    SLOT_NAMES,
    Chime,
    ChimeMoment,
    Soundscape,
    SoundscapeError,
    default_soundscape,
    find_soundscape,
    load_soundscape,
    packaged_soundscapes,
)

EXAMPLE = "example_birds_whales_bells"
HANDBELLS = "example_handbells"
BLACKBIRD = SOUND_DIR / "bird_blackbird.ogg"
WHALE = SOUND_DIR / "whale_song_1.ogg"
CUCKOO = SOUND_DIR / "bird_cuckoo.ogg"

# A Wednesday.
NOON = datetime(2026, 6, 24, 12, 0, tzinfo=UTC)

# Three packaged recordings under short names, for rules to play with.
SOUNDS = """
sounds:
  bird: {file: bird_blackbird.ogg}
  whale: {file: whale_song_1.ogg}
  cuckoo: {file: bird_cuckoo.ogg}
"""


def write(tmp_path: Path, text: str, name: str = "scape.yaml") -> Path:
    path = tmp_path / name
    path.write_text(textwrap.dedent(text), encoding="utf-8")
    return path


def scape_with_rules(tmp_path: Path, *rules: str) -> Soundscape:
    """A soundscape over the default with three extra sounds and the given rule bodies."""
    text = "soundscape: test\n" + SOUNDS + "rules:\n"
    for index, body in enumerate(rules):
        text += f"  - name: rule-{index + 1}\n    lua: |\n      function(t)\n"
        text += textwrap.indent(textwrap.dedent(body).strip(), "        ") + "\n      end\n"
    return load_soundscape(write(tmp_path, text))


def hour(scape: Soundscape, at: datetime = NOON) -> Chime:
    return scape.chime(ChimeMoment.for_hour(at))


def quarter(scape: Soundscape, number: int, at: datetime = NOON) -> Chime:
    return scape.chime(ChimeMoment.for_quarter(at.replace(minute=15 * number), number))


# 1 The default


def test_the_default_soundscape_is_the_clock_as_it_was() -> None:
    scape = default_soundscape()

    assert scape.path == DEFAULT_FILE
    assert scape.rules == ()
    for hour_of_day in range(24):
        chime = scape.chime(ChimeMoment.for_hour(NOON.replace(hour=hour_of_day)))
        assert list(chime.paths) == [HOUR_BONG] * bong_count(hour_of_day)
        assert chime.rule_error is None
    for number in (1, 2, 3):
        assert list(quarter(scape, number).paths) == [QUARTER_CHIMES[number]]


def test_the_default_plays_the_same_on_every_day_of_a_year() -> None:
    scape = default_soundscape()
    played: Counter[Path] = Counter()
    for event in build_chime_plan(datetime(2026, 1, 1, tzinfo=UTC), hours=365 * 24):
        played.update(scape.chime(ChimeMoment.for_event(event)).paths)

    assert played == {HOUR_BONG: 365 * 300, QUARTER_CHIMES[1]: 8760, QUARTER_CHIMES[2]: 8760, QUARTER_CHIMES[3]: 8760}


def test_a_handler_given_no_soundscape_uses_the_default() -> None:
    player = SilentPlayer()
    handler = DingDongHandler(player)

    handler.play_hour_bongs({"hour": 3})
    handler.play_quarter_chime({"quarter": 2})

    assert handler.soundscape.name == "westminster"
    assert player.played == [HOUR_BONG] * 3 + [QUARTER_CHIMES[2]]


def test_the_default_fills_every_slot_and_needs_no_lua() -> None:
    scape = default_soundscape()

    assert set(scape.slots) == set(SLOT_NAMES)
    assert set(scape.sounds) == {"quarter_1", "quarter_2", "quarter_3", "hour_bong"}


# 2 A settings file is laid over the default


def test_a_file_adds_sounds_and_replaces_only_the_slots_it_names(tmp_path: Path) -> None:
    scape = load_soundscape(
        write(
            tmp_path,
            """
            soundscape: over
            description: Birds after the hour.
            sounds:
              bird:
                file: bird_blackbird.ogg
                use: After the hour
            slots:
              after_hour: bird
              before_quarter: [bird, bird]
            """,
        )
    )

    assert (scape.name, scape.description) == ("over", "Birds after the hour.")
    assert set(scape.sounds) == {"quarter_1", "quarter_2", "quarter_3", "hour_bong", "bird"}
    assert scape.sounds["bird"].use == "After the hour"
    assert scape.sounds["bird"].licence == "CC0 1.0"
    assert list(hour(scape, NOON.replace(hour=2)).paths) == [HOUR_BONG, HOUR_BONG, BLACKBIRD]
    assert list(quarter(scape, 1).paths) == [BLACKBIRD, BLACKBIRD, QUARTER_CHIMES[1]]


def test_a_file_can_replace_a_default_sound_and_silence_a_slot(tmp_path: Path) -> None:
    scape = load_soundscape(
        write(
            tmp_path,
            """
            soundscape: whale-clock
            sounds:
              hour_bong: {file: whale_song_1.ogg}
            slots:
              quarter_2: []
            """,
        )
    )

    assert list(hour(scape, NOON.replace(hour=3)).paths) == [WHALE] * 3
    assert quarter(scape, 2).names == ()
    assert list(quarter(scape, 1).paths) == [QUARTER_CHIMES[1]]


def test_an_hour_plays_before_then_the_strike_once_per_strike_then_after(tmp_path: Path) -> None:
    scape = load_soundscape(
        write(
            tmp_path,
            f"""
            soundscape: order
            {textwrap.indent(SOUNDS, "            ").strip()}
            slots:
              before_hour: [bird]
              hour_strike: [hour_bong, cuckoo]
              after_hour: [whale, bird]
            """,
        )
    )

    chime = hour(scape, NOON.replace(hour=2))

    assert chime.names == ("bird", "hour_bong", "cuckoo", "hour_bong", "cuckoo", "whale", "bird")
    assert chime.duration_s == pytest.approx(sum(scape.sounds[name].duration_s for name in chime.names))


def test_a_sound_beside_the_settings_file_needs_its_own_attribution_row(tmp_path: Path) -> None:
    shutil.copy(BLACKBIRD, tmp_path / "mine.ogg")
    path = write(tmp_path, "soundscape: mine\nsounds:\n  mine: {file: mine.ogg}\nslots:\n  after_hour: mine\n")

    with pytest.raises(SoundscapeError, match=r"sounds\.mine\.file: mine\.ogg has no row in .*ATTRIBUTION\.md"):
        load_soundscape(path)

    (tmp_path / "ATTRIBUTION.md").write_text(
        "| File | Used for | Source URL | Author | Licence | Edit | SHA-256 |\n|---|---|---|---|---|---|---|\n"
        "| `mine.ogg` | My bird | https://example.org/mine | Me | CC0 1.0 | None | 00 |\n",
        encoding="utf-8",
    )
    scape = load_soundscape(path)

    assert scape.sounds["mine"].path == (tmp_path / "mine.ogg").resolve()
    assert scape.sounds["mine"].use == "My bird"
    assert list(hour(scape, NOON.replace(hour=1)).paths) == [HOUR_BONG, (tmp_path / "mine.ogg").resolve()]


def test_a_file_beside_the_settings_file_is_found_before_a_packaged_one(tmp_path: Path) -> None:
    shutil.copy(WHALE, tmp_path / "hour_bong.ogg")
    (tmp_path / "ATTRIBUTION.md").write_text(
        "| `hour_bong.ogg` | A whale | https://example.org/w | Me | CC0 1.0 | None | 00 |\n", encoding="utf-8"
    )

    scape = load_soundscape(write(tmp_path, "soundscape: local\nsounds:\n  hour_bong: {file: hour_bong.ogg}\n"))

    assert scape.sounds["hour_bong"].path == (tmp_path / "hour_bong.ogg").resolve()


# 3 Everything checkable is checked at load, and the error names the key

BAD_FILES = {
    "empty file": ("", "top level: must be a mapping, got NoneType"),
    "a list": ("- a\n- b\n", "top level: must be a mapping, got list"),
    "no name": ("sounds: {}\n", "soundscape: missing"),
    "blank name": ("soundscape: ''\n", "soundscape: must be a non-empty string"),
    "unknown top key": ("soundscape: x\ncolour: red\n", "colour: unknown key; allowed: soundscape, description, sounds, slots, rules"),
    "key twice": ("soundscape: x\nslots: {}\nslots: {}\n", "not valid YAML: the key 'slots' appears twice"),
    "bad yaml": ("soundscape: [unclosed\n", "not valid YAML"),
    "python tag": ("soundscape: !!python/object/apply:os.getcwd []\n", "not valid YAML"),
    "sounds a list": ("soundscape: x\nsounds: [a]\n", "sounds: must be a mapping, got list"),
    "sound a string": ("soundscape: x\nsounds:\n  bird: bird.ogg\n", "sounds.bird: must be a mapping, got str"),
    "sound name": ("soundscape: x\nsounds:\n  '1 bird': {file: bird_blackbird.ogg}\n", "sounds.1 bird: a sound name starts with a letter"),
    "sound name not text": ("soundscape: x\nsounds:\n  yes: {file: bird_blackbird.ogg}\n", "sounds: the key True must be a string; quote it"),
    "sound unknown key": ("soundscape: x\nsounds:\n  bird: {file: bird_blackbird.ogg, volume: 3}\n", "sounds.bird.volume: unknown key; allowed: file, use"),
    "sound no file": ("soundscape: x\nsounds:\n  bird: {use: Dawn}\n", "sounds.bird.file: missing"),
    "sound file missing": ("soundscape: x\nsounds:\n  bird: {file: no_such.ogg}\n", "sounds.bird.file: no such sound file 'no_such.ogg'; looked for"),
    "sound no row": ("soundscape: x\nsounds:\n  bird: {file: stray.ogg}\n", "sounds.bird.file: stray.ogg has no row in"),
    "sound not ogg": ("soundscape: x\nsounds:\n  bird: {file: notes.ogg}\n", "sounds.bird.file:"),
    "slots a list": ("soundscape: x\nslots: [a]\n", "slots: must be a mapping, got list"),
    "unknown slot": ("soundscape: x\nslots:\n  on_the_hour: [hour_bong]\n", "slots.on_the_hour: unknown key; allowed: before_quarter, quarter_1"),
    "slot unknown sound": ("soundscape: x\nslots:\n  after_hour: [hour_bong, whale]\n", "slots.after_hour[1]: unknown sound 'whale'; known: quarter_1"),
    "slot a number": ("soundscape: x\nslots:\n  after_hour: 3\n", "slots.after_hour: must be a sound name or a list of sound names, got 3"),
    "slot list of numbers": ("soundscape: x\nslots:\n  after_hour: [1, 2]\n", "slots.after_hour: must be a sound name or a list of sound names"),
    "rules a mapping": ("soundscape: x\nrules: {a: b}\n", "rules: must be a list, got dict"),
    "rule a string": ("soundscape: x\nrules:\n  - function(t) end\n", "rules[0]: must be a mapping, got str"),
    "rule no name": ("soundscape: x\nrules:\n  - lua: function(t) end\n", "rules[0].name: missing"),
    "rule name twice": ("soundscape: x\nrules:\n  - {name: a, lua: function(t) end}\n  - {name: a, lua: function(t) end}\n", "rules[1].name: the rule name 'a' is used twice"),
    "rule no lua": ("soundscape: x\nrules:\n  - name: a\n", "rules[0]: give exactly one of lua"),
    "rule both": ("soundscape: x\nrules:\n  - {name: a, lua: function(t) end, lua_file: a.lua}\n", "rules[0]: give exactly one of lua"),
    "rule unknown key": ("soundscape: x\nrules:\n  - {name: a, lua: function(t) end, when: night}\n", "rules[0].when: unknown key; allowed: name, lua, lua_file"),
    "rule syntax": ("soundscape: x\nrules:\n  - name: a\n    lua: |\n      function(t)\n        return {after = }\n      end\n", "rules[0].lua: Lua syntax error: a:2: unexpected symbol near '}'"),
    "rule not a function": ("soundscape: x\nrules:\n  - {name: a, lua: return 5}\n", "rules[0].lua: the Lua text must evaluate to a function, got int"),
    "rule loops at load": ("soundscape: x\nrules:\n  - {name: a, lua: while true do end}\n", "rules[0].lua: instruction limit"),
    "rule file missing": ("soundscape: x\nrules:\n  - {name: a, lua_file: gone.lua}\n", "rules[0].lua_file:"),
    "second rule syntax": ("soundscape: x\nrules:\n  - {name: a, lua: function(t) end}\n  - {name: b, lua: function(t) end end}\n", "rules[1].lua: Lua syntax error: b:1:"),
}


@pytest.mark.parametrize("case", sorted(BAD_FILES))
def test_a_bad_settings_file_is_refused_at_load_naming_the_key(tmp_path: Path, case: str) -> None:
    text, message = BAD_FILES[case]
    (tmp_path / "notes.ogg").write_text("not audio", encoding="utf-8")
    shutil.copy(BLACKBIRD, tmp_path / "stray.ogg")
    (tmp_path / "ATTRIBUTION.md").write_text(
        "| `notes.ogg` | Notes | https://example.org/n | Me | CC0 1.0 | None | 00 |\n", encoding="utf-8"
    )
    path = write(tmp_path, text)

    with pytest.raises(SoundscapeError) as raised:
        load_soundscape(path)

    assert str(raised.value).startswith(f"{path}: ")
    assert message in str(raised.value)


def test_a_settings_file_that_does_not_exist_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(SoundscapeError, match="cannot be read"):
        load_soundscape(tmp_path / "nowhere.yaml")
    with pytest.raises(SoundscapeError, match="no such settings file, and not one of the packaged soundscapes: default, example"):
        find_soundscape(str(tmp_path / "nowhere.yaml"))


def test_the_yaml_loader_builds_no_python_objects(tmp_path: Path) -> None:
    marker = tmp_path / "ran"
    path = write(tmp_path, f"soundscape: !!python/object/apply:pathlib.Path.touch ['{marker}']\n")

    with pytest.raises(SoundscapeError, match="not valid YAML"):
        load_soundscape(path)

    assert not marker.exists()


def test_a_rule_can_live_in_a_file_beside_the_settings(tmp_path: Path) -> None:
    (tmp_path / "night.lua").write_text(
        "local function night(hour) return hour >= 22 or hour < 4 end\n"
        "return function(t) if night(t.hour) then return {after = 'whale'} end end\n",
        encoding="utf-8",
    )
    scape = load_soundscape(write(tmp_path, "soundscape: beside\n" + SOUNDS + "rules:\n  - {name: night, lua_file: night.lua}\n"))

    assert hour(scape, NOON.replace(hour=23)).names[-1] == "whale"
    assert hour(scape, NOON).names[-1] == "hour_bong"


# 4 What a rule is told


def test_the_fields_of_an_hour_and_of_a_quarter() -> None:
    # 2026-03-01 is a Sunday and the 60th day of the year.
    sunday = datetime(2026, 3, 1, 0, 0, tzinfo=UTC)

    assert ChimeMoment.for_hour(sunday).fields() == {
        "year": 2026, "month": 3, "day": 1, "weekday": 7, "hour": 0, "minute": 0, "yday": 60,
        "event": "hour", "strikes": 24, "slot": "hour_strike",
    }  # fmt: skip
    assert ChimeMoment.for_quarter(sunday.replace(hour=17, minute=45), 3).fields() == {
        "year": 2026, "month": 3, "day": 1, "weekday": 7, "hour": 17, "minute": 45, "yday": 60,
        "event": "quarter", "quarter": 3, "strikes": 0, "slot": "quarter_3",
    }  # fmt: skip
    assert ChimeMoment.for_hour(datetime(2026, 3, 2, 13, 0, tzinfo=UTC)).fields()["weekday"] == 1
    assert ChimeMoment.for_hour(datetime(2024, 12, 31, 13, 0, tzinfo=UTC)).fields()["yday"] == 366


def test_a_rule_sees_every_field(tmp_path: Path) -> None:
    scape = scape_with_rules(
        tmp_path,
        """
        local hour_ok = t.year == 2026 and t.month == 3 and t.day == 1 and t.weekday == 7 and t.yday == 60
          and t.hour == 5 and t.minute == 0 and t.event == "hour" and t.quarter == nil and t.strikes == 5
          and t.slot == "hour_strike"
        local quarter_ok = t.hour == 5 and t.minute == 30 and t.event == "quarter" and t.quarter == 2
          and t.strikes == 0 and t.slot == "quarter_2"
        if hour_ok then return {after = "whale"} end
        if quarter_ok then return {after = "bird"} end
        """,
    )
    at = datetime(2026, 3, 1, 5, 0, tzinfo=UTC)

    assert hour(scape, at).names == ("hour_bong",) * 5 + ("whale",)
    assert quarter(scape, 2, at).names == ("quarter_2", "bird")
    assert quarter(scape, 1, at).names == ("quarter_1",)
    assert hour(scape, at.replace(day=2)).names == ("hour_bong",) * 5


def test_a_rule_sees_the_clock_s_own_time_not_utc(tmp_path: Path) -> None:
    scape = scape_with_rules(tmp_path, 'if t.hour == 6 then return {after = "bird"} end')
    six_in_berlin = datetime.fromisoformat("2026-06-24T06:00:00+02:00")

    assert hour(scape, six_in_berlin).names[-1] == "bird"
    assert hour(scape, six_in_berlin.astimezone(UTC)).names[-1] == "hour_bong"


# 5 What a rule may return


def test_a_rule_adds_before_and_after_and_replaces_a_slot(tmp_path: Path) -> None:
    scape = scape_with_rules(
        tmp_path,
        """
        if t.event == "hour" then
          return {before = "bird", after = {"whale", "bird"}, replace = {hour_strike = "cuckoo"}}
        end
        return {replace = {[t.slot] = {"cuckoo", "bird"}}}
        """,
    )

    assert hour(scape, NOON.replace(hour=2)).names == ("bird", "cuckoo", "cuckoo", "whale", "bird")
    assert quarter(scape, 3).names == ("cuckoo", "bird")
    assert list(quarter(scape, 3).paths) == [CUCKOO, BLACKBIRD]


def test_a_rule_that_returns_nothing_changes_nothing(tmp_path: Path) -> None:
    scape = scape_with_rules(tmp_path, "local unused = t.hour", "return nil", "return {}")

    assert hour(scape, NOON.replace(hour=2)).names == ("hour_bong", "hour_bong")
    assert hour(scape).rule_error is None


def test_a_rule_can_silence_a_slot(tmp_path: Path) -> None:
    scape = scape_with_rules(tmp_path, 'if t.hour >= 23 or t.hour < 6 then return {replace = {[t.slot] = {}}} end')

    assert hour(scape, NOON.replace(hour=0)).names == ()
    assert quarter(scape, 2, NOON.replace(hour=3)).names == ()
    assert hour(scape, NOON.replace(hour=7)).names == ("hour_bong",) * 7


def test_rules_apply_in_order_additions_gather_and_the_last_replacement_wins(tmp_path: Path) -> None:
    scape = load_soundscape(
        write(
            tmp_path,
            "soundscape: order\n"
            + SOUNDS
            + textwrap.dedent(
                """
                slots:
                  before_hour: [quarter_1]
                  after_hour: [quarter_3]
                rules:
                  - {name: one, lua: 'function(t) return {before = "bird", after = "bird", replace = {hour_strike = "whale"}} end'}
                  - {name: two, lua: 'function(t) return {before = "cuckoo", after = "cuckoo", replace = {hour_strike = "cuckoo"}} end'}
                """
            ),
        )
    )

    assert hour(scape, NOON.replace(hour=1)).names == (
        "quarter_1", "bird", "cuckoo", "cuckoo", "quarter_3", "bird", "cuckoo",
    )  # fmt: skip


def test_a_rule_can_replace_the_extras_slots_of_its_chime(tmp_path: Path) -> None:
    scape = load_soundscape(
        write(
            tmp_path,
            "soundscape: extras\n"
            + SOUNDS
            + "slots:\n  before_quarter: [bird]\n  after_quarter: [bird]\n"
            + "rules:\n  - {name: swap, lua: 'function(t) return {replace = {before_quarter = {}, after_quarter = \"whale\"}} end'}\n",
        )
    )

    assert quarter(scape, 1).names == ("quarter_1", "whale")


# 6 A rule that fails costs the clock nothing

FAILING_RULES = {
    "runtime error": ("return t.nothing.here", "attempt to index a nil value"),
    "raises": ('error("no good")', "no good"),
    "escape attempt": ("return {after = io.open('/etc/passwd'):read('a')}", "attempt to index a nil value (global 'io')"),
    "endless loop": ("while true do end", "instruction limit"),
    "memory": ("local s = 'x' while true do s = s .. s end", "not enough memory"),
    "returns a string": ('return "bird"', "must return a table or nothing, got str"),
    "returns a number": ("return 3", "must return a table or nothing, got int"),
    "returns a function": ("return function() end", "must return a table or nothing, got function"),
    "unknown key": ('return {afterwards = "bird"}', "returned the unknown key 'afterwards'; allowed: before, after, replace"),
    "unknown sound": ('return {after = "robin"}', "after names the unknown sound 'robin'"),
    "unknown sound in a list": ('return {before = {"bird", "robin"}}', "before names the unknown sound 'robin'"),
    "a number for a sound": ("return {after = 3}", "after must be a sound name or a list of sound names, got int"),
    "numbers in a list": ("return {after = {1, 2}}", "after holds int where a sound name belongs"),
    "a keyed table for a list": ('return {after = {first = "bird"}}', "after must be a sound name or a list of sound names"),
    "a list with a hole": ('return {after = {[1] = "bird", [3] = "bird"}}', "after must be a sound name or a list of sound names"),
    "too many sounds": (
        "local many = {} for i = 1, 9 do many[i] = 'bird' end return {after = many}",
        f"after lists 9 sounds; the most a rule may list is {MAX_RULE_SOUNDS}",
    ),
    "replace not a table": ('return {replace = "bird"}', "replace must be a table of slot = sounds, got str"),
    "replace unknown slot": ('return {replace = {noon = "bird"}}', "replace names 'noon', which is not a slot of this chime"),
    "replace another chime's slot": (
        'return {replace = {quarter_1 = "bird"}}',
        "replace names 'quarter_1', which is not a slot of this chime; this hour chime plays before_hour, hour_strike, after_hour",
    ),
    "replace with unknown sound": ('return {replace = {hour_strike = "robin"}}', "replace.hour_strike names the unknown sound 'robin'"),
    "bytes that are not text": ('return {after = "\\255\\254"}', "UnicodeDecodeError"),
}


@pytest.mark.parametrize("case", sorted(FAILING_RULES))
def test_a_failing_rule_falls_back_to_the_slots_and_is_logged(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, case: str
) -> None:
    body, message = FAILING_RULES[case]
    scape = scape_with_rules(tmp_path, body)
    started = time.monotonic()

    with caplog.at_level(logging.WARNING, logger="schedule_zero_testbed.soundscape"):
        chime = hour(scape, NOON.replace(hour=3))

    assert time.monotonic() - started < 2
    assert list(chime.paths) == [HOUR_BONG] * 3
    assert chime.rule_error is not None
    assert chime.rule_error.startswith("rule 'rule-1': ")
    assert message in chime.rule_error
    [record] = caplog.records
    assert record.levelno == logging.WARNING
    assert "soundscape test: hour chime at 2026-06-24T03:00:00+00:00 plays its slots with no rule applied" in record.getMessage()
    assert message in record.getMessage()


def test_one_failing_rule_sets_the_whole_chime_back_to_its_slots(tmp_path: Path) -> None:
    scape = scape_with_rules(tmp_path, 'return {after = "bird"}', 'if t.hour == 4 then error("only at four") end')

    assert hour(scape, NOON.replace(hour=3)).names == ("hour_bong",) * 3 + ("bird",)
    assert hour(scape, NOON.replace(hour=4)).names == ("hour_bong",) * 4
    assert hour(scape, NOON.replace(hour=4)).rule_error == "rule 'rule-2': rule-2:2: only at four"
    assert hour(scape, NOON.replace(hour=5)).names == ("hour_bong",) * 5 + ("bird",)


def test_a_failing_rule_falls_back_to_the_file_s_slots_not_the_default_s(tmp_path: Path) -> None:
    scape = load_soundscape(
        write(
            tmp_path,
            "soundscape: whale-clock\n"
            + SOUNDS
            + "slots:\n  hour_strike: whale\n"
            + "rules:\n  - {name: broken, lua: 'function(t) error(\"broken\") end'}\n",
        )
    )

    assert hour(scape, NOON.replace(hour=2)).names == ("whale", "whale")


def test_a_handler_still_chimes_when_a_rule_loops_forever(tmp_path: Path) -> None:
    player = SilentPlayer()
    handler = DingDongHandler(player, soundscape=scape_with_rules(tmp_path, "while true do end"))
    started = time.monotonic()

    result = handler.play_hour_bongs({"hour": 2})
    handler.play_quarter_chime({"quarter": 1})

    assert time.monotonic() - started < 2
    assert result["status"] == "success"
    assert player.played == [HOUR_BONG, HOUR_BONG, QUARTER_CHIMES[1]]


# 7 The handler hands the soundscape the chime's own time


def test_the_handler_passes_the_scheduled_time_to_the_rules(tmp_path: Path) -> None:
    scape = scape_with_rules(tmp_path, 'if t.month == 12 and t.day == 25 then return {before = "bird"} end')
    player = SilentPlayer()
    handler = DingDongHandler(player, soundscape=scape, now=lambda: NOON)

    handler.play_hour_bongs({"hour": 1, "at": "2026-12-25T01:00:00+00:00"})
    handler.play_quarter_chime({"quarter": 1, "at": datetime(2026, 12, 25, 1, 15, tzinfo=UTC)})
    handler.play_hour_bongs({"hour": 1})

    assert player.played == [BLACKBIRD, HOUR_BONG, BLACKBIRD, QUARTER_CHIMES[1], HOUR_BONG]


def test_a_scheduled_time_that_is_not_a_time_is_the_caller_s_error() -> None:
    handler = DingDongHandler(SilentPlayer())

    with pytest.raises(ValueError, match="Invalid isoformat string"):
        handler.play_hour_bongs({"hour": 1, "at": "half past one"})


def test_a_caller_can_ask_for_a_chime_without_the_warning(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    scape = scape_with_rules(tmp_path, 'error("broken")')

    with caplog.at_level(logging.WARNING, logger="schedule_zero_testbed.soundscape"):
        chime = scape.chime(ChimeMoment.for_hour(NOON), log_failure=False)

    assert chime.rule_error == "rule 'rule-1': rule-1:2: broken"
    assert caplog.records == []


def test_without_a_scheduled_time_the_rules_see_now_at_the_hour_or_quarter_asked_for(tmp_path: Path) -> None:
    scape = scape_with_rules(
        tmp_path,
        """
        if t.day == 24 and t.hour == 3 and t.minute == 0 and t.event == "hour" then return {after = "whale"} end
        if t.day == 24 and t.hour == 12 and t.minute == 45 and t.quarter == 3 then return {after = "bird"} end
        """,
    )
    player = SilentPlayer()
    handler = DingDongHandler(player, soundscape=scape, now=lambda: NOON.replace(minute=7, second=31))

    handler.play_hour_bongs({"hour": 3})
    handler.play_quarter_chime({"quarter": 3})

    assert player.played == [HOUR_BONG] * 3 + [WHALE, QUARTER_CHIMES[3], BLACKBIRD]


# 8 The packaged example


@pytest.fixture(scope="module")
def example() -> Soundscape:
    return load_soundscape(find_soundscape(EXAMPLE))


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


def names_at(scape: Soundscape, text: str) -> tuple[str, ...]:
    """The chime at a time written as ``2026-06-21 03:15``, without the hour's strikes."""
    moment_at = at(text)
    if moment_at.minute == 0:
        moment = ChimeMoment.for_hour(moment_at)
    else:
        moment = ChimeMoment.for_quarter(moment_at, moment_at.minute // 15)
    chime = scape.chime(moment)
    assert chime.rule_error is None
    return tuple(name for name in chime.names if name != "hour_bong")


def test_the_packaged_soundscapes_are_the_default_and_two_marked_examples() -> None:
    assert set(packaged_soundscapes()) == {"default", EXAMPLE, HANDBELLS}
    for name in (EXAMPLE, HANDBELLS):
        text = packaged_soundscapes()[name].read_text(encoding="utf-8")
        assert text.startswith("# An EXAMPLE soundscape, not the default.")
        assert load_soundscape(packaged_soundscapes()[name]).description.startswith("Example.")


def test_the_example_uses_every_soundscape_recording_and_each_has_its_row(example: Soundscape) -> None:
    rows = {row.file: row for row in read_attribution()}
    extra = {name: sound for name, sound in example.sounds.items() if name not in default_soundscape().sounds}

    assert {sound.path.name for sound in extra.values()} == {
        "bird_blackbird.ogg", "bird_cuckoo.ogg", "bird_nightingale.ogg", "whale_song_1.ogg", "whale_song_2.ogg",
        "bells_sleigh.ogg", "bell_church.ogg",
    }  # fmt: skip
    for sound in example.sounds.values():
        assert sound.path.parent == SOUND_DIR
        assert sound.licence == rows[sound.path.name].licence


def test_the_example_keeps_the_clock_and_adds_to_it(example: Soundscape) -> None:
    # An ordinary February afternoon: nothing but the clock.
    assert example.chime(ChimeMoment.for_hour(at("2026-02-11 15:00"))).names == ("hour_bong",) * 15
    assert names_at(example, "2026-02-11 15:30") == ("quarter_2",)


def test_birds_sing_around_a_dawn_that_moves_with_the_month(example: Soundscape) -> None:
    # Midsummer: sunrise near 03:54, so from 03:00 to 05:15.
    assert names_at(example, "2026-06-21 02:45") == ("quarter_3",)
    assert names_at(example, "2026-06-21 03:00") == ("blackbird", "whale_1")
    assert names_at(example, "2026-06-21 05:15") == ("quarter_1", "blackbird")
    assert names_at(example, "2026-06-21 05:30") == ("quarter_2",)
    # Midwinter: sunrise near 08:06, so from 07:15 to 09:30.
    assert names_at(example, "2026-12-21 05:15") == ("quarter_1",)
    assert names_at(example, "2026-12-21 07:00") == ()
    assert names_at(example, "2026-12-21 07:15") == ("quarter_1", "blackbird")
    assert names_at(example, "2026-12-21 09:30") == ("quarter_2", "blackbird")
    assert names_at(example, "2026-12-21 09:45") == ("quarter_3",)
    # The equinox: sunrise near 06:00.
    assert names_at(example, "2026-03-21 06:15") == ("quarter_1", "blackbird")


def test_the_cuckoo_calls_the_half_hour_in_spring_daylight(example: Soundscape) -> None:
    assert names_at(example, "2026-05-13 10:30") == ("cuckoo",)
    assert names_at(example, "2026-05-13 10:15") == ("quarter_1",)
    assert names_at(example, "2026-05-13 07:30") == ("quarter_2",)
    assert names_at(example, "2026-05-13 18:30") == ("quarter_2",)
    assert names_at(example, "2026-07-13 10:30") == ("quarter_2",)


def test_the_nightingale_follows_the_last_quarter_on_may_and_june_evenings(example: Soundscape) -> None:
    assert names_at(example, "2026-05-13 20:45") == ("quarter_3", "nightingale")
    assert names_at(example, "2026-06-30 23:45") == ("quarter_3", "nightingale")
    assert names_at(example, "2026-05-13 19:45") == ("quarter_3",)
    assert names_at(example, "2026-05-13 20:30") == ("quarter_2",)
    assert names_at(example, "2026-07-01 20:45") == ("quarter_3",)


def test_whales_sing_after_the_night_hours_and_alternate(example: Soundscape) -> None:
    night = [names_at(example, f"2026-02-{day} {hour_of_day:02d}:00") for day, hour_of_day in
             [(10, 22), (10, 23), (11, 0), (11, 1), (11, 2), (11, 3), (11, 4)]]  # fmt: skip

    assert all(len(names) == 1 and names[0] in {"whale_1", "whale_2"} for names in night)
    assert all(first != second for first, second in zip(night, night[1:], strict=False))
    # The next night starts on the other song.
    assert names_at(example, "2026-02-11 22:00") != night[0]
    assert names_at(example, "2026-02-11 05:00") == ()
    assert names_at(example, "2026-02-10 21:00") == ()
    assert names_at(example, "2026-02-10 22:15") == ("quarter_1",)
    assert example.chime(ChimeMoment.for_hour(at("2026-02-11 00:00"))).names[:24] == ("hour_bong",) * 24


def test_glee_bells_ring_in_december(example: Soundscape) -> None:
    assert names_at(example, "2026-12-10 10:00") == ("sleigh_bells",)
    assert example.chime(ChimeMoment.for_hour(at("2026-12-10 10:00"))).names == ("sleigh_bells",) + ("hour_bong",) * 10
    assert names_at(example, "2026-12-10 10:15") == ("quarter_1",)
    assert names_at(example, "2026-12-10 21:00") == ()
    assert names_at(example, "2026-11-30 10:00") == ()
    # Christmas Eve and Christmas Day: every chime of the day's hours.
    assert names_at(example, "2026-12-24 10:15") == ("sleigh_bells", "quarter_1")
    assert names_at(example, "2026-12-25 20:45") == ("sleigh_bells", "quarter_3")
    assert names_at(example, "2026-12-26 10:15") == ("quarter_1",)


def test_the_church_bell_rings_on_sundays_christmas_day_and_easter_sunday(example: Soundscape) -> None:
    # 2026-06-28 is a Sunday, 2026-06-27 a Saturday.
    assert [names_at(example, f"2026-06-28 {hour_of_day:02d}:00") for hour_of_day in (8, 9, 12, 13)] == [
        (), ("church_bell",), ("church_bell",), (),
    ]  # fmt: skip
    assert names_at(example, "2026-06-27 10:00") == ()
    assert names_at(example, "2026-06-28 10:15") == ("quarter_1",)
    # Christmas Day 2026 is a Friday.
    assert names_at(example, "2026-12-25 15:00") == ("sleigh_bells", "church_bell")
    assert names_at(example, "2026-12-25 19:00") == ("sleigh_bells",)


@pytest.mark.parametrize(
    "easter", ["2024-03-31", "2025-04-20", "2026-04-05", "2027-03-28", "2028-04-16", "2029-04-01", "2030-04-21", "2038-04-25"]
)
def test_the_lua_easter_matches_the_calendar(example: Soundscape, easter: str) -> None:
    """At three in the afternoon the bell rings on Easter Sunday and on no other Sunday near it."""
    year, month, day = (int(part) for part in easter.split("-"))
    easter_day = datetime(year, month, day, 15, 0, tzinfo=UTC)

    assert easter_day.isoweekday() == 7
    assert names_at(example, easter_day.strftime("%Y-%m-%d %H:%M")) == ("church_bell",)
    for weeks in (-3, -2, -1, 1, 2, 3):
        sunday = easter_day + timedelta(weeks=weeks)
        assert names_at(example, sunday.strftime("%Y-%m-%d %H:%M")) == (), sunday


def test_a_whole_year_of_the_example_raises_no_rule_error_and_plays_everything(example: Soundscape) -> None:
    played: Counter[str] = Counter()
    for event in build_chime_plan(datetime(2026, 1, 1, tzinfo=UTC), hours=365 * 24):
        chime = example.chime(ChimeMoment.for_event(event))
        assert chime.rule_error is None, (event.at, chime.rule_error)
        played.update(chime.names)

    assert set(played) == set(example.sounds)
    assert played["hour_bong"] == 365 * 300
    assert played["quarter_1"] == played["quarter_3"] == 8760
    assert played["quarter_2"] + played["cuckoo"] == 8760
    assert played["cuckoo"] == 91 * 10


# 9 The packaged hand bells


@pytest.fixture(scope="module")
def handbells() -> Soundscape:
    return load_soundscape(find_soundscape(HANDBELLS))


def test_the_handbells_name_every_handbell_recording_and_keep_the_clock(handbells: Soundscape) -> None:
    rows = {row.file: row for row in read_attribution()}
    extra = {name: sound for name, sound in handbells.sounds.items() if name not in default_soundscape().sounds}

    assert {sound.path.name for sound in extra.values()} == {row for row in rows if row.startswith("handbell_")}
    assert all(f"{name}.ogg" == sound.path.name for name, sound in extra.items())
    for sound in extra.values():
        assert sound.path.parent == SOUND_DIR
        assert sound.licence == rows[sound.path.name].licence
    assert handbells.slots == default_soundscape().slots
    assert names_at(handbells, "2026-12-02 10:15") == ("quarter_1",)


def test_the_bell_of_the_hour_follows_the_last_strike(handbells: Soundscape) -> None:
    chime = handbells.chime(ChimeMoment.for_hour(at("2026-12-02 03:00")))
    assert chime.names == ("hour_bong",) * 3 + ("handbell_Ds6",)
    assert names_at(handbells, "2026-12-02 13:00") == ("handbell_Cs6",)
    assert names_at(handbells, "2026-12-02 11:00") == ("handbell_B6",)
    assert names_at(handbells, "2026-12-02 12:00") == ("handbell_C7",)
    assert names_at(handbells, "2026-12-02 00:00") == ("handbell_C7",)


def test_a_day_of_the_handbells_raises_no_rule_error(handbells: Soundscape) -> None:
    played: Counter[str] = Counter()
    for event in build_chime_plan(datetime(2026, 12, 2, tzinfo=UTC), hours=24):
        chime = handbells.chime(ChimeMoment.for_event(event))
        assert chime.rule_error is None, (event.at, chime.rule_error)
        played.update(name for name in chime.names if name.startswith("handbell_"))

    assert played["handbell_C7"] == 2
    assert sum(played.values()) == 24
    assert set(played) == {f"handbell_{note}" for note in ("Cs6", "D6", "Ds6", "E6", "F6", "Fs6", "G6", "Gs6", "A6", "As6", "B6", "C7")}
