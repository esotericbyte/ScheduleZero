/** The jobs table's rows and columns, from what the API lists. */

import assert from 'node:assert/strict';
import test from 'node:test';

import type { JobInfo } from '../src/lib/api/types';
import { DUE, JOB_STATES, jobColumns, toRow } from '../src/lib/jobs/rows';

const RUNNING: JobInfo = {
	id: 'b8fc1243-54f3-42e0-96a7-59b90888954f',
	task_id: 'job_executor',
	schedule_id: 'warehouse-rebuild',
	manual_run_of: null,
	handler_id: 'report-builder',
	method_name: 'work',
	scheduled_fire_time: '2026-11-30T23:36:22.801139Z',
	created_at: '2026-11-30T23:36:22.850000Z',
	acquired_by: 'scheduler-1',
	acquired_until: '2026-11-30T23:36:52.850000Z',
	state: 'running',
	attempt_number: 1,
	max_attempts: 3,
	dispatched_at: '2026-11-30T23:36:22.871093Z',
	in_flight: true
};

const PENDING: JobInfo = {
	...RUNNING,
	id: 'b4a0a2d6-1d39-4c55-9d43-5a0d26b1f5c1',
	acquired_by: null,
	acquired_until: null,
	state: 'pending',
	attempt_number: null,
	max_attempts: null,
	dispatched_at: null,
	in_flight: false
};

const NOW = new Date('2026-11-30T23:40:00Z');

test('a running job shows its run identity, its state and its attempt', () => {
	const row = toRow(RUNNING);
	const dispatched = jobColumns(NOW, 'en').find((column) => column.id === 'dispatched');

	assert.equal(row.id, RUNNING.id);
	assert.deepEqual(row.state, { label: 'Running', tone: 'progress' });
	assert.equal(row.inFlight, true);
	assert.equal(dispatched?.note?.(row), 'Attempt 1 of 3');
});

test('a job not yet dispatched says so', () => {
	const row = toRow(PENDING);
	const dispatched = jobColumns(NOW, 'en').find((column) => column.id === 'dispatched');

	assert.deepEqual(row.state, { label: 'Pending', tone: 'surface' });
	assert.equal(dispatched?.text(row), 'Not yet');
	assert.equal(dispatched?.note?.(row), '');
});

test('every state the API can answer has a label and a tone', () => {
	for (const state of ['pending', 'acquired', 'running', 'retry', 'success', 'error', 'abandoned'] as const) {
		assert.ok(JOB_STATES[state].label, state);
	}
});

test('a run started by hand names its schedule and says so', () => {
	const row = toRow({ ...RUNNING, schedule_id: null, manual_run_of: 'warehouse-rebuild' });
	const schedule = jobColumns(NOW, 'en').find((column) => column.id === 'schedule');

	assert.equal(schedule?.text(row), 'warehouse-rebuild');
	assert.equal(schedule?.note?.(row), 'Run by hand');
	assert.equal(schedule?.note?.(toRow(RUNNING)), '');
});

test('a job made outside a schedule has no schedule, and sorts by when it is due', () => {
	const row = toRow({ ...RUNNING, schedule_id: null, scheduled_fire_time: null });
	const columns = jobColumns(NOW, 'en');

	assert.equal(columns.find((column) => column.id === 'schedule')?.text(row), 'None');
	assert.equal(columns.find((column) => column.id === DUE)?.value(row), null);
});
