/**
 * The jobs table's rows and columns, from what the API lists.
 */

import type { JobInfo } from '$lib/api/types';
import { formatDateTime, formatRelative } from '$lib/format';
import type { Status } from '$lib/status/tone';
import type { ColumnSpec } from '$lib/table/columns';

export interface JobRow {
	/** The job's id, which is also its run identity. */
	id: string;
	state: Status;
	/** The schedule that fired the job, or whose job was run by hand. */
	schedule: string | null;
	byHand: boolean;
	handler: string | null;
	method: string | null;
	due: Date | null;
	dispatched: Date | null;
	/** "Attempt 2 of 3", once dispatched. */
	attempt: string;
	inFlight: boolean;
}

export const JOB_STATES: Record<JobInfo['state'], Status> = {
	pending: { label: 'Pending', tone: 'surface' },
	acquired: { label: 'Acquired', tone: 'progress' },
	running: { label: 'Running', tone: 'progress' },
	retry: { label: 'Retrying', tone: 'warning' },
	success: { label: 'Succeeded', tone: 'success' },
	error: { label: 'Failed', tone: 'error' },
	abandoned: { label: 'Abandoned', tone: 'error' }
};

function attemptText(job: JobInfo): string {
	if (job.attempt_number === null) return '';
	return job.max_attempts !== null ? `Attempt ${job.attempt_number} of ${job.max_attempts}` : `Attempt ${job.attempt_number}`;
}

export function toRow(job: JobInfo): JobRow {
	return {
		id: job.id,
		state: JOB_STATES[job.state],
		schedule: job.schedule_id ?? job.manual_run_of,
		byHand: job.manual_run_of !== null,
		handler: job.handler_id,
		method: job.method_name,
		due: job.scheduled_fire_time ? new Date(job.scheduled_fire_time) : null,
		dispatched: job.dispatched_at ? new Date(job.dispatched_at) : null,
		attempt: attemptText(job),
		inFlight: job.in_flight
	};
}

/** The id of the column the table opens sorted by: the longest due first. */
export const DUE = 'due';

function when(date: Date | null, now: Date, locale?: string): { text: string; note: string } {
	return date ? { text: formatDateTime(date, locale), note: formatRelative(date, now, locale) } : { text: '', note: '' };
}

/** The columns, with times told against `now`. */
export function jobColumns(now: Date, locale?: string): ColumnSpec<JobRow>[] {
	return [
		{ id: 'id', header: 'Run', value: (row) => row.id, text: (row) => row.id, kind: 'code', nowrap: true },
		{ id: 'state', header: 'State', value: (row) => row.state.label, text: (row) => row.state.label, kind: 'status', tone: (row) => row.state.tone, nowrap: true },
		{
			id: 'schedule',
			header: 'Schedule',
			value: (row) => row.schedule,
			text: (row) => row.schedule ?? 'None',
			note: (row) => (row.byHand ? 'Run by hand' : ''),
			kind: 'code',
			nowrap: true
		},
		{ id: 'handler', header: 'Handler', value: (row) => row.handler, text: (row) => row.handler ?? '', nowrap: true },
		{ id: 'method', header: 'Method', value: (row) => row.method, text: (row) => row.method ?? '', kind: 'code', nowrap: true },
		{
			id: DUE,
			header: 'Due',
			value: (row) => row.due?.getTime() ?? null,
			text: (row) => when(row.due, now, locale).text,
			note: (row) => when(row.due, now, locale).note,
			nowrap: true
		},
		{
			id: 'dispatched',
			header: 'Dispatched',
			value: (row) => row.dispatched?.getTime() ?? null,
			text: (row) => (row.dispatched ? formatDateTime(row.dispatched, locale) : 'Not yet'),
			note: (row) => row.attempt,
			nowrap: true
		}
	];
}
