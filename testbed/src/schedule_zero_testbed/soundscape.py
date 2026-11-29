"""Soundscapes: which sounds the clock plays, read from a YAML settings file.

A settings file names sounds, fills the clock's slots with them and may add
rules.  It is laid over the packaged default, ``soundscapes/default.yaml``: a
sound or slot it names replaces the default's, anything it leaves out stays.
The default has no rules and gives the Westminster quarters and one gong per
strike, so a clock with no settings file plays what it always played.

The slots are the eight places a chime takes its sounds from::

    quarter chime N:  before_quarter, quarter_N, after_quarter
    hour chime:       before_hour, hour_strike once per strike, after_hour

A rule is a Lua function (see ``lua_rules`` for how it is confined).  It is
given a table describing the chime and returns nothing, or a table saying what
to add before or after the chime and which of the chime's slots to replace::

    function(t)
      if t.event == "hour" and (t.hour >= 22 or t.hour < 4) then
        return {after = "whale"}
      end
    end

Everything that can be checked is checked when the file is loaded: its keys,
the sound files, their rows in the ATTRIBUTION file beside them, the sounds the
slots name and the syntax of every rule.  What a rule does at a given moment
can only be known then, so a rule that fails or returns something unusable is
logged and that chime plays its slots with no rule applied.
"""
from __future__ import annotations

import logging
import re
import struct
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, NoReturn

import yaml

from .chime_plan import ChimeEvent, ChimeKind, bong_count
from .lua_rules import LuaFunction, LuaRuleError, LuaSandbox, lua_kind
from .sounds import SOUND_DIR, AttributionRow, ogg_info, read_attribution

log = logging.getLogger(__name__)

SOUNDSCAPE_DIR = Path(__file__).with_name("soundscapes")
DEFAULT_FILE = SOUNDSCAPE_DIR / "default.yaml"
ATTRIBUTION_NAME = "ATTRIBUTION.md"

HOUR = "hour"
QUARTER = "quarter"
QUARTER_SLOTS = {1: "quarter_1", 2: "quarter_2", 3: "quarter_3"}
HOUR_SLOTS = ("before_hour", "hour_strike", "after_hour")
SLOT_NAMES = ("before_quarter", *QUARTER_SLOTS.values(), "after_quarter", *HOUR_SLOTS)

# The most sounds one rule may put in one list.  A rule is trusted with which
# sounds play, not with how long a chime goes on.
MAX_RULE_SOUNDS = 8

_TOP_KEYS = ("soundscape", "description", "sounds", "slots", "rules")
_SOUND_KEYS = ("file", "use")
_RULE_KEYS = ("name", "lua", "lua_file")
_RESULT_KEYS = ("before", "after", "replace")
_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]*\Z")


class SoundscapeError(ValueError):
    """A settings file cannot be used; the message names the file and the key."""


@dataclass(frozen=True)
class Sound:
    """One named sound: an Ogg Vorbis file with a row in its ATTRIBUTION file."""

    name: str
    path: Path
    use: str
    licence: str
    duration_s: float


@dataclass(frozen=True)
class Rule:
    name: str
    function: LuaFunction


@dataclass(frozen=True)
class ChimeMoment:
    """The chime a soundscape is asked about: when it is due and what it is."""

    at: datetime
    event: str
    quarter: int | None = None
    strikes: int = 0

    @classmethod
    def for_hour(cls, at: datetime, strikes: int | None = None) -> ChimeMoment:
        return cls(at=at, event=HOUR, strikes=bong_count(at.hour) if strikes is None else strikes)

    @classmethod
    def for_quarter(cls, at: datetime, quarter: int) -> ChimeMoment:
        if quarter not in QUARTER_SLOTS:
            raise ValueError(f"quarter must be 1, 2 or 3, got {quarter}")
        return cls(at=at, event=QUARTER, quarter=quarter)

    @classmethod
    def for_event(cls, event: ChimeEvent) -> ChimeMoment:
        """The moment of one planned event, taken from its scheduled time."""
        if event.kind is ChimeKind.HOUR_BONG:
            return cls.for_hour(event.at, bong_count(event.params["hour"]))
        return cls.for_quarter(event.at, event.params["quarter"])

    @property
    def slots(self) -> tuple[str, str, str]:
        """The slots this chime plays: before, the chime itself, after."""
        if self.event == HOUR:
            return HOUR_SLOTS
        return ("before_quarter", QUARTER_SLOTS[self.quarter or 1], "after_quarter")

    def fields(self) -> dict[str, int | str]:
        """What a rule is told, as plain numbers and strings.

        ``weekday`` is 1 for Monday to 7 for Sunday and ``yday`` is the day of
        the year from 1.  ``quarter`` is present only for a quarter chime.
        """
        fields: dict[str, int | str] = {
            "year": self.at.year,
            "month": self.at.month,
            "day": self.at.day,
            "weekday": self.at.isoweekday(),
            "hour": self.at.hour,
            "minute": self.at.minute,
            "yday": self.at.timetuple().tm_yday,
            "event": self.event,
            "strikes": self.strikes,
            "slot": self.slots[1],
        }
        if self.quarter is not None:
            fields["quarter"] = self.quarter
        return fields


