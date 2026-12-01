/**
 * GENERATED: do not edit.
 *
 * `npm run gen:api`, from `openapi.json` at the repository root, which
 * `schedulezero openapi-export` writes from the Pydantic models.
 */
export interface paths {
    "/about.json": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * About Document
         * @description The server's name, version and commit, and its libraries as installed.
         */
        get: operations["about_document_about_json_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/config": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Server Config
         * @description The instance's configuration file, as loaded.
         */
        get: operations["server_config_api_config_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/executions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Execution History
         * @description Recent executions, newest first.
         */
        get: operations["execution_history_api_executions_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/executions/clear": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Clear Executions
         * @description Forget every record in memory.
         */
        post: operations["clear_executions_api_executions_clear_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/executions/errors": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Execution Errors
         * @description Recent executions that ended in an error, newest first.
         */
        get: operations["execution_errors_api_executions_errors_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/executions/stats": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Execution Stats
         * @description Counts, rates and the average duration over the records in memory.
         */
        get: operations["execution_stats_api_executions_stats_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/handlers": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Handlers
         * @description Every registered handler, with whether it answers a ping right now.
         */
        get: operations["list_handlers_api_handlers_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/health": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Health
         * @description Say whether jobs can run, and how each schedule's last run went.
         *
         *     Jobs can run when the scheduler is started and its store answers.
         */
        get: operations["health_api_health_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/jobs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Jobs
         * @description Every job in the store: the runs that are due or under way.
         *
         *     A job's id is the run identity of its dispatch, so its state comes from
         *     the execution log's record of that run. A run of a schedule started by
         *     hand is a scheduler job and is listed; a call through ``/api/run_now``
         *     is not, and only the execution log has it.
         */
        get: operations["list_jobs_api_jobs_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/run_now": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Run Now
         * @description Call a handler method at once and answer with what it returned.
         */
        post: operations["run_now_api_run_now_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/schedule": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Schedule Job
         * @description Schedule a handler method on a date, interval or cron trigger.
         */
        post: operations["schedule_job_api_schedule_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/schedules": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Schedules
         * @description Every schedule in the store.
         */
        get: operations["list_schedules_api_schedules_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/schedules/{schedule_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /**
         * Remove Schedule
         * @description Remove a schedule by its id.
         */
        delete: operations["remove_schedule_api_schedules__schedule_id__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/schedules/{schedule_id}/pause": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Pause Schedule
         * @description Stop a schedule firing until it is resumed. Pausing a paused schedule changes nothing.
         */
        post: operations["pause_schedule_api_schedules__schedule_id__pause_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/schedules/{schedule_id}/resume": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Resume Schedule
         * @description Let a paused schedule fire again, from now on.
         *
         *     A run time that passed while the schedule was paused is not made up:
         *     the schedule's next run is its first run time from now.
         */
        post: operations["resume_schedule_api_schedules__schedule_id__resume_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/schedules/{schedule_id}/run": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Run Schedule Now
         * @description Run a schedule's job once, now, as a scheduler job like any other.
         *
         *     The job is handed to the scheduler and the request does not wait for
         *     it. The schedule's own run times are unchanged, and a paused schedule
         *     can be run this way.
         */
        post: operations["run_schedule_now_api_schedules__schedule_id__run_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        /**
         * AboutDocument
         * @description The application document an instance is configured with. ScheduleZero has none.
         */
        AboutDocument: {
            /** Name */
            name: string;
            /** Ref */
            ref: string;
            /** Version */
            version?: string | null;
        };
        /**
         * AboutLibrary
         * @description A library the distribution requires, at its installed version.
         */
        AboutLibrary: {
            /**
             * Libraries
             * @description What this library requires in turn; empty at one level.
             */
            libraries?: components["schemas"]["AboutLibrary"][];
            /** Name */
            name: string;
            /** Version */
            version: string;
        };
        /**
         * AboutOut
         * @description What the server reports about the code it is running.
         */
        AboutOut: {
            /**
             * Commit
             * @description The commit the code runs from, in a source checkout; otherwise null.
             */
            commit: string | null;
            document?: components["schemas"]["AboutDocument"] | null;
            /**
             * Id
             * @description The app's id; machine-readable.
             */
            id: string;
            /**
             * Libraries
             * @description The distribution's direct requirements, as installed.
             */
            libraries?: components["schemas"]["AboutLibrary"][];
            /**
             * Name
             * @description The app's name, display text.
             */
            name: string;
            /**
             * Version
             * @description The installed distribution's version.
             */
            version: string;
        };
        /**
         * CronTriggerSpec
         * @description Run when the current time matches every given field.
         *
         *     Each field takes an integer or an APScheduler cron expression such as
         *     ``"*\/15"`` or ``"mon-fri"``.
         */
        CronTriggerSpec: {
            /** Day */
            day?: number | string | null;
            /** Day Of Week */
            day_of_week?: number | string | null;
            /**
             * End Time
             * @description No run is scheduled after this time.
             */
            end_time?: string | null;
            /** Hour */
            hour?: number | string | null;
            /** Minute */
            minute?: number | string | null;
            /** Month */
            month?: number | string | null;
            /** Second */
            second?: number | string | null;
            /**
             * Start Time
             * @description Earliest run time. Defaults to now.
             */
            start_time?: string | null;
            /**
             * Timezone
             * @description IANA time zone name the fields are read in, such as `UTC`. Defaults to the server's local time zone.
             */
            timezone?: string | null;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            type: "cron";
            /** Week */
            week?: number | string | null;
            /** Year */
            year?: number | string | null;
        };
        /**
         * DateTriggerSpec
         * @description Run once, at ``run_date``.
         */
        DateTriggerSpec: {
            /**
             * Run Date
             * Format: date-time
             * @description When to run: an ISO 8601 date-time, or a Unix timestamp in seconds, which is read as UTC. An ISO value without an offset is read in the server's local time zone.
             */
            run_date: string;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            type: "date";
        };
        /**
         * ErrorResponse
         * @description What a refused request answers with, other than a validation error.
         */
        ErrorResponse: {
            /** Detail */
            detail: string;
        };
        /** ExecutionErrorsResponse */
        ExecutionErrorsResponse: {
            /** Count */
            count: number;
            /** Errors */
            errors: components["schemas"]["ExecutionRecord"][];
            /** Limit */
            limit: number;
        };
        /** ExecutionListResponse */
        ExecutionListResponse: {
            /** Count */
            count: number;
            /** Limit */
            limit: number;
            /** Records */
            records: components["schemas"]["ExecutionRecord"][];
        };
        /**
         * ExecutionRecord
         * @description One run of a handler method, as the in-memory execution log holds it.
         */
        ExecutionRecord: {
            /**
             * Acknowledged At
             * @description When the handler's acknowledgement arrived, by the server's clock. Null until then, and for a handler that answers with the result.
             */
            acknowledged_at: string | null;
            /**
             * Attempt Number
             * @description Which attempt to deliver the request this is. A delivered request is not sent again.
             */
            attempt_number: number;
            /**
             * Completed At
             * @description When the server learned how the run ended.
             */
            completed_at: string | null;
            /**
             * Due At
             * @description When the run was due: the time its schedule fired for, from APScheduler. Null for a run started by hand.
             */
            due_at: string | null;
            /** Duration Ms */
            duration_ms: number | null;
            /** Error */
            error: string | null;
            /**
             * Handler Ended At
             * @description When the work ended by the handler's clock.
             */
            handler_ended_at: string | null;
            /** Handler Id */
            handler_id: string;
            /**
             * Handler Started At
             * @description When the work began by the handler's clock, from its completion report. Null for a handler that answers with the result.
             */
            handler_started_at: string | null;
            /**
             * Job Id
             * @description The schedule's id. Every run of one schedule carries the same one.
             */
            job_id: string;
            /** Max Attempts */
            max_attempts: number;
            /** Method Name */
            method_name: string;
            /** Params Summary */
            params_summary: string | null;
            /**
             * Reported Late
             * @description The completion report arrived after the server had stopped waiting for it.
             */
            reported_late: boolean;
            /** Result */
            result: unknown;
            /**
             * Result Summary
             * @description The result as one line, cut short.
             */
            result_summary: string | null;
            /**
             * Run Id
             * @description The run's identity, sent with the request and returned in the handler's completion report. A scheduled run carries APScheduler's job id.
             */
            run_id: string | null;
            /**
             * Started At
             * Format: date-time
             * @description When the server dispatched the run: when it was sent.
             */
            started_at: string;
            /**
             * Status
             * @description `retry` is a request that was not delivered and is being sent again. `abandoned` is a run the server stopped waiting for; its handler may still be working on it.
             * @enum {string}
             */
            status: "running" | "success" | "error" | "retry" | "abandoned";
        };
        /**
         * ExecutionStatsResponse
         * @description Counts over the records in memory.
         *
         *     The last five fields are left out while the log is empty.
         */
        ExecutionStatsResponse: {
            /** Abandoned Count */
            abandoned_count?: number | null;
            /** Avg Duration Ms */
            avg_duration_ms: number;
            /** Buffer Size */
            buffer_size?: number | null;
            /** Buffer Utilization */
            buffer_utilization?: number | null;
            /** By Handler */
            by_handler?: {
                [key: string]: components["schemas"]["HandlerExecutionStats"];
            } | null;
            /** Error Count */
            error_count: number;
            /** Lifetime Executions */
            lifetime_executions?: number | null;
            /** Success Count */
            success_count: number;
            /** Success Rate */
            success_rate: number;
            /** Total Executions */
            total_executions: number;
        };
        /** ExecutionsClearedResponse */
        ExecutionsClearedResponse: {
            /** Message */
            message: string;
            /**
             * Status
             * @constant
             */
            status: "success";
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /** HandlerExecutionStats */
        HandlerExecutionStats: {
            /** Error */
            error: number;
            /** Success */
            success: number;
            /** Total */
            total: number;
        };
        /** HandlerInfo */
        HandlerInfo: {
            /** Address */
            address: string | null;
            /** Id */
            id: string;
            /** Methods */
            methods: string[];
            /**
             * Protocol
             * @description What the handler said of itself when it registered: 2 acknowledges a job and reports its completion, 1 answers with the result.
             */
            protocol: number;
            /**
             * Runs In Flight
             * @description Runs sent to this handler that the server is still waiting on.
             */
            runs_in_flight: number;
            /**
             * Status
             * @description `Connected`: the handler answered a ping just now. `Busy`: it did not answer, and the server is waiting on a run it sent there; a handler that answers with the result serves one request at a time, so it cannot answer a ping while it works. `Disconnected`: it did not answer, and nothing is waited on there.
             * @enum {string}
             */
            status: "Connected" | "Busy" | "Disconnected";
        };
        /** HandlerListResponse */
        HandlerListResponse: {
            /**
             * Checked At
             * Format: date-time
             * @description When the handlers were pinged.
             */
            checked_at: string;
            /** Handlers */
            handlers: components["schemas"]["HandlerInfo"][];
        };
        /**
         * HealthResponse
         * @description What ``/api/health`` answers, with 200 when ``status`` is ``ok`` and 503 otherwise.
         */
        HealthResponse: {
            /**
             * Checked At
             * Format: date-time
             * @description When the server made these checks.
             */
            checked_at: string;
            /**
             * Scheduler
             * @description The scheduler's run state. Only `started` is healthy.
             * @enum {string}
             */
            scheduler: "starting" | "started" | "stopping" | "stopped";
            /**
             * Schedules
             * @description Every schedule in the store with its last outcome, from the in-memory execution log. Null when the store did not answer.
             */
            schedules: components["schemas"]["ScheduleHealth"][] | null;
            /** Service */
            service: string;
            /**
             * Status
             * @enum {string}
             */
            status: "ok" | "unavailable";
            /**
             * Store
             * @description Whether the scheduler's data store answered a query just now.
             * @enum {string}
             */
            store: "ok" | "unreachable";
        };
        /**
         * IntervalTriggerSpec
         * @description Run repeatedly, the given time apart. The total must be positive.
         */
        IntervalTriggerSpec: {
            /**
             * Days
             * @default 0
             */
            days: number;
            /**
             * End Time
             * @description No run is scheduled after this time.
             */
            end_time?: string | null;
            /**
             * Hours
             * @default 0
             */
            hours: number;
            /**
             * Microseconds
             * @default 0
             */
            microseconds: number;
            /**
             * Minutes
             * @default 0
             */
            minutes: number;
            /**
             * Seconds
             * @default 0
             */
            seconds: number;
            /**
             * Start Time
             * @description First run time. Defaults to now.
             */
            start_time?: string | null;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            type: "interval";
            /**
             * Weeks
             * @default 0
             */
            weeks: number;
        };
        /**
         * JobInfo
         * @description A job in the scheduler's store: one run of a schedule, due or under way.
         */
        JobInfo: {
            /**
             * Acquired By
             * @description The scheduler that has taken the job to run, if one has.
             */
            acquired_by: string | null;
            /** Acquired Until */
            acquired_until: string | null;
            /**
             * Attempt Number
             * @description Which delivery attempt is under way, once the job is dispatched.
             */
            attempt_number: number | null;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Dispatched At
             * @description When the server dispatched the run.
             */
            dispatched_at: string | null;
            /**
             * Handler Id
             * @description The handler the job calls, when its arguments name one.
             */
            handler_id: string | null;
            /**
             * Id
             * @description APScheduler's job id. It is also the run identity the server sends the handler and the handler returns in its completion report.
             */
            id: string;
            /**
             * In Flight
             * @description The server's dispatch is waiting on this run: delivering it, or waiting for the handler to say how it ended.
             */
            in_flight: boolean;
            /**
             * Manual Run Of
             * @description For a run started with `POST /api/schedules/{schedule_id}/run`, the schedule whose job it runs.
             */
            manual_run_of: string | null;
            /** Max Attempts */
            max_attempts: number | null;
            /** Method Name */
            method_name: string | null;
            /**
             * Schedule Id
             * @description The schedule that fired the job. Null for a run started by hand.
             */
            schedule_id: string | null;
            /** Scheduled Fire Time */
            scheduled_fire_time: string | null;
            /**
             * State
             * @description `pending`: no scheduler has taken the job yet. `acquired`: a scheduler has taken it and the server has not dispatched it. `running`: dispatched, and the server is waiting on the handler. `retry`: a delivery failed and the request is being sent again. The last three are a run that has ended and whose job is about to leave the store.
             * @enum {string}
             */
            state: "pending" | "acquired" | "running" | "retry" | "success" | "error" | "abandoned";
            /** Task Id */
            task_id: string;
        };
        /** JobListResponse */
        JobListResponse: {
            /** Count */
            count: number;
            /** Jobs */
            jobs: components["schemas"]["JobInfo"][];
        };
        /** RunNowRequest */
        RunNowRequest: {
            /** Handler Id */
            handler_id: string;
            /** Job Method */
            job_method: string;
            /** Job Params */
            job_params: {
                [key: string]: unknown;
            };
        };
        /** RunNowResponse */
        RunNowResponse: {
            /** Message */
            message: string;
            /** Result */
            result: unknown;
            /**
             * Status
             * @constant
             */
            status: "success";
        };
        /**
         * RunQueuedResponse
         * @description A run of a schedule's job, handed to the scheduler to start at once.
         */
        RunQueuedResponse: {
            /**
             * Job Id
             * @description The scheduler's id for the job. The run appears in the execution history under the schedule's id.
             */
            job_id: string;
            /** Schedule Id */
            schedule_id: string;
            /**
             * Status
             * @constant
             */
            status: "queued";
        };
        /** ScheduleCreatedResponse */
        ScheduleCreatedResponse: {
            /** Job Id */
            job_id: string;
            /**
             * Status
             * @constant
             */
            status: "success";
        };
        /**
         * ScheduleHealth
         * @description One schedule, and how its last run went.
         */
        ScheduleHealth: {
            /** Id */
            id: string;
            /** @description Null when the execution log holds no run of this schedule: it has not run since the server started, or its runs have been pushed out of the log, or the log was cleared. */
            last_run: components["schemas"]["ScheduleLastRun"] | null;
            /** Next Fire Time */
            next_fire_time: string | null;
        };
        /**
         * ScheduleLastRun
         * @description The newest run of a schedule that the execution log still holds.
         */
        ScheduleLastRun: {
            /** Completed At */
            completed_at: string | null;
            /** Error */
            error: string | null;
            /** Run Id */
            run_id: string | null;
            /**
             * Started At
             * Format: date-time
             * @description When the server dispatched the run.
             */
            started_at: string;
            /**
             * Status
             * @description `running` and `retry` are a run still in flight; the others are how it ended.
             * @enum {string}
             */
            status: "running" | "success" | "error" | "retry" | "abandoned";
        };
        /** ScheduleListResponse */
        ScheduleListResponse: {
            /** Count */
            count: number;
            /** Schedules */
            schedules: components["schemas"]["ScheduleSummary"][];
        };
        /** ScheduleRemovedResponse */
        ScheduleRemovedResponse: {
            /** Message */
            message: string;
            /** Schedule Id */
            schedule_id: string;
            /**
             * Status
             * @constant
             */
            status: "success";
        };
        /**
         * ScheduleRequest
         * @description A schedule to add.
         *
         *     The last three fields are always handed to APScheduler as given, so a
         *     schedule never takes a setting from a default nobody chose. Left out,
         *     each is what APScheduler's own default came to for this server before
         *     the fields existed.
         */
        ScheduleRequest: {
            /**
             * Coalesce
             * @description What to do when several run times fell due while none could run: run once for the `earliest` or the `latest` of them, or run `all`.
             * @default latest
             * @enum {string}
             */
            coalesce: "earliest" | "latest" | "all";
            /**
             * Conflict Policy
             * @description What to do when a schedule with this id exists: `replace` it, keep it and do nothing, or refuse with a 409 (`exception`).
             * @default do_nothing
             * @enum {string}
             */
            conflict_policy: "replace" | "do_nothing" | "exception";
            /** Handler Id */
            handler_id: string;
            /**
             * Job Id
             * @description The schedule's id. Left out or empty, one is generated from the handler, the method and the time.
             */
            job_id?: string | null;
            /** Job Method */
            job_method: string;
            /** Job Params */
            job_params: {
                [key: string]: unknown;
            };
            /**
             * Misfire Grace Time
             * @description How many seconds late a run may still start, after the server was down or busy at its time. A run later than that is skipped. Null means no limit.
             */
            misfire_grace_time?: number | null;
            /** Trigger */
            trigger: components["schemas"]["DateTriggerSpec"] | components["schemas"]["IntervalTriggerSpec"] | components["schemas"]["CronTriggerSpec"];
        };
        /** ScheduleSummary */
        ScheduleSummary: {
            /**
             * Args
             * @description Handler id, method name, parameters and job id, in that order.
             */
            args: unknown[] | null;
            /**
             * Coalesce
             * @enum {string}
             */
            coalesce: "earliest" | "latest" | "all";
            /** Id */
            id: string;
            /**
             * Last Fire Time
             * @description When the schedule last fired. Null if it never has.
             */
            last_fire_time: string | null;
            /**
             * Misfire Grace Time
             * @description Seconds a run may start late. Null means no limit.
             */
            misfire_grace_time: number | null;
            /** Next Fire Time */
            next_fire_time: string | null;
            /**
             * Paused
             * @description A paused schedule fires no run until it is resumed.
             */
            paused: boolean;
            /**
             * Trigger
             * @description The trigger as APScheduler prints it.
             */
            trigger: string;
        };
        /** ValidationError */
        ValidationError: {
            /** Context */
            ctx?: Record<string, never>;
            /** Input */
            input?: unknown;
            /** Location */
            loc: (string | number)[];
            /** Message */
            msg: string;
            /** Error Type */
            type: string;
        };
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type $defs = Record<string, never>;
export interface operations {
    about_document_about_json_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AboutOut"];
                };
            };
        };
    };
    server_config_api_config_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
        };
    };
    execution_history_api_executions_get: {
        parameters: {
            query?: {
                /** @description Most records to return; capped at 1000. */
                limit?: number;
                /** @description Only this handler's records. */
                handler_id?: string | null;
                /** @description Only this job's records. Ignored when handler_id is given. */
                job_id?: string | null;
                /** @description Only records in this state, among those the limit kept. */
                status?: ("running" | "success" | "error" | "retry" | "abandoned") | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ExecutionListResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    clear_executions_api_executions_clear_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ExecutionsClearedResponse"];
                };
            };
        };
    };
    execution_errors_api_executions_errors_get: {
        parameters: {
            query?: {
                /** @description Most errors to return; capped at 500. */
                limit?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ExecutionErrorsResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    execution_stats_api_executions_stats_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ExecutionStatsResponse"];
                };
            };
        };
    };
    list_handlers_api_handlers_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HandlerListResponse"];
                };
            };
        };
    };
    health_api_health_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HealthResponse"];
                };
            };
            /** @description The scheduler is not started, or its data store does not answer. */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HealthResponse"];
                };
            };
        };
    };
    list_jobs_api_jobs_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["JobListResponse"];
                };
            };
        };
    };
    run_now_api_run_now_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RunNowRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RunNowResponse"];
                };
            };
            /** @description The handler does not expose the method. */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description The handler is not registered. */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
            /** @description The handler failed or did not answer. */
            500: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    schedule_job_api_schedule_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ScheduleRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ScheduleCreatedResponse"];
                };
            };
            /** @description The handler does not expose the method. */
            400: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description The handler is not registered. */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description A schedule has this id and `conflict_policy` is `exception`. */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
            /** @description The job executor task is not configured. */
            500: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_schedules_api_schedules_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ScheduleListResponse"];
                };
            };
        };
    };
    remove_schedule_api_schedules__schedule_id__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                schedule_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ScheduleRemovedResponse"];
                };
            };
            /** @description No schedule has this id. */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    pause_schedule_api_schedules__schedule_id__pause_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                schedule_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ScheduleSummary"];
                };
            };
            /** @description No schedule has this id. */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    resume_schedule_api_schedules__schedule_id__resume_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                schedule_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ScheduleSummary"];
                };
            };
            /** @description No schedule has this id. */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    run_schedule_now_api_schedules__schedule_id__run_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                schedule_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RunQueuedResponse"];
                };
            };
            /** @description No schedule has this id. */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
}
