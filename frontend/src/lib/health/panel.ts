/**
 * The health panel, from what `/api/health` answers. Every value the panel
 * shows is read here from the answer and from nothing else, so a test of
 * this function is a test that the panel says what the API said.
 */

import type { HealthResponse, ScheduleHealth } from '$lib/api/types';
import { formatDateTime, formatRelative } from '$lib/format';
import type { Status } from '$lib/status/tone';
import type { ColumnSpec } from '$lib/table/columns';

export interface Check {
	label: string;
	/** The value as the API gave it: `started`, `ok`, `unreachable`. */
	value: string;
	status: Status;
}

export interface ScheduleOutcomeRow {
	id: string;
	outcome: Status;
	/** The API's word for the last run's state, or null for no run. */
	outcomeValue: string | null;
	runId: string | null;
	lastStarted: Date | null;
	lastCompleted: Date | null;
	error: string;
	next: Date | null;
}

export interface HealthPanel {
	overall: Check;
	scheduler: Check;
	store: Check;
	checkedAt: Date;
	/** Null when the store did not answer and the schedules are not known. */
	schedules: ScheduleOutcomeRow[] | null;
}

const OUTCOMES: Record<string, Status> = {
	success: { label: 'Succeeded', tone: 'success' },
	error: { label: 'Failed', tone: 'error' },
	abandoned: { label: 'Abandoned', tone: 'error' },
	running: { label: 'Running', tone: 'progress' },
	retry: { label: 'Retrying', tone: 'warning' }
};

const NOT_RUN: Status = { label: 'No run logged', tone: 'surface' };

const SCHEDULER: Record<HealthResponse['scheduler'], Status> = {
	started: { label: 'Started', tone: 'success' },
	starting: { label: 'Starting', tone: 'progress' },
	stopping: { label: 'Stopping', tone: 'warning' },
	stopped: { label: 'Stopped', tone: 'error' }
};

function date(value: string | null | undefined): Date | null {
	return value ? new Date(value) : null;
}

export function scheduleOutcome(schedule: ScheduleHealth): ScheduleOutcomeRow {
	const run = schedule.last_run;
	return {
		id: schedule.id,
		outcome: run ? OUTCOMES[run.status] : NOT_RUN,
		outcomeValue: run ? run.status : null,
		runId: run?.run_id ?? null,
		lastStarted: date(run?.started_at),
		lastCompleted: date(run?.completed_at),
		error: run?.error ?? '',
		next: date(schedule.next_fire_time)
	};
}

export function healthPanel(health: HealthResponse): HealthPanel {
	return {
		overall: {
			label: 'Jobs can run',
			value: health.status,
			status: health.status === 'ok' ? { label: 'Yes', tone: 'success' } : { label: 'No', tone: 'error' }
		},
		scheduler: { label: 'Scheduler', value: health.scheduler, status: SCHEDULER[health.scheduler] },
		store: {
			label: 'Data store',
			value: health.store,
			status: health.store === 'ok' ? { label: 'Answering', tone: 'success' } : { label: 'Unreachable', tone: 'error' }
		},
		checkedAt: new Date(health.checked_at),
		schedules: health.schedules ? health.schedules.map(scheduleOutcome) : null
	};
}

/** The schedules table opens sorted by outcome: failures first. */
export const OUTCOME = 'outcome';

const OUTCOME_RANK: Record<string, number> = { error: 0, abandoned: 1, retry: 2, running: 3, success: 4 };

export function outcomeColumns(now: Date, locale?: string): ColumnSpec<ScheduleOutcomeRow>[] {
	return [
		{ id: 'id', header: 'Schedule', value: (row) => row.id, text: (row) => row.id, kind: 'code', nowrap: true },
		{
			id: OUTCOME,
			header: 'Last outcome',
			value: (row) => (row.outcomeValue === null ? 5 : (OUTCOME_RANK[row.outcomeValue] ?? 5)),
			text: (row) => row.outcome.label,
			kind: 'status',
			tone: (row) => row.outcome.tone,
			nowrap: true
		},
		{
			id: 'last',
			header: 'Last run',
			value: (row) => row.lastStarted?.getTime() ?? null,
			text: (row) => (row.lastStarted ? formatDateTime(row.lastStarted, locale) : ''),
			note: (row) => (row.lastStarted ? formatRelative(row.lastStarted, now, locale) : ''),
			nowrap: true
		},
		{
			id: 'next',
			header: 'Next run',
			value: (row) => row.next?.getTime() ?? null,
			text: (row) => (row.next ? formatDateTime(row.next, locale) : 'No further run'),
			note: (row) => (row.next ? formatRelative(row.next, now, locale) : ''),
			nowrap: true
		},
		{ id: 'error', header: 'Error', value: (row) => row.error || null, text: (row) => row.error, kind: 'code' }
	];
}
