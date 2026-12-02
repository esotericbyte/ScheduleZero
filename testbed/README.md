# ScheduleZero upstream test bed

A separate uv project for testing the scheduler ScheduleZero is built on, APScheduler 4.x, and for running the ding-dong clock. It has its own `pyproject.toml`, its own lock file and its own virtual environment, and it changes nothing in the scheduler package beside it.

## Contents

1. Why it is a separate project
2. Install and run
3. The three tiers
4. Reporting a failure upstream
5. The ding-dong clock
6. The command line
7. Sounds
8. Testing a different APScheduler

## 1 Why it is a separate project

The test bed needs things the scheduler must not ship: pytest, Typer, a YAML reader, a Lua runtime and about three and a half megabytes of sound recordings. It also needs to move independently. The point of a test bed is to run the same checks against another APScheduler release, upstream's main branch or a fork, and that means changing one dependency and re-locking without touching the lock the scheduler is deployed from.

So it is its own installable, `schedule-zero-testbed`, importing as `schedule_zero_testbed`, in `testbed/` at the repository root. It is not a member of a uv workspace, because a workspace shares one lock file, and a different APScheduler here would then move the lock the scheduler is deployed from. The link to the scheduler is a path source on the parent directory, held in a dependency group named `schedulezero`. The group is installed by default; leave it out and the environment holds APScheduler and the test bed and nothing of ScheduleZero.

## 2 Install and run

Run everything from this directory.

```
cd testbed
uv sync
uv run pytest
```

`uv run pytest` starts nothing outside its own process: no ScheduleZero server, no handler process, no audio. The whole suite takes about a minute.

To run only one tier:

```
uv run pytest -m upstream
uv run pytest -m testbed
uv run pytest -m schedulezero
```

For an environment with no ScheduleZero in it at all, install without the group. The `schedulezero` tier then skips itself.

```
uv sync --no-group schedulezero
uv run pytest
```

Every run prints the versions under test in the pytest header, for example `under test: apscheduler 4.0.0a6, anyio 4.16.0, schedule-zero 0.2.0`.

## 3 The three tiers

Each test file sits in exactly one directory under `tests/`, and the directory says whose behaviour a failure is about. `tests/test_tiers.py` enforces the import rules below, so a file cannot drift into the wrong tier unnoticed.

### 3.1 `tests/upstream`: APScheduler alone

These files import APScheduler, anyio, pytest and the standard library, and nothing else. Each one states in its docstring what it proves about APScheduler, which old ScheduleZero test raised the question, and the release it was observed on. A failure here is about APScheduler.

Some of these tests describe behaviour rather than demand it. `test_job_executors.py`, for one, records that on 4.0.0a6 a synchronous job under `AsyncScheduler` runs on the event loop thread unless the `threadpool` executor is named. If a later release changes that, the test fails, and the failure is the news.

### 3.2 `tests/chimes`: the test bed's own pieces

These import the test bed and may import APScheduler, but never ScheduleZero. They cover the chime plan, the compressed clock, the handler, the players, the sound files, the soundscapes with their Lua sandbox and the command line, and they run the clock on APScheduler. A failure here points at the test bed first.

### 3.3 `tests/schedulezero`: ScheduleZero on APScheduler

These import `schedule_zero`. A failure here points at ScheduleZero first, and says nothing about APScheduler until it has been reduced to a file that would fit in `tests/upstream`.

## 4 Reporting a failure upstream

A file in `tests/upstream` is already a minimal reproduction. Copy the one file into any environment that holds the APScheduler release in question and pytest, and run it by name:

```
pytest test_job_executors.py
```

The async tests use anyio's pytest plugin with `pytestmark = pytest.mark.anyio`, which is what APScheduler's own test suite uses, so a file can be offered upstream without rewriting its fixtures. anyio comes with APScheduler.

## 5 The ding-dong clock

`DingDongHandler` is the port of `tests/ding_dong_handler.py`. It keeps the four methods the old README lists, each taking one `params` dict and returning a dict:

