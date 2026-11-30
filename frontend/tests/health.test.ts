/**
 * The health panel says what `/api/health` said. The fixture is an answer a
 * running server gave, with schedules in each state; `test_web_api.py` holds
 * it to the API's current schema, so it cannot drift from what is served.
 */

import assert from 'node:assert/strict';
import test from 'node:test';

import { render } from 'svelte/server';

import type { HealthResponse } from '../src/lib/api/types';
import HealthChecks from '../src/lib/health/HealthChecks.svelte';
import { healthPanel, OUTCOME, outcomeColumns, type ScheduleOutcomeRow } from '../src/lib/health/panel';
import DataTable from '../src/lib/table/DataTable.svelte';
import ANSWER from './fixtures/health.json';

const HEALTH = ANSWER as HealthResponse;
const NOW = new Date(HEALTH.checked_at);

test('the checks are the answer: overall, scheduler and store', () => {
	const panel = healthPanel(HEALTH);

	assert.equal(panel.overall.value, HEALTH.status);
	assert.equal(panel.scheduler.value, HEALTH.scheduler);
	assert.equal(panel.store.value, HEALTH.store);
	assert.equal(panel.checkedAt.toISOString(), new Date(HEALTH.checked_at).toISOString());
	assert.deepEqual(
		[panel.overall, panel.scheduler, panel.store].map((check) => check.status.label),
		['Yes', 'Started', 'Answering']
	);
});

test('every schedule in the answer is a row, with its own last outcome', () => {
	const rows = healthPanel(HEALTH).schedules;
	assert.ok(rows);
	assert.deepEqual(
		rows.map((row) => row.id),
		HEALTH.schedules?.map((schedule) => schedule.id)
	);
	for (const [index, schedule] of (HEALTH.schedules ?? []).entries()) {
		const row = rows[index];
		const run = schedule.last_run;
		assert.equal(row.outcomeValue, run?.status ?? null, schedule.id);
		assert.equal(row.runId, run?.run_id ?? null, schedule.id);
		assert.equal(row.error, run?.error ?? '', schedule.id);
		assert.equal(row.lastStarted?.toISOString() ?? null, run ? new Date(run.started_at).toISOString() : null);
		assert.equal(row.lastCompleted?.toISOString() ?? null, run?.completed_at ? new Date(run.completed_at).toISOString() : null);
		assert.equal(row.next?.toISOString() ?? null, schedule.next_fire_time ? new Date(schedule.next_fire_time).toISOString() : null);
	}
});

test('the fixture holds each kind of outcome the panel draws', () => {
	const outcomes = new Set<string | null>(HEALTH.schedules?.map((schedule) => schedule.last_run?.status ?? null));
	for (const outcome of ['success', 'error', 'running', null]) assert.ok(outcomes.has(outcome), String(outcome));
});

test('the rendered panel shows each check and each schedule with its outcome', () => {
	const panel = healthPanel(HEALTH);
	const checks = render(HealthChecks, { props: { checks: [panel.overall, panel.scheduler, panel.store] } }).body;
	for (const label of ['Jobs can run', 'Scheduler', 'Data store', 'Yes', 'Started', 'Answering']) {
		assert.ok(checks.includes(label), label);
	}

	const table = render(DataTable<ScheduleOutcomeRow>, {
		props: {
			label: 'Last outcome of each schedule',
			columns: outcomeColumns(NOW, 'en'),
			rows: panel.schedules ?? [],
			rowId: (row: ScheduleOutcomeRow) => row.id,
			noun: ['schedule', 'schedules'],
			sortBy: OUTCOME
		}
	}).body;
	for (const row of panel.schedules ?? []) {
		assert.ok(table.includes(row.id), row.id);
		assert.ok(table.includes(row.outcome.label), `${row.id}: ${row.outcome.label}`);
		if (row.error) assert.ok(table.includes(row.error), row.error);
	}
	assert.ok(table.includes('No run logged'));
});

test('failures sort first, then runs in flight, then successes, then schedules with no run', () => {
	const rows = healthPanel(HEALTH).schedules ?? [];
	const outcome = outcomeColumns(NOW, 'en').find((column) => column.id === OUTCOME);
	assert.ok(outcome);
	const ranked = [...rows].sort((a, b) => Number(outcome.value(a)) - Number(outcome.value(b)));
	assert.deepEqual(
		ranked.map((row) => row.outcomeValue),
		['error', 'running', 'running', 'success', null, null]
	);
});

test('an unhealthy answer says so, and a store that did not answer lists no schedules', () => {
	const panel = healthPanel({ ...HEALTH, status: 'unavailable', scheduler: 'stopped', store: 'unreachable', schedules: null });

	assert.deepEqual(
		[panel.overall, panel.scheduler, panel.store].map((check) => [check.status.label, check.status.tone]),
		[
			['No', 'error'],
			['Stopped', 'error'],
			['Unreachable', 'error']
		]
	);
	assert.equal(panel.schedules, null);
});
