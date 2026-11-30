import { readJobs } from '$lib/api/client';

import type { PageLoad } from './$types';

/** What the page's Refresh invalidates. */
export const JOBS = 'schedulezero:jobs';

export const load: PageLoad = async ({ fetch, depends }) => {
	depends(JOBS);
	return { jobs: await readJobs(fetch), readAt: new Date() };
};
