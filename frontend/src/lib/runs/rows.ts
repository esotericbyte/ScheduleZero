/**
 * The runs table's rows and columns, from the execution log the API serves.
 */

import type { ExecutionRecord } from '$lib/api/types';
import { formatClockTime, formatDateTime, formatRelative } from '$lib/format';
import type { Status } from '$lib/status/tone';
import type { ColumnSpec } from '$lib/table/columns';

export interface RunRow {
	/** The run's identity, which its handler reports back. */
	id: string;
	outcome: Status;
	/** The schedule the run belongs to, or the id a run by hand was given. */
	schedule: string;
	handler: string;
	method: string;
	due: Date | null;
	sent: Date;
	acknowledged: Date | null;
	finished: Date | null;
	handlerStarted: Date | null;
	handlerEnded: Date | null;
	error: string | null;
	/** "Attempt 2 of 3", when the request was sent more than once. */
	attempt: string;
	late: boolean;
}

export const RUN_OUTCOMES: Record<ExecutionRecord['status'], Status> = {
	running: { label: 'Running', tone: 'progress' },
	retry: { label: 'Retrying', tone: 'warning' },
	success: { label: 'Finished', tone: 'success' },
	error: { label: 'Failed', tone: 'error' },
	abandoned: { label: 'Abandoned', tone: 'error' }
};

function date(value: string | null): Date | null {
	return value ? new Date(value) : null;
}

export function toRow(record: ExecutionRecord): RunRow {
	return {
		id: record.run_id ?? `${record.job_id}@${record.started_at}`,
		outcome: RUN_OUTCOMES[record.status],
		schedule: record.job_id,
		handler: record.handler_id,
		method: record.method_name,
		due: date(record.due_at),
		sent: new Date(record.started_at),
		acknowledged: date(record.acknowledged_at),
		finished: date(record.completed_at),
		handlerStarted: date(record.handler_started_at),
		handlerEnded: date(record.handler_ended_at),
		error: record.error,
		attempt: record.attempt_number > 1 ? `Attempt ${record.attempt_number} of ${record.max_attempts}` : '',
		late: record.reported_late
	};
}

/** The id of the column the table opens sorted by, newest first. */
export const SENT = 'sent';

/** Milliseconds from `from` to `to`, as a note: "+12 ms". */
function after(from: Date | null, to: Date | null): string {
	if (!from || !to) return '';
	return `+${(to.getTime() - from.getTime()).toLocaleString()} ms`;
}

function timeColumn(
	id: string,
	header: string,
	at: (row: RunRow) => Date | null,
	note: (row: RunRow) => string,
	missing: (row: RunRow) => string,
	locale?: string
): ColumnSpec<RunRow> {
	return {
		id,
		header,
		value: (row) => at(row)?.getTime() ?? null,
		text: (row) => {
			const value = at(row);
			return value ? formatClockTime(value, locale) : missing(row);
		},
		note,
		nowrap: true
	};
}

/**
 * The columns. Due is a full date and time, also told against `now`; the
 * times after it are times of day to the millisecond, each noting how long
 * after the time before it came.
 */
export function runColumns(now: Date, locale?: string): ColumnSpec<RunRow>[] {
	return [
		{
			id: 'outcome',
			header: 'Outcome',
			value: (row) => row.outcome.label,
			text: (row) => row.outcome.label,
			note: (row) => (row.late ? 'Reported late' : ''),
			kind: 'status',
			tone: (row) => row.outcome.tone,
			nowrap: true
		},
		{ id: 'schedule', header: 'Schedule', value: (row) => row.schedule, text: (row) => row.schedule, kind: 'code', nowrap: true },
		{ id: 'handler', header: 'Handler', value: (row) => row.handler, text: (row) => row.handler, nowrap: true },
		{ id: 'method', header: 'Method', value: (row) => row.method, text: (row) => row.method, kind: 'code', nowrap: true },
		{
			id: 'due',
			header: 'Due',
			value: (row) => (row.due ?? row.sent).getTime(),
			text: (row) => (row.due ? formatDateTime(row.due, locale) : 'Run by hand'),
			note: (row) => formatRelative(row.due ?? row.sent, now, locale),
			nowrap: true
		},
		timeColumn(SENT, 'Sent', (row) => row.sent, (row) => row.attempt || after(row.due, row.sent), () => '', locale),
		timeColumn('acknowledged', 'Acknowledged', (row) => row.acknowledged, (row) => after(row.sent, row.acknowledged), () => '', locale),
		timeColumn(
			'finished',
			'Finished',
			(row) => row.finished,
			(row) => after(row.sent, row.finished),
			(row) => (row.outcome.tone === 'progress' || row.outcome.tone === 'warning' ? 'Not yet' : ''),
			locale
		),
		timeColumn('handler-start', 'Handler start', (row) => row.handlerStarted, () => '', () => '', locale),
		timeColumn(
			'handler-end',
			'Handler end',
			(row) => row.handlerEnded,
			(row) => after(row.handlerStarted, row.handlerEnded),
			() => '',
			locale
		),
		{ id: 'error', header: 'Error', value: (row) => row.error, text: (row) => row.error ?? '' },
		{ id: 'id', header: 'Run', value: (row) => row.id, text: (row) => row.id, kind: 'code', nowrap: true }
	];
}
