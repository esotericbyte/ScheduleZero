/** The schedules table's rows and columns, from what the API lists. */

import assert from 'node:assert/strict';
import test from 'node:test';

import type { ScheduleSummary } from '../src/lib/api/types';
import { NEXT_RUN, STATE, scheduleColumns, toRow } from '../src/lib/schedules/rows';
import { searchText } from '../src/lib/table/columns';

const LISTED: ScheduleSummary = {
	id: 'datamart-pull-hourly',
	next_fire_time: '2026-11-29T09:35:00Z',
	last_fire_time: '2026-11-29T08:35:00Z',
	paused: false,
	trigger: "CronTrigger(hour='1-23', minute='35', timezone='UTC')",
	args: ['datamart-pull', 'pull_reports', { kingdom: 20 }, 'datamart-pull-hourly'],
	misfire_grace_time: null,
	coalesce: 'latest'
};

const NOW = new Date('2026-11-29T09:00:00Z');

test('a row reads the handler, the method and the parameters from the arguments', () => {
	const row = toRow(LISTED);

	assert.equal(row.handler, 'datamart-pull');
	assert.equal(row.method, 'pull_reports');
	assert.equal(row.params, '{"kingdom":20}');
	assert.equal(row.next?.toISOString(), '2026-11-29T09:35:00.000Z');
});

test('no parameters is an empty cell, not an empty object', () => {
	assert.equal(toRow({ ...LISTED, args: ['h', 'm', {}, 'id'] }).params, '');
});

test('a schedule with other arguments, or none, still makes a row', () => {
	for (const args of [null, [], [7, null]]) {
		const row = toRow({ ...LISTED, args });
		assert.equal(row.id, 'datamart-pull-hourly');
		assert.equal(row.handler, null);
		assert.equal(row.method, null);
		assert.equal(row.params, '');
	}
});

test('a schedule that will not fire again says so and sorts as missing', () => {
	const row = toRow({ ...LISTED, next_fire_time: null });
	const next = scheduleColumns(NOW, 'en').find((column) => column.id === NEXT_RUN);

	assert.ok(next);
	assert.equal(next.value(row), null);
	assert.equal(next.text(row), 'No further run');
	assert.equal(next.note?.(row), '');
});

test('next run sorts by the instant and is told against now', () => {
	const row = toRow(LISTED);
	const next = scheduleColumns(NOW, 'en').find((column) => column.id === NEXT_RUN);

	assert.ok(next);
	assert.equal(next.value(row), Date.parse('2026-11-29T09:35:00Z'));
	assert.equal(next.note?.(row), 'in 35 minutes');
});

test('a paused schedule says so, and its next run is not told as coming', () => {
	const row = toRow({ ...LISTED, paused: true });
	const columns = scheduleColumns(NOW, 'en');
	const state = columns.find((column) => column.id === STATE);
	const next = columns.find((column) => column.id === NEXT_RUN);

	assert.ok(state && next);
	assert.equal(row.paused, true);
	assert.equal(state.text(row), 'Paused');
	assert.equal(state.tone?.(row), 'warning');
	assert.equal(next.note?.(row), 'not while paused');
	assert.equal(state.text(toRow(LISTED)), 'Active');
	assert.equal(state.tone?.(toRow(LISTED)), 'success');
});

test('the search reads every column of a row', () => {
	const text = searchText(scheduleColumns(NOW, 'en'), toRow(LISTED));

	for (const part of ['datamart-pull-hourly', 'pull_reports', 'crontrigger', '"kingdom":20']) {
		assert.ok(text.includes(part), part);
	}
});
