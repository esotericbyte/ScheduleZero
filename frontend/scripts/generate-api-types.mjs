/**
 * Regenerate `src/lib/api/schema.d.ts` from the repository's `openapi.json`.
 *
 *     npm run gen:api
 *
 * The Pydantic models in `src/schedule_zero/web/` are the source of truth
 * for the wire. `schedulezero openapi-export` writes them out as
 * `openapi.json`, which is committed, and this script turns that file into
 * TypeScript. Nothing in `src/` declares a wire shape by hand:
 * `src/lib/api/types.ts` only names the generated ones.
 *
 * The output is committed too, so a build needs neither Python nor this
 * step, and a schema that changed without a regeneration shows as a diff.
 */

import { readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import openapiTS, { astToString } from 'openapi-typescript';

const frontend = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const input = resolve(frontend, '..', 'openapi.json');
const output = join(frontend, 'src', 'lib', 'api', 'schema.d.ts');

const banner = [
	'/**',
	' * GENERATED: do not edit.',
	' *',
	' * `npm run gen:api`, from `openapi.json` at the repository root, which',
	' * `schedulezero openapi-export` writes from the Pydantic models.',
	' */',
	''
].join('\n');

const schema = JSON.parse(readFileSync(input, 'utf8'));
const ast = await openapiTS(schema);

writeFileSync(output, banner + astToString(ast), 'utf8');
console.log(`wrote ${output}`);
