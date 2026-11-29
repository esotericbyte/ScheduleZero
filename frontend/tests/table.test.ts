/**
 * The table as it renders. Server-rendered with `svelte/server` from the
 * real component, so what is asserted is the markup a browser is given.
 */

import assert from 'node:assert/strict';
import test from 'node:test';

import { render } from 'svelte/server';

import type { ColumnSpec } from '../src/lib/table/columns';
import DataTable from '../src/lib/table/DataTable.svelte';

interface Fruit {
	name: string;
	weight: number | null;
}

const COLUMNS: ColumnSpec<Fruit>[] = [
	{ id: 'name', header: 'Name', value: (row) => row.name, text: (row) => row.name, kind: 'code' },
	{
		id: 'weight',
		header: 'Weight',
		value: (row) => row.weight,
		text: (row) => (row.weight === null ? 'unknown' : `${row.weight} g`),
		note: (row) => (row.weight !== null && row.weight > 500 ? 'heavy' : '')
	}
];

const ROWS: Fruit[] = [
	{ name: 'pear', weight: 180 },
	{ name: 'melon', weight: 1500 },
	{ name: 'fig', weight: null },
	{ name: 'apple', weight: 150 }
];

function draw(props: { rows: Fruit[]; sortBy?: string; empty?: string }): string {
	return render(DataTable<Fruit>, {
		props: { label: 'Fruit', columns: COLUMNS, rowId: (row: Fruit) => row.name, noun: ['fruit', 'fruits'], ...props }
	}).body;
}

function order(html: string): string[] {
	return ROWS.map((row) => row.name).sort((a, b) => html.indexOf(`>${a}<`) - html.indexOf(`>${b}<`));
}

test('rows are drawn in the order given when no column sorts them', () => {
	assert.deepEqual(order(draw({ rows: ROWS })), ['pear', 'melon', 'fig', 'apple']);
});

test('the opening sort is ascending by value, a missing value last', () => {
	const html = draw({ rows: ROWS, sortBy: 'weight' });

	assert.deepEqual(order(html), ['apple', 'pear', 'melon', 'fig']);
	assert.match(html, /aria-sort="ascending"/);
});

test('a header is a button, and the count names the rows', () => {
	const html = draw({ rows: ROWS });

	assert.match(html, /<th[^>]*scope="col"[^>]*>\s*(<!--.*?-->)*\s*<button/s);
	assert.match(html, />4 fruits</);
	assert.match(draw({ rows: ROWS.slice(0, 1) }), />1 fruit</);
});

test('a note is drawn under its text, and only where there is one', () => {
	const html = draw({ rows: ROWS });

	assert.equal(html.split('>heavy<').length - 1, 1);
});

test('an empty table says what the page told it to', () => {
	const html = draw({ rows: [], empty: 'No fruit yet.' });

	assert.match(html, /No fruit yet\./);
	assert.match(html, />0 fruits</);
});

test('no cell is a <code> element, which the theme draws as a chip', () => {
	assert.doesNotMatch(draw({ rows: ROWS }), /<code/);
});
