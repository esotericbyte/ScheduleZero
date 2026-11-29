import { redirect } from '@sveltejs/kit';

import { resolve } from '$app/paths';

import type { PageLoad } from './$types';

// The app opens on its first page.
export const load: PageLoad = () => {
	redirect(307, resolve('/schedules'));
};
