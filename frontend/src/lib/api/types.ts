/**
 * The shapes the API answers with. Every one is an alias into `schema.d.ts`,
 * which `npm run gen:api` generates from the repository's `openapi.json`.
 * Nothing here is written by hand but the names.
 */

import type { components } from './schema';

type Schemas = components['schemas'];

export type ScheduleSummary = Schemas['ScheduleSummary'];
export type ScheduleListResponse = Schemas['ScheduleListResponse'];
export type ScheduleRequest = Schemas['ScheduleRequest'];
export type ScheduleCreatedResponse = Schemas['ScheduleCreatedResponse'];
export type ScheduleRemovedResponse = Schemas['ScheduleRemovedResponse'];
export type RunQueuedResponse = Schemas['RunQueuedResponse'];
export type HandlerInfo = Schemas['HandlerInfo'];
export type HandlerListResponse = Schemas['HandlerListResponse'];
export type JobInfo = Schemas['JobInfo'];
export type JobListResponse = Schemas['JobListResponse'];
export type HealthResponse = Schemas['HealthResponse'];
export type ScheduleHealth = Schemas['ScheduleHealth'];
export type ScheduleLastRun = Schemas['ScheduleLastRun'];
export type ExecutionRecord = Schemas['ExecutionRecord'];
export type ExecutionListResponse = Schemas['ExecutionListResponse'];
