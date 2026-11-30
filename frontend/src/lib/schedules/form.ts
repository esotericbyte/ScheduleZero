/**
 * The add-schedule form: what it holds, and the request it makes.
 *
 * Pure functions. The form component keeps a `ScheduleForm` and calls
 * `buildScheduleRequest` on submit, so everything the form decides about
 * the request (which fields are sent, how a local time becomes an instant,
 * what is refused before the server is asked) is here and tested.
 *
 * The server checks everything again; these checks only spare a round trip
 * and put the message beside the field.
 */

import type { HandlerInfo, ScheduleRequest } from '$lib/api/types';

export type TriggerKind = 'interval' | 'cron' | 'date';
export type CoalesceChoice = ScheduleRequest['coalesce'];
export type ConflictChoice = ScheduleRequest['conflict_policy'];

export const INTERVAL_UNITS = ['weeks', 'days', 'hours', 'minutes', 'seconds'] as const;
export type IntervalUnit = (typeof INTERVAL_UNITS)[number];

export const CRON_FIELDS = ['minute', 'hour', 'day', 'month', 'day_of_week'] as const;
export type CronField = (typeof CRON_FIELDS)[number];

/**
 * What a number input holds. Svelte binds a `type="number"` input to a
 * number, or to null when it is empty; the form starts with text.
 */
export type NumberInput = string | number | null;

/** Everything the form holds, as the inputs hold it. */
export interface ScheduleForm {
	handlerId: string;
	method: string;
	/** Left empty, the server makes an id up. */
	scheduleId: string;
	/** A JSON object. Empty means `{}`. */
	params: string;
	trigger: TriggerKind;
	interval: Record<IntervalUnit, NumberInput>;
	cron: Record<CronField, string> & { timezone: string };
	/** A `datetime-local` value, read in the viewer's time zone. */
	runDate: string;
	/** Optional first run time for an interval or cron trigger, as `datetime-local`. */
	startTime: string;
	/** Seconds; empty means no limit. */
	misfireGrace: NumberInput;
	coalesce: CoalesceChoice;
	conflict: ConflictChoice;
}

/** A field the form can put a message beside. */
export type FormField =
	| 'handlerId'
	| 'method'
	| 'params'
	| 'interval'
	| 'cron'
	| 'runDate'
	| 'startTime'
	| 'misfireGrace';

export type FormErrors = Partial<Record<FormField, string>>;

export type Built = { ok: true; request: ScheduleRequest } | { ok: false; errors: FormErrors };

/**
 * A fresh form. The settings are chosen here, not left to the server: a
 * duplicate id is refused rather than quietly ignored, a late run is not
 * dropped, and runs missed together are run once.
 */
export function emptyForm(): ScheduleForm {
	return {
		handlerId: '',
		method: '',
		scheduleId: '',
		params: '{}',
		trigger: 'interval',
		interval: { weeks: '', days: '', hours: '1', minutes: '', seconds: '' },
		cron: { minute: '0', hour: '*', day: '', month: '', day_of_week: '', timezone: '' },
		runDate: '',
		startTime: '',
		misfireGrace: '',
		coalesce: 'latest',
		conflict: 'exception'
	};
}

/** The methods to offer for the chosen handler; none until one is chosen. */
export function methodsOf(handlers: HandlerInfo[], handlerId: string): string[] {
	return handlers.find((handler) => handler.id === handlerId)?.methods ?? [];
}

/**
 * The form after a handler is chosen: its method is kept if the new
 * handler has it too, and otherwise cleared, or set when there is only one.
 */
export function chooseHandler(form: ScheduleForm, handlers: HandlerInfo[], handlerId: string): ScheduleForm {
	const methods = methodsOf(handlers, handlerId);
	const method = methods.includes(form.method) ? form.method : methods.length === 1 ? methods[0] : '';
	return { ...form, handlerId, method };
}

/** A `datetime-local` value as an instant, or null if it is not one. */
export function localToIso(value: string): string | null {
	if (value.trim() === '') return null;
	const date = new Date(value);
	return Number.isNaN(date.getTime()) ? null : date.toISOString();
}