@dataclass(frozen=True)
class Chime:
    """What one chime plays, in order."""

    moment: ChimeMoment
    names: tuple[str, ...]
    paths: tuple[Path, ...]
    duration_s: float
    rule_error: str | None = None


class _RuleFailure(Exception):
    """A rule's return value cannot be used."""


class Soundscape:
    """A loaded settings file: sounds, slots and compiled rules."""

    def __init__(
        self,
        *,
        name: str,
        description: str,
        path: Path,
        sounds: Mapping[str, Sound],
        slots: Mapping[str, tuple[str, ...]],
        rules: Sequence[Rule] = (),
    ) -> None:
        self.name = name
        self.description = description
        self.path = path
        self.sounds = dict(sounds)
        self.slots = dict(slots)
        self.rules = tuple(rules)

    def chime(self, moment: ChimeMoment, *, log_failure: bool = True) -> Chime:
        """The sounds for one chime.  Never raises on account of a rule.

        A rule failure is logged as a warning and carried in the result's
        ``rule_error``; a caller that reports it itself passes
        ``log_failure=False``.
        """
        try:
            return self._assemble(moment, *self._apply_rules(moment))
        except Exception as error:  # a rule must never cost the clock a chime
            if log_failure:
                log.warning(
                    "soundscape %s: %s chime at %s plays its slots with no rule applied: %s",
                    self.name, moment.event, moment.at.isoformat(), error,
                )
            return self._assemble(moment, (), (), {}, rule_error=str(error))

    def _apply_rules(
        self, moment: ChimeMoment
    ) -> tuple[tuple[str, ...], tuple[str, ...], dict[str, tuple[str, ...]]]:
        before: tuple[str, ...] = ()
        after: tuple[str, ...] = ()
        replaced: dict[str, tuple[str, ...]] = {}
        fields = moment.fields()
        for rule in self.rules:
            try:
                result = rule.function(fields)
                if result is None:
                    continue
                if lua_kind(result) != "table":
                    raise _RuleFailure(f"must return a table or nothing, got {lua_kind(result)}")
                for key, value in result.items():
                    if key == "before":
                        before += self._names(value, "before")
                    elif key == "after":
                        after += self._names(value, "after")
                    elif key == "replace":
                        replaced.update(self._replacements(value, moment))
                    else:
                        raise _RuleFailure(f"returned the unknown key {key!r}; allowed: {', '.join(_RESULT_KEYS)}")
            except (LuaRuleError, _RuleFailure) as error:
                raise _RuleFailure(f"rule {rule.name!r}: {error}") from error
            except Exception as error:
                raise _RuleFailure(f"rule {rule.name!r}: {type(error).__name__}: {error}") from error
        return before, after, replaced

    def _names(self, value: Any, what: str) -> tuple[str, ...]:
        """A rule's sound list: one name, or a Lua sequence of names."""
        if isinstance(value, str):
            names: list[Any] = [value]
        elif lua_kind(value) == "table":
            entries = dict(value.items())
            if set(entries) != set(range(1, len(entries) + 1)):
                raise _RuleFailure(f"{what} must be a sound name or a list of sound names")
            names = [entries[index] for index in range(1, len(entries) + 1)]
        else:
            raise _RuleFailure(f"{what} must be a sound name or a list of sound names, got {lua_kind(value)}")
        if len(names) > MAX_RULE_SOUNDS:
            raise _RuleFailure(f"{what} lists {len(names)} sounds; the most a rule may list is {MAX_RULE_SOUNDS}")
        for name in names:
            if not isinstance(name, str):
                raise _RuleFailure(f"{what} holds {lua_kind(name)} where a sound name belongs")
            if name not in self.sounds:
                raise _RuleFailure(f"{what} names the unknown sound {name!r}")
        return tuple(names)

    def _replacements(self, value: Any, moment: ChimeMoment) -> dict[str, tuple[str, ...]]:
        if lua_kind(value) != "table":
            raise _RuleFailure(f"replace must be a table of slot = sounds, got {lua_kind(value)}")
        replaced: dict[str, tuple[str, ...]] = {}
        for slot, names in value.items():
            if slot not in moment.slots:
                raise _RuleFailure(
                    f"replace names {slot!r}, which is not a slot of this chime; "
                    f"this {moment.event} chime plays {', '.join(moment.slots)}"
                )
            replaced[slot] = self._names(names, f"replace.{slot}")
        return replaced

    def _assemble(
        self,
        moment: ChimeMoment,
        before: tuple[str, ...],
        after: tuple[str, ...],
        replaced: Mapping[str, tuple[str, ...]],
        rule_error: str | None = None,
    ) -> Chime:
        before_slot, main_slot, after_slot = (replaced.get(slot, self.slots[slot]) for slot in moment.slots)
        repeat = moment.strikes if moment.event == HOUR else 1
        names = (*before_slot, *before, *main_slot * repeat, *after_slot, *after)
        return Chime(
            moment=moment,
            names=names,
            paths=tuple(self.sounds[name].path for name in names),
            duration_s=sum(self.sounds[name].duration_s for name in names),
            rule_error=rule_error,
        )


