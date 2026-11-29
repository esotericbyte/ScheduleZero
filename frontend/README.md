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
2. `src/routes/schedules/` is the Schedules page.
3. `src/lib/api/` is the API client and its types.
4. `src/lib/table/` is the table: `columns.ts` is what a page says about a
   column, and `DataTable.svelte` is the only file that imports the table library.
5. `src/theme.css` is the colour theme, a stock Skeleton preset. The theme's name
   is also `data-theme` on `<html>` in `src/app.html`.
6. `vendor/` holds the shell's tarball and its provenance.

## Serving

The server serves `frontend/build`, relative to its working directory, or the
directory `SCHEDULEZERO_FRONTEND_DIR` names. A path that is a file in the build
answers with the file. Any other path answers with the app when the request asks
for HTML, and with a 404 when it does not. With no build the server serves the
API alone.

The app is built for the root of its address. A build for a mount under a prefix
sets `SZ_BASE_PATH` (no trailing slash) at build time.
