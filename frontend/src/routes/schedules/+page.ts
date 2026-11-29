import { readSchedules } from '$lib/api/client';

import type { PageLoad } from './$types';

/** What the page's Refresh invalidates. */
export const SCHEDULES = 'schedulezero:schedules';

export const load: PageLoad = async ({ fetch, depends }) => {
	depends(SCHEDULES);
	return { schedules: await readSchedules(fetch), readAt: new Date() };
};