1. `play_hour_bongs` strikes the hour on the 24-hour clock, with 24 bongs at midnight. `params["hour"]` defaults to the current UTC hour.
2. `play_quarter_chime` chimes a quarter. `params["quarter"]` is 1 for :15, 2 for :30 and 3 for :45.
3. `get_chime_log` returns one line per chime since the last clear.
4. `clear_log` empties the log.

The handler no longer subclasses the ZeroMQ base class and needs no server. Its player, its pause after each sound and its wall clock are passed in, which is what lets a test drive it without audio and without waiting.

It can be scheduled three ways. `chime_runner.run_chime_plan` schedules it directly on an `AsyncScheduler`, one `DateTrigger` per event. `ding_dong_zmq.DingDongZMQHandler` wraps it as a ScheduleZero remote handler, the shape the old file had; a chime sent by a server is acknowledged at once, struck in a worker thread and reported to the server when its last sound has ended, so a long strike is neither timed out nor sent again. And since each method is a plain callable taking a dict, it can be registered wherever ScheduleZero accepts one.

### 5.1 One sound at a time

Every sound plays to its end before the next begins. An hour of N strikes is the strike recording played N times, one after another; no strike rings into the next. The strike recording is 8.5 s long, so three o'clock takes 25.5 s and midnight's 24 strikes take 204 s, plus whatever the player needs to start each one.

The handler does not time this with a fixed interval. `Player.play` returns a `concurrent.futures.Future` that completes when that sound has finished, and the handler waits on it before it starts the next sound. A command-line player exits when playback ends, so `CommandPlayer` waits on the process and completes the future when it exits; `SilentPlayer` completes at once. The future can also be given a callback with `add_done_callback`, or awaited from a coroutine through `asyncio.wrap_future`.

`pause_after` adds a silence after every sound. It is zero by default; the command line sets it with `--pause`, in seconds.

Two chimes never mix either. If a quarter chime is called while an hour is still striking, it waits and rings after the last strike. In real time this does not arise, since the longest hour ends over 11 minutes before the next quarter is due.

Because a strike now lasts minutes, it must not run on the scheduler's event loop. `chime_runner` puts the handler's methods on APScheduler's `threadpool` job executor, and `tests/chimes/test_ding_dong_on_compressed_clock.py` checks that a job due in the middle of a long strike still starts on time.

### 5.2 The compressed clock

APScheduler 4 has no clock to inject; its triggers read the real time. The test bed does not fake time. `CompressedClock` maps each simulated instant to a real one at a fixed speed-up, and APScheduler is given real run times. Two simulated days of chimes, 192 events, play in a four-second window, and APScheduler does real scheduling work for every one of them. The player is silent there, and a silent sound completes at once, so nothing waits.

With `--audio` a compressed plan is still played one sound at a time, at full length, so it goes on ringing long after its window: a simulated day is 300 strikes and 72 quarter chimes, about an hour of sound.

### 5.3 Soundscapes

Which sounds a chime plays is read from a YAML settings file, a soundscape. The packaged default, `src/schedule_zero_testbed/soundscapes/default.yaml`, is the clock as it has always sounded: the Westminster quarters and a single gong repeated once per strike. A handler given no soundscape uses it, so with no settings file nothing changes.

Any other settings file is laid over the default. A sound or slot it names replaces the default's; whatever it leaves out stays. `--soundscape` on `strike`, `quarter`, `chime` and `serve` takes a file, or the name of a packaged soundscape.

#### 5.3.1 The settings file

```yaml
soundscape: night-whales          # a name, required
description: Whales after the night hours.

sounds:                           # names for Ogg Vorbis files
  whale:
    file: whale_song_1.ogg        # beside this file, else among the packaged sounds
    use: Night hours              # optional; defaults to the attribution row's

slots:                            # each slot is a list of sound names
  after_quarter: []

rules:
  - name: whales-at-night
    lua: |
      function(t)
        if t.event == "hour" and (t.hour >= 22 or t.hour <= 4) then
          return {after = "whale"}
        end
      end
```

