/** What a refused request said, made readable. */

/**
 * FastAPI's validation error as one line: each problem's place in the
 * request, past `body`, and its message.
 */
export function describeValidation(detail: unknown[]): string {
	return detail
		.map((item) => {
			const { loc, msg } = (item ?? {}) as { loc?: unknown; msg?: unknown };
			const place = Array.isArray(loc) ? loc.filter((part) => part !== 'body').join('.') : '';
			const message = typeof msg === 'string' ? msg : 'is not valid';
			return place ? `${place}: ${message}` : message;
		})
		.join('; ');
}
