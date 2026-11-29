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

import type { ScheduleListResponse } from './types';

async function errorPayload(response: Response): Promise<ApiErrorPayload> {
	try {
		const body: unknown = await response.json();
		if (body !== null && typeof body === 'object') {
			const detail = (body as { detail?: unknown }).detail;
			// FastAPI's `detail` is text, or for a validation error a list.
			return { detail: typeof detail === 'string' ? detail : undefined };
		}
	} catch {
		// Not JSON: the status says what there is to say.
	}
	return {};
}

async function getJson<T>(path: string, fetchFn: typeof fetch): Promise<T> {
	const response = await fetchFn(`${base}/api${path}`, { headers: { accept: 'application/json' } });
	if (!response.ok) throw new FetchError(response.status, await errorPayload(response));
	return (await response.json()) as T;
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
