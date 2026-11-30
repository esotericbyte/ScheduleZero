/** The add-schedule form's request, built from what its inputs hold. */

import assert from 'node:assert/strict';
import test from 'node:test';

import type { HandlerInfo } from '../src/lib/api/types';
import { describeValidation } from '../src/lib/api/errors';
import {
	buildScheduleRequest,
	chooseHandler,
	emptyForm,
	localToIso,
	methodsOf,
	type ScheduleForm
} from '../src/lib/schedules/form';

const HANDLERS: HandlerInfo[] = [
	{ id: 'chimes', address: 'tcp://127.0.0.1:4245', methods: ['ding', 'dong'], status: 'Connected', protocol: 2, runs_in_flight: 0 },
	{ id: 'reports', address: 'tcp://127.0.0.1:4246', methods: ['pull'], status: 'Disconnected', protocol: 1, runs_in_flight: 0 }
];

function filled(overrides: Partial<ScheduleForm> = {}): ScheduleForm {
	return { ...emptyForm(), handlerId: 'chimes', method: 'ding', ...overrides };
}

function request(form: ScheduleForm) {
	const built = buildScheduleRequest(form);
	assert.ok(built.ok, JSON.stringify(built));
	return built.request;
}

function errors(form: ScheduleForm) {
	const built = buildScheduleRequest(form);
	assert.ok(!built.ok, 'the form should have been refused');
	return built.errors;
}

test('a fresh form makes an hourly interval with every setting sent explicitly', () => {
	assert.deepEqual(request(filled()), {
		handler_id: 'chimes',
		job_method: 'ding',
		job_params: {},
		trigger: { type: 'interval', weeks: 0, days: 0, hours: 1, minutes: 0, seconds: 0, microseconds: 0 },
		misfire_grace_time: null,
		coalesce: 'latest',
		conflict_policy: 'exception'
	});
});

test('the chosen settings and an id are sent as given', () => {
	const sent = request(filled({ scheduleId: '  nightly  ', misfireGrace: '90', coalesce: 'all', conflict: 'replace' }));
	assert.equal(sent.job_id, 'nightly');
	assert.equal(sent.misfire_grace_time, 90);
	assert.equal(sent.coalesce, 'all');
	assert.equal(sent.conflict_policy, 'replace');
});

test('an empty id is left out, so the server makes one up', () => {
	assert.equal('job_id' in request(filled({ scheduleId: '   ' })), false);
});

test('the parameters are a JSON object; empty is none', () => {
	assert.deepEqual(request(filled({ params: '{"n": 3, "tone": "low"}' })).job_params, { n: 3, tone: 'low' });
	assert.deepEqual(request(filled({ params: '  ' })).job_params, {});
	for (const params of ['[1, 2]', '3', 'null', '{n: 3}', '"text"']) {
		assert.ok(errors(filled({ params })).params, params);
	}
});

test('a handler and a method must be chosen', () => {
	const found = errors({ ...emptyForm() });
	assert.equal(found.handlerId, 'Choose a handler.');
	assert.equal(found.method, 'Choose a method.');
});

test('an interval sends every unit, and must be longer than zero', () => {
	const trigger = request(filled({ interval: { weeks: '', days: '1', hours: '', minutes: '30', seconds: '0.5' } })).trigger;
	assert.deepEqual(trigger, { type: 'interval', weeks: 0, days: 1, hours: 0, minutes: 30, seconds: 0.5, microseconds: 0 });

	const zero = { weeks: '', days: '0', hours: '', minutes: '', seconds: '' };
	assert.equal(errors(filled({ interval: zero })).interval, 'Give an interval longer than zero.');

	const negative = { weeks: '', days: '', hours: '-1', minutes: '', seconds: '' };
	assert.equal(errors(filled({ interval: negative })).interval, 'Hours must be a number, 0 or more.');
});

test('a cron trigger sends only the fields that are filled in, as typed', () => {
	const cron = { minute: ' 35 ', hour: '1-23', day: '', month: '', day_of_week: 'mon-fri', timezone: 'UTC' };
	assert.deepEqual(request(filled({ trigger: 'cron', cron })).trigger, {
		type: 'cron',
		minute: '35',
		hour: '1-23',
		day_of_week: 'mon-fri',
		timezone: 'UTC'
	});
});

