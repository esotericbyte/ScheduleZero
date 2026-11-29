# ScheduleZero upstream test bed

A separate Poetry project for testing the scheduler ScheduleZero is built on, APScheduler 4.x, and for running the ding-dong clock. It has its own `pyproject.toml`, its own lock file and its own virtual environment, and it changes nothing in the scheduler package beside it.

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

The test bed needs things the scheduler must not ship: pytest, Typer and three quarters of a megabyte of sound recordings. It also needs to move independently. The point of a test bed is to run the same checks against another APScheduler release, upstream's main branch or a fork, and that means changing one dependency and re-locking without touching the lock the scheduler is deployed from.

So it is its own installable, `schedule-zero-testbed`, importing as `schedule_zero_testbed`, in `testbed/` at the repository root. Poetry 2.2.1, the version installed here, has no workspace command, so the link to the scheduler is a path dependency on the parent directory, held in a dependency group named `schedulezero`. The group is installed by default; leave it out and the environment holds APScheduler and the test bed and nothing of ScheduleZero.

## 2 Install and run

Run everything from this directory.

```
cd testbed
poetry install
poetry run pytest
```

`poetry run pytest` starts nothing outside its own process: no ScheduleZero server, no handler process, no audio. The whole suite takes about 40 seconds.

To run only one tier:

```
poetry run pytest -m upstream
poetry run pytest -m testbed
poetry run pytest -m schedulezero
```

For an environment with no ScheduleZero in it at all, install without the group. The `schedulezero` tier then skips itself.

```
poetry sync --without schedulezero
poetry run pytest
```

Every run prints the versions under test in the pytest header, for example `under test: apscheduler 4.0.0a6, anyio 4.16.0, schedule-zero 0.2.0`.

## 3 The three tiers

Each test file sits in exactly one directory under `tests/`, and the directory says whose behaviour a failure is about. `tests/test_tiers.py` enforces the import rules below, so a file cannot drift into the wrong tier unnoticed.

### 3.1 `tests/upstream`: APScheduler alone

These files import APScheduler, anyio, pytest and the standard library, and nothing else. Each one states in its docstring what it proves about APScheduler, which old ScheduleZero test raised the question, and the release it was observed on. A failure here is about APScheduler.

Some of these tests describe behaviour rather than demand it. `test_job_executors.py`, for one, records that on 4.0.0a6 a synchronous job under `AsyncScheduler` runs on the event loop thread unless the `threadpool` executor is named. If a later release changes that, the test fails, and the failure is the news.

### 3.2 `tests/chimes`: the test bed's own pieces

These import the test bed and may import APScheduler, but never ScheduleZero. They cover the chime plan, the compressed clock, the handler, the players, the sound files and the command line, and they run the clock on APScheduler. A failure here points at the test bed first.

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

It can be scheduled three ways. `chime_runner.run_chime_plan` schedules it directly on an `AsyncScheduler`, one `DateTrigger` per event. `ding_dong_zmq.DingDongZMQHandler` wraps it as a ScheduleZero remote handler, the shape the old file had. And since each method is a plain callable taking a dict, it can be registered wherever ScheduleZero accepts one.

### 5.1 One sound at a time

Every sound plays to its end before the next begins. An hour of N strikes is the strike recording played N times, one after another; no strike rings into the next. The strike recording is 8.5 s long, so three o'clock takes 25.5 s and midnight's 24 strikes take 204 s, plus whatever the player needs to start each one.

The handler does not time this with a fixed interval. `Player.play` returns a `concurrent.futures.Future` that completes when that sound has finished, and the handler waits on it before it starts the next sound. A command-line player exits when playback ends, so `CommandPlayer` waits on the process and completes the future when it exits; `SilentPlayer` completes at once. The future can also be given a callback with `add_done_callback`, or awaited from a coroutine through `asyncio.wrap_future`.

`pause_after` adds a silence after every sound. It is zero by default; the command line sets it with `--pause`, in seconds.

Two chimes never mix either. If a quarter chime is called while an hour is still striking, it waits and rings after the last strike. In real time this does not arise, since the longest hour ends over 11 minutes before the next quarter is due.

Because a strike now lasts minutes, it must not run on the scheduler's event loop. `chime_runner` puts the handler's methods on APScheduler's `threadpool` job executor, and `tests/chimes/test_ding_dong_on_compressed_clock.py` checks that a job due in the middle of a long strike still starts on time.

### 5.2 The compressed clock

APScheduler 4 has no clock to inject; its triggers read the real time. The test bed does not fake time. `CompressedClock` maps each simulated instant to a real one at a fixed speed-up, and APScheduler is given real run times. Two simulated days of chimes, 192 events, play in a four-second window, and APScheduler does real scheduling work for every one of them. The player is silent there, and a silent sound completes at once, so nothing waits.

With `--audio` a compressed plan is still played one sound at a time, at full length, so it goes on ringing long after its window: a simulated day is 300 strikes and 72 quarter chimes, about an hour of sound.

## 6 The command line

```
poetry run sz-testbed plan                      # the two-day plan, 192 events
poetry run sz-testbed sounds                    # each sound file with its source and licence
poetry run sz-testbed chime --hours 24 --window 3   # a simulated day in three seconds, silent
poetry run sz-testbed chime --hours 48 --audio  # a real clock for two days, on APScheduler alone
poetry run sz-testbed strike 3                  # strike three now, aloud: three strikes, 25.5 s
poetry run sz-testbed strike 3 --pause 0.5      # the same with half a second of silence after each
poetry run sz-testbed quarter 2                 # chime the half hour now, aloud
poetry run sz-testbed serve                     # ZeroMQ handler for a running ScheduleZero server
```

`serve` is the old handler process. It registers with a ScheduleZero server that is already running and does not start one. `--test`, the default, is `ding-dong-test` on port 4246 talking to a server on 4242; `--deploy` is `ding-dong-handler` on 4245 talking to 4243. The old environment variables still work.

Audio goes through a command-line player found on the machine: `paplay`, `pw-play`, `ffplay`, `mpv`, `ogg123`, `play` or `cvlc`, in that order. With none of them installed the handler logs its chimes and stays silent.

## 7 Sounds

The four recordings in `src/schedule_zero_testbed/sounds/` are of a 1920s Gustav Becker wall clock chiming the Westminster quarters, published on Freesound under CC0 1.0. `ATTRIBUTION.md` in that directory gives the source URL, author, licence, edit and checksum of each file, and `tests/chimes/test_sounds.py` fails if a file and its row disagree.

Only CC0 and CC BY sounds may be added. A new file needs its row in `ATTRIBUTION.md` in the same change.

## 8 Testing a different APScheduler

Change the one dependency with Poetry and run the suite again. Nothing in the scheduler package moves.

```
poetry add "apscheduler==4.0.0a6" --allow-prereleases
poetry add "git+https://github.com/agronholm/apscheduler.git#master"
poetry add --editable ../../apscheduler
poetry run pytest -m upstream
```

The `schedulezero` group resolves the scheduler's declared dependency ranges afresh rather than reading its lock file, so it can pick newer releases than the scheduler is deployed with. That is deliberate: it is how the test bed found that the scheduler needs `sqlalchemy[asyncio]` once SQLAlchemy 2.1 is installed.
