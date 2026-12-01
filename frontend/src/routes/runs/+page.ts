import { readExecutions } from '$lib/api/client';

import type { PageLoad } from './$types';

/** What the page's Refresh invalidates. */
export const RUNS = 'schedulezero:runs';

export const load: PageLoad = async ({ fetch, depends }) => {
	depends(RUNS);
	return { runs: await readExecutions(200, fetch), readAt: new Date() };
};
