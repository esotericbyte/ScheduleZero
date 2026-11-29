/**
 * Just enough of Node's shape for `npm run check` to type the tests,
 * without installing `@types/node` for a handful of symbols. Only what the
 * tests call is declared.
 */

declare module 'node:test' {
	function test(name: string, fn: () => void | Promise<void>): void;
	export default test;
}

declare module 'node:assert/strict' {
	interface Assert {
		ok(value: unknown, message?: string): asserts value;
		equal(actual: unknown, expected: unknown, message?: string): void;
		deepEqual(actual: unknown, expected: unknown, message?: string): void;
		match(value: string, pattern: RegExp, message?: string): void;
		doesNotMatch(value: string, pattern: RegExp, message?: string): void;
	}
	const assert: Assert;
	export default assert;
}
