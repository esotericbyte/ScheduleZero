/**
 * Run the unit tests.
 *
 *     npm test
 *
 * Vite compiles the tests and the `.svelte` and `.ts` sources they import
 * for Node, so the real modules are what is tested, and `node --test` runs
 * the result. This is the fleet's way of testing a frontend with what it
 * already has installed: no test runner is added.
 */

import { spawnSync } from 'node:child_process';
import { readdirSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { svelte } from '@sveltejs/vite-plugin-svelte';
import { build } from 'vite';

const frontend = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const outDir = join(frontend, '.test-build');
const names = readdirSync(join(frontend, 'tests'))
	.filter((name) => name.endsWith('.test.ts'))
	.map((name) => name.slice(0, -'.ts'.length));

await build({
	root: frontend,
	// Not the app's own vite.config.ts: that adds the SvelteKit plugin, which
	// would drag the route tree into a bundle that wants one component.
	configFile: false,
	logLevel: 'warn',
	plugins: [svelte({ compilerOptions: { generate: 'server' } })],
	resolve: {
		alias: { $lib: join(frontend, 'src', 'lib') },
		conditions: ['svelte', 'node', 'import', 'default']
	},
	build: {
		ssr: true,
		outDir,
		emptyOutDir: true,
		target: 'node22',
		minify: false,
		rollupOptions: {
			input: Object.fromEntries(names.map((name) => [name, join(frontend, 'tests', `${name}.ts`)])),
			output: { entryFileNames: '[name].mjs', format: 'esm' },
			external: [/^node:/, /^svelte(\/|$)/]
		}
	}
});

const result = spawnSync(process.execPath, ['--test', ...names.map((name) => join(outDir, `${name}.mjs`))], {
	cwd: frontend,
	stdio: 'inherit'
});
process.exit(result.status ?? 1);
