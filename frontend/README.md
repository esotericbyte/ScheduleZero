# ScheduleZero web interface

A SvelteKit static single-page app: TypeScript, Svelte 5, Skeleton 5, TanStack
Table and Lucide icons, wearing the shared app shell from `vendor/`. The
ScheduleZero server serves its build at `/`, beside the API.

## Commands

Run these in `frontend/`, with Node.js 22 and npm.

1. `npm ci` installs the locked dependencies. Nothing outside this repository and
   the npm registry is needed.
2. `npm run build` writes the app to `build/`, which the server serves.
3. `npm run check` type-checks the app with `svelte-check`.
4. `npm test` runs the unit tests under `node --test`.
5. `npm run gen:api` regenerates `src/lib/api/schema.d.ts` from `../openapi.json`.
6. `npm run dev` serves the pages with hot reload and hands `/api` and
   `/about.json` to a ScheduleZero on `127.0.0.1:8888`.

## The type boundary

The Pydantic models in `src/schedule_zero/web/` are the source of truth for the
wire. `schedulezero openapi-export` writes them out as `openapi.json`, and
`npm run gen:api` turns that file into `src/lib/api/schema.d.ts`. Both files are
committed. `src/lib/api/types.ts` names the generated shapes; no wire shape is
written by hand. After a change to a schema, run both commands and commit both
results.

## Where things are

1. `src/routes/+layout.svelte` is the shell and the navigation.
2. `src/routes/schedules/`, `jobs/`, `handlers/` and `health/` are the pages, one
   directory each. Each page's rows and columns are pure functions in a module of
   the same name under `src/lib/`; the health panel's are in `src/lib/health/panel.ts`.
3. `src/lib/api/` is the API client and its types.
4. `src/lib/table/` is the table: `columns.ts` is what a page says about a
   column, and `DataTable.svelte` is the only file that imports the table library.
5. `src/lib/status/` draws a state as a pill in one of the table's tones, in a
   table cell or anywhere else, and `src/lib/page/` holds the parts the Jobs,
   Handlers and Health pages share: a header with Refresh, and what a page
   shows when its data could not be read.
6. `src/theme.css` is the colour theme, a stock Skeleton preset. The theme's name
   is also `data-theme` on `<html>` in `src/app.html`.
7. `tests/fixtures/health.json` is an answer a running server gave to
   `/api/health`. The health panel is tested against it, and the Python suite
   holds it to the API's schema; after a change to that schema, record it again.
8. `vendor/` holds the shell's tarball and its provenance.

## Serving

The server serves `frontend/build`, relative to its working directory, or the
directory `SCHEDULEZERO_FRONTEND_DIR` names. A path that is a file in the build
answers with the file. Any other path answers with the app when the request asks
for HTML, and with a 404 when it does not. With no build the server serves the
API alone.

The app is built for the root of its address. A build for a mount under a prefix
sets `SZ_BASE_PATH` (no trailing slash) at build time.