test('a cron trigger with no field is refused, and no time zone means the server\'s', () => {
	const empty = { minute: '', hour: '', day: '', month: '', day_of_week: '', timezone: 'UTC' };
	assert.equal(errors(filled({ trigger: 'cron', cron: empty })).cron, 'Give at least one field.');

	const hourly = { minute: '0', hour: '', day: '', month: '', day_of_week: '', timezone: ' ' };
	assert.deepEqual(request(filled({ trigger: 'cron', cron: hourly })).trigger, { type: 'cron', minute: '0' });
});

test('a date is read in the viewer\'s time zone and sent as an instant', () => {
	const trigger = request(filled({ trigger: 'date', runDate: '2031-05-06T07:08:09' })).trigger;
	assert.deepEqual(trigger, { type: 'date', run_date: new Date('2031-05-06T07:08:09').toISOString() });
	assert.match(trigger.type === 'date' ? trigger.run_date : '', /Z$/);

	assert.equal(errors(filled({ trigger: 'date', runDate: '' })).runDate, 'Give the date and time to run at.');
});

test('a first run time goes with an interval or cron trigger, and never with a date', () => {
	const startTime = '2031-01-01T00:00';
	const expected = new Date(startTime).toISOString();

	const interval = request(filled({ startTime })).trigger;
	assert.equal(interval.type === 'interval' ? interval.start_time : undefined, expected);

	const cron = request(filled({ trigger: 'cron', startTime })).trigger;
	assert.equal(cron.type === 'cron' ? cron.start_time : undefined, expected);

	const date = request(filled({ trigger: 'date', runDate: startTime, startTime: 'not a time' })).trigger;
	assert.equal('start_time' in date, false);

	assert.ok(errors(filled({ startTime: 'not a time' })).startTime);
});

test('number inputs are read whether they hold text, a number or nothing', () => {
	// Svelte binds a number input to a number, and to null when it is cleared.
	const interval = { weeks: null, days: 0, hours: 2, minutes: '', seconds: 1.5 };
	const sent = request(filled({ interval, misfireGrace: 300 }));
	assert.deepEqual(sent.trigger, { type: 'interval', weeks: 0, days: 0, hours: 2, minutes: 0, seconds: 1.5, microseconds: 0 });
	assert.equal(sent.misfire_grace_time, 300);
	assert.equal(request(filled({ misfireGrace: null })).misfire_grace_time, null);
	assert.ok(errors(filled({ misfireGrace: 0 })).misfireGrace);
	assert.ok(errors(filled({ interval: { ...interval, hours: -2 } })).interval);
});

test('the late-run limit is seconds above zero, or empty for none', () => {
	assert.equal(request(filled({ misfireGrace: '' })).misfire_grace_time, null);
	assert.equal(request(filled({ misfireGrace: '3600' })).misfire_grace_time, 3600);
	for (const misfireGrace of ['0', '-5', 'soon']) {
		assert.ok(errors(filled({ misfireGrace })).misfireGrace, misfireGrace);
	}
});

test('every problem is reported at once', () => {
	const found = errors({ ...emptyForm(), params: '[]', misfireGrace: '0', interval: { ...emptyForm().interval, hours: '' } });
	assert.deepEqual(Object.keys(found).sort(), ['handlerId', 'interval', 'method', 'misfireGrace', 'params']);
});

test('the methods offered are the chosen handler\'s', () => {
	assert.deepEqual(methodsOf(HANDLERS, 'chimes'), ['ding', 'dong']);
	assert.deepEqual(methodsOf(HANDLERS, ''), []);
	assert.deepEqual(methodsOf(HANDLERS, 'gone'), []);
});

test('choosing a handler keeps a method it has, picks its only one, or clears it', () => {
	const form = filled({ handlerId: 'chimes', method: 'dong' });
	assert.equal(chooseHandler(form, HANDLERS, 'chimes').method, 'dong');
	assert.equal(chooseHandler(form, HANDLERS, 'reports').method, 'pull');
	assert.equal(chooseHandler(form, [...HANDLERS, { ...HANDLERS[0], id: 'other', methods: ['a', 'b'] }], 'other').method, '');
});

test('an invalid local time is not an instant', () => {
	assert.equal(localToIso(''), null);
	assert.equal(localToIso('tomorrow'), null);
});

test('a validation error from the server reads as one line', () => {
	const detail = [
		{ loc: ['body', 'trigger', 'interval', 'seconds'], msg: 'Input should be greater than or equal to 0' },
		{ loc: ['body', 'job_params'], msg: 'Input should be a valid dictionary' },
		{ msg: 'Something else' }
	];
	assert.equal(
		describeValidation(detail),
		'trigger.interval.seconds: Input should be greater than or equal to 0; job_params: Input should be a valid dictionary; Something else'
	);
});