There are eight slots. A quarter chime plays `before_quarter`, then its own slot, `quarter_1`, `quarter_2` or `quarter_3`, then `after_quarter`. An hour chime plays `before_hour`, then `hour_strike` once for every strike, then `after_hour`. A slot may be one name, a list, or an empty list for silence.

The file is read with PyYAML's safe loader and checked in full when it is loaded. An unknown key, a missing sound file, a file that is not Ogg Vorbis, a sound with no row in the `ATTRIBUTION.md` of its own directory, a slot naming an unknown sound and a Lua syntax error are all errors at load, and the message names the file and the key, for example `my.yaml: slots.after_hour[1]: unknown sound 'whale'`. `sz-testbed soundscape check FILE` loads a file and prints what it defines.

#### 5.3.2 Rules

A rule is a Lua function, written in the settings file under `lua`, or in a file beside it named by `lua_file`. The text is either a function expression, `function(t) ... end`, or a chunk that returns one, which leaves room for helper functions above it.

The rule is given one table describing the chime:

| Field | Value |
|---|---|
| `year`, `month`, `day` | The chime's date |
| `hour`, `minute` | Its time, on the 24-hour clock |
| `weekday` | 1 for Monday to 7 for Sunday |
| `yday` | Day of the year, from 1 |
| `event` | `"hour"` or `"quarter"` |
| `quarter` | 1, 2 or 3 at a quarter chime; nil on the hour |
| `strikes` | How many times the hour strikes; 0 at a quarter |
| `slot` | The chime's own slot, `"hour_strike"` or for example `"quarter_2"` |

It returns nothing, or a table with any of three keys. `before` and `after` are sounds to add before and after the chime. `replace` is a table of `slot = sounds`, played in place of one of the chime's own slots. In all three, sounds are one sound name or a list of at most eight.

Rules run in the order they are written. Their additions gather, and when two replace the same slot the later one wins. The date and time are the clock's own: the test bed's clock runs in UTC unless the plan is started with an offset.

A rule sees only the moment of its chime and has no random numbers, so `sz-testbed soundscape plan` can list exactly what the clock will play.

A rule that fails costs the clock nothing. If any rule raises an error, runs past a limit or returns something unusable, the failure is logged as a warning and that one chime plays its slots with no rule applied.

#### 5.3.3 The sandbox

Rules run inside Python through lupa, in PUC Lua 5.4, as untrusted code. `lua_rules.py` describes the confinement; in short:

1. `io`, `os`, `package`, `require`, `debug`, `load`, `loadfile`, `dofile`, lupa's `python` table, coroutines, `pcall`, the metatable and raw-access functions and `print` are deleted from the runtime. The string library keeps `byte`, `char`, `format`, `len`, `lower`, `sub` and `upper`. What is left is arithmetic, `table`, iteration and `error`.
2. lupa registers neither `python.eval` nor `python.builtins`, its attribute filter refuses every attribute of a Python object, and a rule is only ever handed numbers and strings.
3. Rule text compiles as source only, never bytecode.
4. Each run is limited to 100,000 Lua instructions and half a second, and the runtime to 2 MiB of memory. A rule has no way to catch the error that stops it.

`tests/chimes/test_lua_rules.py` runs 47 scripts that each try one way out and checks that the same kind of script does get out of an unstripped runtime.

#### 5.3.4 The example

`soundscapes/example_birds_whales_bells.yaml` is an example, not the default. It keeps the clock and adds a blackbird around a dawn that moves through the year, a cuckoo on spring half hours, a nightingale on May and June evenings, humpback whales after the night hours, sleigh bells in December and a church bell on Sundays, Christmas Day and Easter Sunday, the last worked out in Lua in a file beside it.

