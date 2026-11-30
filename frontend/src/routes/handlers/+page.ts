import { readHandlers } from '$lib/api/client';

import type { PageLoad } from './$types';

/** What the page's Refresh invalidates. */
export const HANDLERS = 'schedulezero:handlers';

export const load: PageLoad = async ({ fetch, depends }) => {
	depends(HANDLERS);
	return { handlers: await readHandlers(fetch), readAt: new Date() };
};
