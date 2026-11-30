import { readHealth } from '$lib/api/client';

import type { PageLoad } from './$types';

/** What the page's Refresh invalidates. */
export const HEALTH = 'schedulezero:health';

export const load: PageLoad = async ({ fetch, depends }) => {
	depends(HEALTH);
	return { health: await readHealth(fetch), readAt: new Date() };
};
