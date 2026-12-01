"""Pydantic schemas for the ScheduleZero HTTP API.

These models are the source of truth for the wire. The OpenAPI document is
exported from them (``schedulezero openapi-export``) and committed as
``openapi.json``; frontend types are generated from that file and are never
written by hand.

The shapes are the ones the server this API replaced answered with, so a
client written against that server reads the same JSON.
"""
from datetime import datetime
from typing import Annotated, Any, Literal, Self
from zoneinfo import ZoneInfo

from apscheduler.abc import Trigger
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


# --- Triggers -------------------------------------------------------------

class _TriggerSpec(BaseModel):
    """Common behaviour of the three trigger shapes.

    A field the trigger does not know is refused, and so is a combination
    APScheduler itself refuses: the trigger is built once during validation,
    so its own checks are reported as a 422 and not as a 500 at scheduling
    time.
    """

    model_config = ConfigDict(extra="forbid")

    def to_trigger(self) -> Trigger:
        raise NotImplementedError

    @model_validator(mode="after")
    def _trigger_can_be_built(self) -> Self:
        try:
            self.to_trigger()
        except Exception as exc:
            raise ValueError(str(exc)) from exc
        return self


class DateTriggerSpec(_TriggerSpec):
    """Run once, at ``run_date``."""

    type: Literal["date"]
    run_date: datetime = Field(
        description=(
            "When to run: an ISO 8601 date-time, or a Unix timestamp in "
            "seconds, which is read as UTC. An ISO value without an offset "
            "is read in the server's local time zone."
        )
    )

    def to_trigger(self) -> DateTrigger:
        return DateTrigger(run_time=self.run_date)


class IntervalTriggerSpec(_TriggerSpec):
    """Run repeatedly, the given time apart. The total must be positive."""

    type: Literal["interval"]
    weeks: float = Field(default=0, ge=0)
    days: float = Field(default=0, ge=0)
    hours: float = Field(default=0, ge=0)
    minutes: float = Field(default=0, ge=0)
    seconds: float = Field(default=0, ge=0)
    microseconds: float = Field(default=0, ge=0)
    start_time: datetime | None = Field(
        default=None, description="First run time. Defaults to now."
    )
    end_time: datetime | None = Field(
        default=None, description="No run is scheduled after this time."
    )

    def to_trigger(self) -> IntervalTrigger:
        return IntervalTrigger(**self.model_dump(exclude={"type"}, exclude_none=True))


CronField = int | str | None


