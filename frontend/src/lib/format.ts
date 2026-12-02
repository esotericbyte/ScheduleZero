/**
 * Dates and times as the pages show them. Pure functions: the locale and the
 * current time are arguments, so a test can fix both.
 */

/**
 * A date and time in the viewer's own time zone, which it names, since the
 * server may be in another: "29 Nov 2026, 14:35:00 UTC".
 */
export function formatDateTime(date: Date, locale?: string, timeZone?: string): string {
	return new Intl.DateTimeFormat(locale, { dateStyle: 'medium', timeStyle: 'long', timeZone }).format(date);
}

/**
 * A time of day to the millisecond, in the viewer's own time zone, for
 * times that sit beside a full date and time: "14:35:00.123".
 */
export function formatClockTime(date: Date, locale?: string, timeZone?: string): string {
	return new Intl.DateTimeFormat(locale, {
		hour: '2-digit',
		minute: '2-digit',
		second: '2-digit',
		fractionalSecondDigits: 3,
		hourCycle: 'h23',
		timeZone
	}).format(date);
}

const STEPS: [Intl.RelativeTimeFormatUnit, number][] = [
	['day', 86_400_000],
	['hour', 3_600_000],
	['minute', 60_000],
	['second', 1000]
];

/** How far `date` is from `now`, in the largest whole unit: "in 5 minutes", "2 hours ago". */
export function formatRelative(date: Date, now: Date, locale?: string): string {
	const difference = date.getTime() - now.getTime();
	const relative = new Intl.RelativeTimeFormat(locale, { numeric: 'auto' });
	for (const [unit, size] of STEPS) {
		if (Math.abs(difference) >= size) return relative.format(Math.trunc(difference / size), unit);
	}
	return relative.format(0, 'second');
}
