---
title: Job Dispatch
tags:
  - api
  - specification
  - user-docs
status: complete
---

# Job dispatch: acknowledge, then complete

How the server runs a job on a handler, what travels between them, and the settings that bound it.

## Contents

1. §1 The shape of a job
2. §2 The messages: §2.1 the request, §2.2 the acknowledgement, §2.3 the completion report, §2.4 the server's answer to a report
3. §3 Timeouts and what each one does: §3.1 delivery, §3.2 the job, §3.3 what is never retried
4. §4 Concurrency: §4.1 on the server, §4.2 in a handler, §4.3 functions scheduled without a handler
5. §5 Settings
6. §6 What the execution log holds
7. §7 Handlers written before this protocol
8. §8 Writing a handler

## 1 The shape of a job

A job is two exchanges, not one. The server sends the request and the handler answers at once that it has it. The handler then does the work in a worker thread, and when the work has ended it tells the server so, in a message of its own to the server's registration socket. The server matches that message to the job by the run identity the request carried.

On the server the whole of this is one coroutine, `JobExecutor.__call__`, which APScheduler runs as the job. It returns when the handler's report has arrived, so the scheduler's job stays open for as long as the handler is working and APScheduler's `JobReleased` event means that the work ended. Nothing on the server waits in a thread: each request has a ZeroMQ socket of its own on the event loop, and the wait for the report is a future.

## 2 The messages

All messages are JSON over ZeroMQ REQ and REP sockets. The names are in `schedule_zero/dispatch_protocol.py`.

### 2.1 The request

Sent by the server to the handler's own socket.

```json
{"method": "play_hour_bongs", "params": {"hour": 5}, "run_id": "0e8f6a52-…"}
```

`run_id` is the run's identity. A scheduled run carries APScheduler's own job id, the one its `JobAcquired` and `JobReleased` events carry. A run made by `POST /api/run_now` is given an id of its own. A request that is sent again, because it was not delivered, carries the same identity.

### 2.2 The acknowledgement

The handler's answer on that socket, sent before any of the work.

```json
{"accepted": true, "run_id": "0e8f6a52-…"}
```

A handler that is sent a run it has already taken on answers the same with `"duplicate": true` added, and does not run it a second time.

Two answers are not acknowledgements and stand as the job's result: a refusal the handler can give at once, such as `{"success": false, "error": "Unknown method: …"}`, and the result itself from a handler that predates the protocol (§7).

### 2.3 The completion report

Sent by the handler to the server's registration socket, the one it registered on, as the method `report_completion`. There is no HTTP route for it.

```json
{"method": "report_completion",
 "params": {"run_id": "0e8f6a52-…",
            "handler_id": "ding-dong-handler",
            "outcome": "success",
            "result": {"success": true, "bong_count": 5},
            "error": null,
            "started_at": "2026-11-29T05:00:00.012345+00:00",
            "ended_at": "2026-11-29T05:00:42.512345+00:00"}}
```

`outcome` is `success` or `error`. `result` is what the method returned and `error` is the message of what it raised. The two times are by the handler's clock.

### 2.4 The server's answer to a report

| Answer | Meaning |
|---|---|
| `{"success": true, "status": "recorded"}` | Written to the execution log; the job is released. |
| `{"success": true, "status": "recorded_late"}` | Written, though the server had stopped waiting for the run (§3.2). |
| `{"success": false, "status": "unknown_run"}` | The server did not dispatch this run, or has restarted since. |
| `{"success": false, "status": "wrong_handler"}` | The run was sent to another handler. |
| `{"success": false, "status": "already_completed"}` | A report for this run has been recorded already. |
| `{"success": false, "error": "Invalid completion report: …"}` | A field is missing or malformed. |

A handler sends a report that got no answer again, three times by default. It does not send again a report the server answered, whatever the answer.

## 3 Timeouts and what each one does

### 3.1 Delivery

The handler must accept the connection and acknowledge within `delivery_timeout`, 10 seconds by default. This bounds the delivery and never the job.

A request that was not delivered is sent again, up to `delivery_attempts` times, with a growing pause between attempts. Not delivered means one of three things: the handler is not registered, it did not accept a connection in time, or it registered as a handler that acknowledges and did not acknowledge in time. Sending again is safe in the third case because the request carries the same run identity and a handler runs a run once (§2.2). When every attempt has failed the job fails with `DeliveryError` and is recorded as `error`.

### 3.2 The job

Once acknowledged, a job may run for `max_job_duration`, one hour by default, counted from the acknowledgement. The limit can be set for one handler or one method of it (§5). A job that has not completed by then is recorded as `abandoned`, the scheduler's job is released with the error `JobAbandoned`, and the request is not sent again, because the handler may still be working on it.

If the report does arrive later it is still recorded: the record takes the reported outcome and is marked `reported_late`.

A handler that registers again, or reports itself offline, does not end its open runs early. They end at their own limit.

### 3.3 What is never retried

A request that reached its handler is not sent again. A job the handler reports as failed is the job's failure: it raises `HandlerError` and is recorded as `error` after one call of the handler. Before this protocol the server called a failing or slow handler three times.

## 4 Concurrency

### 4.1 On the server