class CronTriggerSpec(_TriggerSpec):
    """Run when the current time matches every given field.

    Each field takes an integer or an APScheduler cron expression such as
    ``"*/15"`` or ``"mon-fri"``.
    """

    type: Literal["cron"]
    year: CronField = None
    month: CronField = None
    day: CronField = None
    week: CronField = None
    day_of_week: CronField = None
    hour: CronField = None
    minute: CronField = None
    second: CronField = None
    start_time: datetime | None = Field(
        default=None, description="Earliest run time. Defaults to now."
    )
    end_time: datetime | None = Field(
        default=None, description="No run is scheduled after this time."
    )
    timezone: str | None = Field(
        default=None,
        description=(
            "IANA time zone name the fields are read in, such as `UTC`. "
            "Defaults to the server's local time zone."
        ),
    )

    @field_validator("timezone")
    @classmethod
    def _timezone_exists(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                ZoneInfo(value)
            except Exception as exc:
                raise ValueError(f"Unknown time zone: {value!r}") from exc
        return value

    def to_trigger(self) -> CronTrigger:
        return CronTrigger(**self.model_dump(exclude={"type"}, exclude_none=True))


TriggerSpec = Annotated[
    DateTriggerSpec | IntervalTriggerSpec | CronTriggerSpec,
    Field(discriminator="type"),
]


# --- Errors ---------------------------------------------------------------

class ErrorResponse(BaseModel):
    """What a refused request answers with, other than a validation error."""

    detail: str


# --- Health and configuration -----------------------------------------------

# How a run stands in the execution log.
ExecutionStatus = Literal["running", "success", "error", "retry", "abandoned"]


class ScheduleLastRun(BaseModel):
    """The newest run of a schedule that the execution log still holds."""

    run_id: str | None
    status: ExecutionStatus = Field(
        description="`running` and `retry` are a run still in flight; the others are how it ended."
    )
    started_at: datetime = Field(description="When the server dispatched the run.")
    completed_at: datetime | None
    error: str | None


class ScheduleHealth(BaseModel):
    """One schedule, and how its last run went."""

    id: str
    next_fire_time: datetime | None
    last_run: ScheduleLastRun | None = Field(
        description=(
            "Null when the execution log holds no run of this schedule: it has "
            "not run since the server started, or its runs have been pushed "
            "out of the log, or the log was cleared."
        )
    )


class HealthResponse(BaseModel):
    """What ``/api/health`` answers, with 200 when ``status`` is ``ok`` and 503 otherwise."""

    status: Literal["ok", "unavailable"]
    service: str
    scheduler: Literal["starting", "started", "stopping", "stopped"] = Field(
        description="The scheduler's run state. Only `started` is healthy."
    )
    store: Literal["ok", "unreachable"] = Field(
        description="Whether the scheduler's data store answered a query just now."
    )
    checked_at: datetime = Field(description="When the server made these checks.")
    schedules: list[ScheduleHealth] | None = Field(
        description=(
            "Every schedule in the store with its last outcome, from the "
            "in-memory execution log. Null when the store did not answer."
        )
    )


# --- Handlers ---------------------------------------------------------------

HandlerStatus = Literal["Connected", "Busy", "Disconnected"]


class HandlerInfo(BaseModel):
    id: str
    address: str | None
    methods: list[str]
    status: HandlerStatus = Field(
        description=(
            "`Connected`: the handler answered a ping just now. `Busy`: it did "
            "not answer, and the server is waiting on a run it sent there; a "
            "handler that answers with the result serves one request at a "
            "time, so it cannot answer a ping while it works. "
            "`Disconnected`: it did not answer, and nothing is waited on there."
        )
    )
    protocol: int = Field(
        description=(
            "What the handler said of itself when it registered: 2 acknowledges "
            "a job and reports its completion, 1 answers with the result."
        )
    )
    runs_in_flight: int = Field(
        description="Runs sent to this handler that the server is still waiting on."
    )


class HandlerListResponse(BaseModel):
    handlers: list[HandlerInfo]
    checked_at: datetime = Field(description="When the handlers were pinged.")


# --- Jobs -------------------------------------------------------------------

JobState = Literal["pending", "acquired", "running", "retry", "success", "error", "abandoned"]


class JobInfo(BaseModel):
    """A job in the scheduler's store: one run of a schedule, due or under way."""

    id: str = Field(
        description=(
            "APScheduler's job id. It is also the run identity the server "
            "sends the handler and the handler returns in its completion report."
        )
    )
    task_id: str
    schedule_id: str | None = Field(
        description="The schedule that fired the job. Null for a run started by hand."
    )
    manual_run_of: str | None = Field(
        description=(
            "For a run started with `POST /api/schedules/{schedule_id}/run`, "
            "the schedule whose job it runs."
        )
    )
    handler_id: str | None = Field(
        description="The handler the job calls, when its arguments name one."
    )
    method_name: str | None
    scheduled_fire_time: datetime | None
    created_at: datetime
    acquired_by: str | None = Field(
        description="The scheduler that has taken the job to run, if one has."
    )
    acquired_until: datetime | None
    state: JobState = Field(
        description=(
            "`pending`: no scheduler has taken the job yet. `acquired`: a "
            "scheduler has taken it and the server has not dispatched it. "
            "`running`: dispatched, and the server is waiting on the handler. "
            "`retry`: a delivery failed and the request is being sent again. "
            "The last three are a run that has ended and whose job is about "
            "to leave the store."
        )
    )
    attempt_number: int | None = Field(
        description="Which delivery attempt is under way, once the job is dispatched."
    )
    max_attempts: int | None
    dispatched_at: datetime | None = Field(
        description="When the server dispatched the run."
    )
    in_flight: bool = Field(
        description=(
            "The server's dispatch is waiting on this run: delivering it, or "
            "waiting for the handler to say how it ended."
        )
    )


class JobListResponse(BaseModel):
    jobs: list[JobInfo]
    count: int


# --- Schedules --------------------------------------------------------------

class JobTarget(BaseModel):
    """The handler method a job calls, and what it is called with."""

    handler_id: str = Field(min_length=1)
    job_method: str = Field(min_length=1)
    job_params: dict[str, Any]


CoalescePolicyName = Literal["earliest", "latest", "all"]
ConflictPolicyName = Literal["replace", "do_nothing", "exception"]


class ScheduleRequest(JobTarget):
    """A schedule to add.

    The last three fields are always handed to APScheduler as given, so a
    schedule never takes a setting from a default nobody chose. Left out,
    each is what APScheduler's own default came to for this server before
    the fields existed.
    """

    trigger: TriggerSpec
    job_id: str | None = Field(
        default=None,
        description=(
            "The schedule's id. Left out or empty, one is generated from the "
            "handler, the method and the time."
        ),
    )
    misfire_grace_time: float | None = Field(
        default=None,
        gt=0,
        description=(
            "How many seconds late a run may still start, after the server "
            "was down or busy at its time. A run later than that is skipped. "
            "Null means no limit."
        ),
    )
    coalesce: CoalescePolicyName = Field(
        default="latest",
        description=(
            "What to do when several run times fell due while none could run: "
            "run once for the `earliest` or the `latest` of them, or run `all`."
        ),
    )
    conflict_policy: ConflictPolicyName = Field(
        default="do_nothing",
        description=(
            "What to do when a schedule with this id exists: `replace` it, "
            "keep it and do nothing, or refuse with a 409 (`exception`)."
        ),
    )


class ScheduleCreatedResponse(BaseModel):
    status: Literal["success"]
    job_id: str


class RunNowRequest(JobTarget):
    pass


class RunNowResponse(BaseModel):
    status: Literal["success"]
    result: Any
    message: str


class ScheduleSummary(BaseModel):
    id: str
    next_fire_time: datetime | None
    last_fire_time: datetime | None = Field(
        description="When the schedule last fired. Null if it never has."
    )
    paused: bool = Field(description="A paused schedule fires no run until it is resumed.")
    trigger: str = Field(description="The trigger as APScheduler prints it.")
    args: list[Any] | None = Field(
        description="Handler id, method name, parameters and job id, in that order."
    )
    misfire_grace_time: float | None = Field(
        description="Seconds a run may start late. Null means no limit."
    )
    coalesce: CoalescePolicyName


class RunQueuedResponse(BaseModel):
    """A run of a schedule's job, handed to the scheduler to start at once."""

    status: Literal["queued"]
    schedule_id: str
    job_id: str = Field(
        description=(
            "The scheduler's id for the job. The run appears in the execution "
            "history under the schedule's id."
        )
    )


class ScheduleListResponse(BaseModel):
    schedules: list[ScheduleSummary]
    count: int


class ScheduleRemovedResponse(BaseModel):
    status: Literal["success"]
    message: str
    schedule_id: str


# --- Executions (runs) --------------------------------------------------------

class ExecutionRecord(BaseModel):
    """One run of a handler method, as the in-memory execution log holds it."""

    job_id: str = Field(
        description="The schedule's id. Every run of one schedule carries the same one."
    )
    handler_id: str
    method_name: str
    started_at: datetime = Field(description="When the server dispatched the run: when it was sent.")
    completed_at: datetime | None = Field(
        description="When the server learned how the run ended."
    )
    duration_ms: float | None
    status: ExecutionStatus = Field(
        description=(
            "`retry` is a request that was not delivered and is being sent "
            "again. `abandoned` is a run the server stopped waiting for; its "
            "handler may still be working on it."
        )
    )
    result: Any
    error: str | None
    attempt_number: int = Field(
        description="Which attempt to deliver the request this is. A delivered request is not sent again."
    )
    max_attempts: int
    params_summary: str | None
    run_id: str | None = Field(
        description=(
            "The run's identity, sent with the request and returned in the "
            "handler's completion report. A scheduled run carries "
            "APScheduler's job id."
        )
    )
    result_summary: str | None = Field(
        description="The result as one line, cut short."
    )
    handler_started_at: datetime | None = Field(
        description=(
            "When the work began by the handler's clock, from its completion "
            "report. Null for a handler that answers with the result."
        )
    )
    handler_ended_at: datetime | None = Field(
        description="When the work ended by the handler's clock."
    )
    reported_late: bool = Field(
        description="The completion report arrived after the server had stopped waiting for it."
    )
    due_at: datetime | None = Field(
        description=(
            "When the run was due: the time its schedule fired for, from "
            "APScheduler. Null for a run started by hand."
        )
    )
    acknowledged_at: datetime | None = Field(
        description=(
            "When the handler's acknowledgement arrived, by the server's "
            "clock. Null until then, and for a handler that answers with the result."
        )
    )


class ExecutionListResponse(BaseModel):
    count: int
    limit: int
    records: list[ExecutionRecord]


class ExecutionErrorsResponse(BaseModel):
    count: int
    limit: int
    errors: list[ExecutionRecord]


class HandlerExecutionStats(BaseModel):
    total: int
    success: int
    error: int


class ExecutionStatsResponse(BaseModel):
    """Counts over the records in memory.

    The last five fields are left out while the log is empty.
    """

    total_executions: int
    success_count: int
    error_count: int
    success_rate: float
    avg_duration_ms: float
    lifetime_executions: int | None = None
    abandoned_count: int | None = None
    by_handler: dict[str, HandlerExecutionStats] | None = None
    buffer_size: int | None = None
    buffer_utilization: float | None = None


class ExecutionsClearedResponse(BaseModel):
    status: Literal["success"]
    message: str
