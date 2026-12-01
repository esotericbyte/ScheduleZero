/**
 * The API, fetched.
 *
 * Every URL is built here, from SvelteKit's `base`, so a build mounted under
 * a prefix asks the API under the same prefix. The shell's own `ApiClient`
 * is not used because it takes its prefix from a hosting platform's request
 * context, which a ScheduleZero on loopback does not have. Its error type
 * is: a refused request throws the shell's `FetchError`.
 */

import { base } from '$app/paths';
import { FetchError, describeError, type ApiErrorPayload, type Read } from 'app-shell';

import { describeValidation } from './errors';

import type {
	ExecutionListResponse,
	HandlerListResponse,
	HealthResponse,
	JobListResponse,
	RunQueuedResponse,
	ScheduleCreatedResponse,
	ScheduleListResponse,
	ScheduleRemovedResponse,
	ScheduleRequest,
	ScheduleSummary
} from './types';

async function errorPayload(response: Response): Promise<ApiErrorPayload> {
	try {
		const body: unknown = await response.json();
		if (body !== null && typeof body === 'object') {
			const detail = (body as { detail?: unknown }).detail;
			// FastAPI's `detail` is text, or for a validation error a list.
			if (typeof detail === 'string') return { detail };
			if (Array.isArray(detail)) return { detail: describeValidation(detail) };
		}
	} catch {
		// Not JSON: the status says what there is to say.
	}
	return {};
}

/**
 * `answers` are statuses besides 2xx whose body is the answer and not an
 * error: the health check answers 503 with the same shape as 200.
 */
async function requestJson<T>(
	path: string,
	fetchFn: typeof fetch,
	init: RequestInit = {},
	answers: number[] = []
): Promise<T> {
	const headers: Record<string, string> = { accept: 'application/json' };
	if (init.body !== undefined) headers['content-type'] = 'application/json';
	const response = await fetchFn(`${base}/api${path}`, { ...init, headers });
	if (!response.ok && !answers.includes(response.status)) {
		throw new FetchError(response.status, await errorPayload(response));
	}
	return (await response.json()) as T;
}

function getJson<T>(path: string, fetchFn: typeof fetch): Promise<T> {
	return requestJson<T>(path, fetchFn);
}

/** What was read, or why it was not: a failure is a reason, never a throw. */
async function read<T>(request: () => Promise<T>): Promise<Read<T>> {
	try {
		return { ok: true, value: await request() };
	} catch (err) {
		// `fetch` itself rejects only when no answer came at all.
		const unreachable = err instanceof TypeError;
		return { ok: false, reason: unreachable ? 'The server could not be reached.' : describeError(err) };
	}
}

/** Every schedule in the store. */
export function readSchedules(fetchFn: typeof fetch = fetch): Promise<Read<ScheduleListResponse>> {
	return read(() => getJson<ScheduleListResponse>('/schedules', fetchFn));
}

/** Every registered handler and its methods, each pinged just now. */
export function readHandlers(fetchFn: typeof fetch = fetch): Promise<Read<HandlerListResponse>> {
	return read(() => getJson<HandlerListResponse>('/handlers', fetchFn));
}

function schedulePath(id: string, action?: string): string {
	return `/schedules/${encodeURIComponent(id)}${action ? `/${action}` : ''}`;
}

/** Add a schedule. */
export function addSchedule(request: ScheduleRequest, fetchFn: typeof fetch = fetch): Promise<Read<ScheduleCreatedResponse>> {
	return read(() =>
		requestJson<ScheduleCreatedResponse>('/schedule', fetchFn, { method: 'POST', body: JSON.stringify(request) })
	);
}

/** Stop a schedule firing until it is resumed. */
export function pauseSchedule(id: string, fetchFn: typeof fetch = fetch): Promise<Read<ScheduleSummary>> {
	return read(() => requestJson<ScheduleSummary>(schedulePath(id, 'pause'), fetchFn, { method: 'POST' }));
}

/** Let a paused schedule fire again, from now on. */
export function resumeSchedule(id: string, fetchFn: typeof fetch = fetch): Promise<Read<ScheduleSummary>> {
	return read(() => requestJson<ScheduleSummary>(schedulePath(id, 'resume'), fetchFn, { method: 'POST' }));
}

/** Run a schedule's job once, now, through the scheduler. */
export function runScheduleNow(id: string, fetchFn: typeof fetch = fetch): Promise<Read<RunQueuedResponse>> {
	return read(() => requestJson<RunQueuedResponse>(schedulePath(id, 'run'), fetchFn, { method: 'POST' }));
}

/** Remove a schedule. */
export function removeSchedule(id: string, fetchFn: typeof fetch = fetch): Promise<Read<ScheduleRemovedResponse>> {
	return read(() => requestJson<ScheduleRemovedResponse>(schedulePath(id), fetchFn, { method: 'DELETE' }));
}

/** Every job in the store, with how far its dispatch has got. */
export function readJobs(fetchFn: typeof fetch = fetch): Promise<Read<JobListResponse>> {
	return read(() => getJson<JobListResponse>('/jobs', fetchFn));
}

/** The health check, healthy or not: a 503 says what is wrong in the same shape. */
export function readHealth(fetchFn: typeof fetch = fetch): Promise<Read<HealthResponse>> {
	return read(() => requestJson<HealthResponse>('/health', fetchFn, {}, [503]));
}

/** The newest runs the server's execution log holds, newest first. It is in memory, and empty after a restart. */
export function readExecutions(limit = 200, fetchFn: typeof fetch = fetch): Promise<Read<ExecutionListResponse>> {
	return read(() => getJson<ExecutionListResponse>(`/executions?limit=${limit}`, fetchFn));
}