def packaged_soundscapes() -> dict[str, Path]:
    """The settings files shipped with the test bed, by name."""
    return {path.stem: path for path in sorted(SOUNDSCAPE_DIR.glob("*.yaml"))}


def find_soundscape(reference: str) -> Path:
    """A settings file from a path, or from the name of a packaged one."""
    path = Path(reference).expanduser()
    if path.is_file():
        return path
    packaged = packaged_soundscapes()
    if reference in packaged:
        return packaged[reference]
    raise SoundscapeError(
        f"{reference}: no such settings file, and not one of the packaged soundscapes: {', '.join(packaged)}"
    )


def default_soundscape() -> Soundscape:
    return load_soundscape(DEFAULT_FILE)


def load_soundscape(path: Path) -> Soundscape:
    """Load a settings file over the packaged default and check all of it.

    Raises ``SoundscapeError`` naming the file and the offending key.
    """
    path = Path(path)
    default = _read(DEFAULT_FILE)
    if path.resolve() == DEFAULT_FILE.resolve():
        own, sounds, slots, slot_owner = default, default.sounds, default.slots, dict.fromkeys(default.slots, default)
    else:
        own = _read(path)
        sounds = {**default.sounds, **own.sounds}
        slots = {**default.slots, **own.slots}
        slot_owner = {**dict.fromkeys(default.slots, default), **dict.fromkeys(own.slots, own)}

    for slot in SLOT_NAMES:
        if slot not in slots:
            _fail(default.path, f"slots.{slot}", "the default soundscape must fill every slot")
        for index, name in enumerate(slots[slot]):
            if name not in sounds:
                _fail(slot_owner[slot].path, f"slots.{slot}[{index}]", f"unknown sound {name!r}; known: {', '.join(sounds)}")

    rules: list[Rule] = []
    if own.rules:
        sandbox = LuaSandbox()
        for key, name, source in own.rules:
            try:
                rules.append(Rule(name=name, function=sandbox.function(source, name)))
            except LuaRuleError as error:
                _fail(own.path, key, str(error))
    return Soundscape(
        name=own.name, description=own.description, path=own.path, sounds=sounds, slots=slots, rules=rules
    )


@dataclass(frozen=True)
class _Settings:
    """One settings file, read and checked on its own."""

    path: Path
    name: str
    description: str
    sounds: dict[str, Sound]
    slots: dict[str, tuple[str, ...]]
    rules: list[tuple[str, str, str]]  # (key in the file, rule name, Lua text)


