/**
 * The shapes the API answers with. Every one is an alias into `schema.d.ts`,
 * which `npm run gen:api` generates from the repository's `openapi.json`.
 * Nothing here is written by hand but the names.
 */

import type { components } from './schema';

type Schemas = components['schemas'];

export type ScheduleSummary = Schemas['ScheduleSummary'];
export type ScheduleListResponse = Schemas['ScheduleListResponse'];
