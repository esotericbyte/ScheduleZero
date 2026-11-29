/** Dates and times as the pages show them, with the locale and zone fixed. */

import assert from 'node:assert/strict';
import test from 'node:test';

import { formatDateTime, formatRelative } from '../src/lib/format';

const NOW = new Date('2026-11-29T09:00:00Z');

function after(ms: number): Date {
	return new Date(NOW.getTime() + ms);
}

test('a date and time names its zone', () => {
	assert.equal(formatDateTime(new Date('2026-11-29T09:35:00Z'), 'en-GB', 'UTC'), '29 Nov 2026, 09:35:00 UTC');
});

test('a relative time uses the largest whole unit', () => {
	assert.equal(formatRelative(after(35 * 60_000), NOW, 'en'), 'in 35 minutes');
	assert.equal(formatRelative(after(14 * 3_600_000 + 59 * 60_000), NOW, 'en'), 'in 14 hours');
	assert.equal(formatRelative(after(47 * 86_400_000), NOW, 'en'), 'in 47 days');
	assert.equal(formatRelative(after(20_000), NOW, 'en'), 'in 20 seconds');
});

test('a relative time in the past says so', () => {
	assert.equal(formatRelative(after(-2 * 3_600_000), NOW, 'en'), '2 hours ago');
});

test('under a second is now', () => {
	assert.equal(formatRelative(after(400), NOW, 'en'), 'now');
});