class _UniqueKeyLoader(yaml.SafeLoader):
    """PyYAML's safe loader, refusing a mapping that repeats a key."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
        seen: set[Any] = set()
        for key_node, _value_node in node.value:
            if isinstance(key_node, yaml.ScalarNode):
                key = self.construct_object(key_node)
                if key in seen:
                    raise yaml.constructor.ConstructorError(None, None, f"the key {key!r} appears twice", key_node.start_mark)
                seen.add(key)
        return super().construct_mapping(node, deep)


def _fail(path: Path, key: str, message: str) -> NoReturn:
    raise SoundscapeError(f"{path}: {key}: {message}")


def _mapping(path: Path, key: str, value: Any, allowed: Sequence[str] | None = None) -> dict[str, Any]:
    if not isinstance(value, dict):
        _fail(path, key, f"must be a mapping, got {type(value).__name__}")
    for name in value:
        if not isinstance(name, str):
            _fail(path, key, f"the key {name!r} must be a string; quote it")
        if allowed is not None and name not in allowed:
            _fail(path, f"{key}.{name}" if key != "top level" else name, f"unknown key; allowed: {', '.join(allowed)}")
    return value


def _or_empty(value: Any, empty: Any) -> Any:
    """A key left blank in YAML reads as None; treat it as empty."""
    return empty if value is None else value


def _text(path: Path, key: str, value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        _fail(path, key, f"must be a non-empty string, got {value!r}")
    return value


def _read(path: Path) -> _Settings:
    try:
        raw = yaml.load(path.read_text(encoding="utf-8"), Loader=_UniqueKeyLoader)  # a SafeLoader subclass
    except OSError as error:
        raise SoundscapeError(f"{path}: cannot be read: {error.strerror or error}") from error
    except (yaml.YAMLError, UnicodeDecodeError) as error:
        raise SoundscapeError(f"{path}: not valid YAML: {error}") from error
    top = _mapping(path, "top level", raw, _TOP_KEYS)
    if "soundscape" not in top:
        _fail(path, "soundscape", "missing; give the soundscape a name")
    name = _text(path, "soundscape", top["soundscape"])
    description = _text(path, "description", top["description"]).strip() if "description" in top else ""

    attribution: dict[Path, list[AttributionRow]] = {}
    sounds: dict[str, Sound] = {}
    for sound_name, entry in _mapping(path, "sounds", _or_empty(top.get("sounds"), {})).items():
        key = f"sounds.{sound_name}"
        if not _NAME.match(sound_name):
            _fail(path, key, "a sound name starts with a letter and holds letters, digits, _ and -")
        entry = _mapping(path, key, entry, _SOUND_KEYS)
        if "file" not in entry:
            _fail(path, f"{key}.file", "missing; name the sound's file")
        sound_path = _sound_file(path, f"{key}.file", _text(path, f"{key}.file", entry["file"]))
        rows = attribution.setdefault(sound_path.parent, _attribution_rows(sound_path.parent))
        row = next((row for row in rows if row.file == sound_path.name), None)
        if row is None:
            _fail(path, f"{key}.file", f"{sound_path.name} has no row in {sound_path.parent / ATTRIBUTION_NAME}")
        try:
            duration_s = ogg_info(sound_path).duration_s
        except (ValueError, IndexError, struct.error) as error:
            _fail(path, f"{key}.file", f"{sound_path} is not an Ogg Vorbis file: {error}")
        use = _text(path, f"{key}.use", entry["use"]) if "use" in entry else row.used_for
        sounds[sound_name] = Sound(
            name=sound_name, path=sound_path, use=use, licence=row.licence, duration_s=duration_s
        )

    slots: dict[str, tuple[str, ...]] = {}
    for slot, value in _mapping(path, "slots", _or_empty(top.get("slots"), {}), SLOT_NAMES).items():
        names = [value] if isinstance(value, str) else value
        if not isinstance(names, list) or not all(isinstance(item, str) for item in names):
            _fail(path, f"slots.{slot}", f"must be a sound name or a list of sound names, got {value!r}")
        slots[slot] = tuple(names)

    rules: list[tuple[str, str, str]] = []
    entries = _or_empty(top.get("rules"), [])
    if not isinstance(entries, list):
        _fail(path, "rules", f"must be a list, got {type(entries).__name__}")
    for index, entry in enumerate(entries):
        key = f"rules[{index}]"
        entry = _mapping(path, key, entry, _RULE_KEYS)
        if "name" not in entry:
            _fail(path, f"{key}.name", "missing; give the rule a name")
        rule_name = _text(path, f"{key}.name", entry["name"])
        if any(rule_name == existing for _key, existing, _source in rules):
            _fail(path, f"{key}.name", f"the rule name {rule_name!r} is used twice")
        if ("lua" in entry) == ("lua_file" in entry):
            _fail(path, key, "give exactly one of lua (the function's text) and lua_file (a file beside this one)")
        if "lua" in entry:
            rules.append((f"{key}.lua", rule_name, _text(path, f"{key}.lua", entry["lua"])))
        else:
            lua_path = path.parent / _text(path, f"{key}.lua_file", entry["lua_file"])
            try:
                source = lua_path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as error:
                _fail(path, f"{key}.lua_file", f"{lua_path} cannot be read: {getattr(error, 'strerror', None) or error}")
            rules.append((f"{key}.lua_file", rule_name, source))

    return _Settings(path=path, name=name, description=description, sounds=sounds, slots=slots, rules=rules)


def _sound_file(path: Path, key: str, value: str) -> Path:
    """A sound's file: beside the settings file first, then among the packaged sounds."""
    relative = Path(value).expanduser()
    candidates = [relative] if relative.is_absolute() else [path.parent / relative, SOUND_DIR / relative]
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    _fail(path, key, f"no such sound file {value!r}; looked for {' and '.join(str(c) for c in candidates)}")


def _attribution_rows(directory: Path) -> list[AttributionRow]:
    attribution_file = directory / ATTRIBUTION_NAME
    return read_attribution(attribution_file) if attribution_file.is_file() else []