function asText(input: NumberInput): string {
	return input === null ? '' : String(input).trim();
}

/** A number of 0 or more; undefined for an empty input, null for anything else. */
function nonNegative(input: NumberInput): number | null | undefined {
	const text = asText(input);
	if (text === '') return undefined;
	const value = Number(text);
	return Number.isFinite(value) && value >= 0 ? value : null;
}

function parseParams(text: string): Record<string, unknown> | null {
	if (text.trim() === '') return {};
	try {
		const value: unknown = JSON.parse(text);
		return value !== null && typeof value === 'object' && !Array.isArray(value)
			? (value as Record<string, unknown>)
			: null;
	} catch {
		return null;
	}
}

type Trigger = ScheduleRequest['trigger'];

function intervalTrigger(form: ScheduleForm, errors: FormErrors, start: string | null): Trigger | null {
	const amounts = { weeks: 0, days: 0, hours: 0, minutes: 0, seconds: 0 };
	for (const unit of INTERVAL_UNITS) {
		const value = nonNegative(form.interval[unit]);
		if (value === null) {
			errors.interval = `${unit[0].toUpperCase()}${unit.slice(1)} must be a number, 0 or more.`;
			return null;
		}
		amounts[unit] = value ?? 0;
	}
	if (Object.values(amounts).every((value) => value === 0)) {
		errors.interval = 'Give an interval longer than zero.';
		return null;
	}
	return { type: 'interval', ...amounts, microseconds: 0, ...(start ? { start_time: start } : {}) };
}

function cronTrigger(form: ScheduleForm, errors: FormErrors, start: string | null): Trigger | null {
	const fields: Partial<Record<CronField, string>> = {};
	for (const name of CRON_FIELDS) {
		const value = form.cron[name].trim();
		if (value !== '') fields[name] = value;
	}
	if (Object.keys(fields).length === 0) {
		errors.cron = 'Give at least one field.';
		return null;
	}
	const timezone = form.cron.timezone.trim();
	return {
		type: 'cron',
		...fields,
		...(timezone ? { timezone } : {}),
		...(start ? { start_time: start } : {})
	};
}

function dateTrigger(form: ScheduleForm, errors: FormErrors): Trigger | null {
	const runDate = localToIso(form.runDate);
	if (runDate === null) {
		errors.runDate = 'Give the date and time to run at.';
		return null;
	}
	return { type: 'date', run_date: runDate };
}

/** The request the form makes, or the messages that stop it being sent. */
export function buildScheduleRequest(form: ScheduleForm): Built {
	const errors: FormErrors = {};

	if (form.handlerId === '') errors.handlerId = 'Choose a handler.';
	if (form.method === '') errors.method = 'Choose a method.';

	const params = parseParams(form.params);
	if (params === null) errors.params = 'Give the parameters as a JSON object, such as {"n": 1}.';

	let start: string | null = null;
	if (form.trigger !== 'date' && form.startTime.trim() !== '') {
		start = localToIso(form.startTime);
		if (start === null) errors.startTime = 'Give a valid date and time, or leave it empty.';
	}

	const trigger =
		form.trigger === 'interval'
			? intervalTrigger(form, errors, start)
			: form.trigger === 'cron'
				? cronTrigger(form, errors, start)
				: dateTrigger(form, errors);

	let misfire: number | null = null;
	if (asText(form.misfireGrace) !== '') {
		const value = Number(asText(form.misfireGrace));
		if (Number.isFinite(value) && value > 0) misfire = value;
		else errors.misfireGrace = 'Give a number of seconds above 0, or leave it empty for no limit.';
	}

	if (Object.keys(errors).length > 0 || trigger === null || params === null) return { ok: false, errors };

	const scheduleId = form.scheduleId.trim();
	return {
		ok: true,
		request: {
			handler_id: form.handlerId,
			job_method: form.method,
			job_params: params,
			trigger,
			...(scheduleId ? { job_id: scheduleId } : {}),
			misfire_grace_time: misfire,
			coalesce: form.coalesce,
			conflict_policy: form.conflict
		}
	};
}
