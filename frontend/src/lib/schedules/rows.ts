/**
 * The schedules table's rows and columns, from what the API lists.
 */

import type { ScheduleSummary } from '$lib/api/types';
import { formatDateTime, formatRelative } from '$lib/format';
import type { ColumnSpec } from '$lib/table/columns';

export interface ScheduleRow {
	id: string;
	/** The handler the schedule's job calls, when its arguments name one. */
	handler: string | null;
	method: string | null;
	/** The parameters the method is called with, as JSON; empty for none. */
	params: string;
	/** The trigger as APScheduler prints it. */
	trigger: string;
	/** When the schedule fires next; null when it will not fire again. */
	next: Date | null;
	/** A paused schedule fires nothing until it is resumed. */
	paused: boolean;
}

function textOrNull(value: unknown): string | null {
	return typeof value === 'string' && value !== '' ? value : null;
}

function paramsText(value: unknown): string {
	if (value === null || value === undefined) return '';
	if (typeof value === 'object' && Object.keys(value).length === 0) return '';
	return JSON.stringify(value);
}

/**
 * One row. A schedule's arguments are the job executor's, in its order:
 * handler id, method name, parameters, job id. A schedule put in the store
 * by other means may carry others, so each is read only if it is there.
 */
export function toRow(schedule: ScheduleSummary): ScheduleRow {
	const [handler, method, params] = schedule.args ?? [];
	return {
		id: schedule.id,
		handler: textOrNull(handler),
		method: textOrNull(method),
		params: paramsText(params),
		trigger: schedule.trigger,
		next: schedule.next_fire_time ? new Date(schedule.next_fire_time) : null,
		paused: schedule.paused
	};
}

/** The id of the column that says whether a schedule is paused. */
export const STATE = 'state';

/** The id of the column the table opens sorted by: the soonest run first. */
export const NEXT_RUN = 'next';

/** The columns, with "next run" told against `now`. */
export function scheduleColumns(now: Date, locale?: string): ColumnSpec<ScheduleRow>[] {
	return [
		{ id: 'id', header: 'Schedule', value: (row) => row.id, text: (row) => row.id, kind: 'code', nowrap: true },
		{
			id: STATE,
			header: 'State',
			value: (row) => (row.paused ? 'paused' : 'active'),
			text: (row) => (row.paused ? 'Paused' : 'Active'),
			kind: 'status',
			tone: (row) => (row.paused ? 'warning' : 'success'),
			nowrap: true
		},
		{ id: 'handler', header: 'Handler', value: (row) => row.handler, text: (row) => row.handler ?? '', nowrap: true },
		{ id: 'method', header: 'Method', value: (row) => row.method, text: (row) => row.method ?? '', kind: 'code', nowrap: true },
		{
			id: NEXT_RUN,
			header: 'Next run',
			value: (row) => row.next?.getTime() ?? null,
			text: (row) => (row.next ? formatDateTime(row.next, locale) : 'No further run'),
			note: (row) => (row.next ? (row.paused ? 'not while paused' : formatRelative(row.next, now, locale)) : ''),
			nowrap: true
		},
		{ id: 'trigger', header: 'Trigger', value: (row) => row.trigger, text: (row) => row.trigger, kind: 'code' },
		{ id: 'params', header: 'Parameters', value: (row) => row.params || null, text: (row) => row.params, kind: 'code' }
	];
}