`soundscapes/example_handbells.yaml` is a second example. It names the seventeen hand bell recordings as one set, the thirteen notes of a chromatic octave and four more, and keeps the clock; its one rule rings, after each hour strike, the bell whose note is the hour counted in semitones up from C6.

## 6 The command line

```
uv run sz-testbed plan                      # the two-day plan, 192 events
uv run sz-testbed sounds                    # each sound file with its source and licence
uv run sz-testbed chime --hours 24 --window 3   # a simulated day in three seconds, silent
uv run sz-testbed chime --hours 48 --audio  # a real clock for two days, on APScheduler alone
uv run sz-testbed strike 3                  # strike three now, aloud: three strikes, 25.5 s
uv run sz-testbed strike 3 --pause 0.5      # the same with half a second of silence after each
uv run sz-testbed quarter 2                 # chime the half hour now, aloud
uv run sz-testbed serve                     # ZeroMQ handler for a running ScheduleZero server
uv run sz-testbed soundscape list           # the packaged soundscapes
uv run sz-testbed soundscape check my.yaml  # load a settings file and print what it defines
uv run sz-testbed soundscape plan --soundscape example_birds_whales_bells --date 2026-06-21 --hours 24
uv run sz-testbed strike 23 --soundscape example_birds_whales_bells   # aloud: 23 strikes and a whale
```

`soundscape plan` is a dry run. It plays nothing and prints the sounds each chime would play, one line per chime, with any rule failure under the chime it affected; it exits with 1 if there was one. `--date` is the first whole hour, a date or an ISO 8601 time, read as UTC when it has no offset.

```
2026-06-21 Sun 03:00  hour     hour_bong x3, blackbird, whale_1  (47.6 s)
2026-06-21 Sun 03:15  quarter  quarter_1, blackbird  (25.6 s)
```

`serve` is the old handler process. It registers with a ScheduleZero server that is already running and does not start one. `--test`, the default, is `ding-dong-test` on port 4246 talking to a server on 4242; `--deploy` is `ding-dong-handler` on 4245 talking to 4243. The old environment variables still work.

Audio goes through a command-line player found on the machine: `paplay`, `pw-play`, `ffplay`, `mpv`, `ogg123`, `play` or `cvlc`, in that order. With none of them installed the handler logs its chimes and stays silent.

## 7 Sounds

`src/schedule_zero_testbed/sounds/` holds twenty-eight recordings. The four the clock plays by default are of a 1920s Gustav Becker wall clock chiming the Westminster quarters, published on Freesound under CC0 1.0. Seven more are for soundscapes and come from Wikimedia Commons: a blackbird, a cuckoo, a nightingale, two phrases of humpback whale song, sleigh bells and a church bell, under CC0 1.0, CC BY 3.0 and CC BY 2.5. The last seventeen are hand bells from Freesound, `handbell_*.ogg`: one chromatic octave of single bells named by sounding pitch, `handbell_C6.ogg` to `handbell_C7.ogg`, an ascending run, a cluster and a reversed cluster of the same bells, under CC BY 4.0, and a many-tongued hand bell under CC0 1.0.

`ATTRIBUTION.md` in that directory gives the source URL, author, licence, edit and checksum of each file, and `tests/chimes/test_sounds.py` fails if a file and its row disagree.

Only CC0 and CC BY sounds may be added. A new file needs its row in `ATTRIBUTION.md` in the same change, and a soundscape refuses to load a sound that has none.

## 8 Testing a different APScheduler

Change the one dependency with uv and run the suite again. Nothing in the scheduler package moves.

```
uv add "apscheduler==4.0.0a6"
uv add "git+https://github.com/agronholm/apscheduler.git" --branch master
uv add --editable ../../apscheduler
uv run pytest -m upstream
```

The `schedulezero` group resolves the scheduler's declared dependency ranges afresh rather than reading its lock file, so it can pick newer releases than the scheduler is deployed with. That is deliberate: it is how the test bed found that the scheduler needs `sqlalchemy[asyncio]` once SQLAlchemy 2.1 is installed.
