/** The handlers table's rows and columns, from what the API lists. */

import assert from 'node:assert/strict';
import test from 'node:test';

import type { HandlerInfo } from '../src/lib/api/types';
import { handlerColumns, LIVENESS_COLUMN, protocolText, toRow } from '../src/lib/handlers/rows';

const LISTED: HandlerInfo = {
	id: 'report-builder',
	address: 'tcp://127.0.0.1:40001',
	methods: ['echo', 'ping', 'work'],
	status: 'Connected',
	protocol: 2,
	runs_in_flight: 1
};

test('a row reads the liveness, the runs in flight and the methods', () => {
	const row = toRow(LISTED);

	assert.deepEqual(row.liveness, { label: 'Connected', tone: 'success' });
	assert.equal(row.runsInFlight, 1);
	assert.equal(row.methods, 'echo, work');
	assert.equal(row.protocol, 'Acknowledges, then reports');
});

test('each liveness has its own tone', () => {
	assert.deepEqual(
		(['Connected', 'Busy', 'Disconnected'] as const).map((status) => toRow({ ...LISTED, status }).liveness.tone),
		['success', 'progress', 'error']
	);
});

test('a handler from before the protocol answers with the result', () => {
	assert.equal(protocolText(1), 'Answers with the result');
});

test('the dead sort first, then the busy, then the live', () => {
	const liveness = handlerColumns().find((column) => column.id === LIVENESS_COLUMN);
	assert.ok(liveness);
	const rows = (['Connected', 'Disconnected', 'Busy'] as const).map((status) => toRow({ ...LISTED, id: status, status }));
	const sorted = [...rows].sort((a, b) => Number(liveness.value(a)) - Number(liveness.value(b)));
	assert.deepEqual(
		sorted.map((row) => row.id),
		['Disconnected', 'Busy', 'Connected']
	);
});

test('a handler with no address still makes a row', () => {
	assert.equal(toRow({ ...LISTED, address: null }).address, '');
});