`max_running_jobs` is how many jobs the scheduler runs at once, 8 by default. Every schedule runs the one task the server registers, `job_executor`, and APScheduler limits running jobs per task, so this is the limit for the whole server. APScheduler's own default is 1, which runs every job one after another however the handlers are written.

Two runs of the same schedule can overlap under this setting, when a run lasts longer than the schedule's interval. APScheduler 4.0.0a6 has no limit per schedule.

### 4.2 In a handler

A handler runs job methods in worker threads and answers its socket from another thread, so a long job never stops it acknowledging the next one. By default it runs one job at a time: the others are acknowledged at once and wait their turn, and the time they wait counts toward `max_job_duration`. That default is what handlers had before, when they were called one request at a time, and some rely on it.

A handler whose methods are safe to run together passes `max_workers` to `ZMQHandlerBase`, and up to that many jobs then run at once.

### 4.3 Functions scheduled without a handler

A synchronous function scheduled directly on the server's scheduler, with `add_schedule` or `configure_task`, runs in a worker thread and never on the event loop. `LoopSafeJobExecutor` (`schedule_zero/local_job_executor.py`) is the scheduler's default job executor: it awaits a coroutine function on the loop and runs anything else in APScheduler's thread pool. `LocalHandlerRegistry.execute` does the same for a local handler.

## 5 Settings

The settings are read from the `dispatch` section of the configuration file (`SCHEDULEZERO_CONFIG_PATH`, `config.yaml` by default) and from the environment, which wins. A value that is not a number or is out of range stops the server at start.

```yaml
dispatch:
  max_running_jobs: 8
  delivery_timeout: 10
  delivery_attempts: 3
  max_job_duration: 3600
  job_durations:
    reports: 7200
    reports.build_monthly: 14400
```

| Setting | Environment variable | Default | Meaning |
|---|---|---|---|
| `max_running_jobs` | `SCHEDULEZERO_MAX_RUNNING_JOBS` | 8 | Jobs the scheduler runs at once (§4.1). |
| `delivery_timeout` | `SCHEDULEZERO_DELIVERY_TIMEOUT` | 10 | Seconds a handler has to accept and acknowledge a request (§3.1). |
| `delivery_attempts` | `SCHEDULEZERO_DELIVERY_ATTEMPTS` | 3 | Times an undelivered request is sent (§3.1). |
| `max_job_duration` | `SCHEDULEZERO_MAX_JOB_DURATION` | 3600 | Seconds a job may run before it is abandoned (§3.2). |
| `job_durations` | none | empty | `max_job_duration` for a handler (`reports`) or a method (`reports.build_monthly`). The method's entry wins. |

A handler has three settings of its own, passed to `ZMQHandlerBase`: `max_workers` (1), `completion_report_attempts` (3) and `shutdown_grace` (10 seconds, how long `stop` waits for running jobs to finish and report).

## 6 What the execution log holds

Each run is one record in the in-memory execution log, served by `/api/executions`. The fields this protocol adds or changes:

| Field | Meaning |
|---|---|
| `run_id` | The run's identity (§2.1). `job_id` is the schedule's and is shared by every run of it. |
| `started_at`, `completed_at` | By the server's clock: when the run was dispatched and when the server learned how it ended. |
| `handler_started_at`, `handler_ended_at` | By the handler's clock, from its report. Null for a handler that answers with the result. |
| `status` | `running`, `success`, `error`, `retry` (not delivered, being sent again) or `abandoned` (§3.2). |
| `result`, `result_summary` | What the method returned, and the same as one line cut to 200 characters. |
| `error` | The handler's error, the reason delivery failed, or why the run was abandoned. |
| `attempt_number`, `max_attempts` | Which delivery attempt this is, out of how many. |
| `reported_late` | The report arrived after the run had been abandoned. |

`/api/executions/stats` gains `abandoned_count`.

The log is in memory and holds the last 1,000 runs. A completion is written by one function, `JobExecutionLog.record_completion`, which `JobExecutor` is given as `write_completion`; a durable store of runs replaces that function.

## 7 Handlers written before this protocol

A handler says which protocol it speaks when it registers, with `"protocol": 2` in its `register` message. One that says nothing is taken as a handler that answers each request with the result, and is treated so:

1. Its answer to a request is accepted as the completion, and no report is expected.
2. The server waits for that answer for as long as the job may run, on the same socket, so a slow job is not sent again as it used to be.
3. A request it did not accept a connection for is still sent again.

A program built on `ZMQHandlerBase` needs no change: it acknowledges, runs in a worker thread and reports as soon as it runs on this version. Its methods are called as before, one at a time unless it asks for more (§4.2).

A request without `run_id`, as `ZMQClient.call` makes one, is a direct call: the handler runs it where it is received and answers with the result. While such a call runs the handler acknowledges nothing, so direct calls are for short methods.

## 8 Writing a handler

```python
from schedule_zero.zmq_handler_base import ZMQHandlerBase


class ReportHandler(ZMQHandlerBase):
    def build_monthly(self, params):
        ...  # as long as it takes
        return {"pages": 12}


ReportHandler(
    handler_id="reports",
    handler_address="tcp://127.0.0.1:4250",
    server_address="tcp://127.0.0.1:4242",
    max_workers=2,
).run()
```

Every public method is a job method. It takes the job's parameters and returns a value that can be sent as JSON; a dict is returned with `"success": true` added, and an exception fails the job with its message.
