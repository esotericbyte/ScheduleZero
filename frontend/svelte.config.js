import adapter from '@sveltejs/adapter-static';
import { vitePreprocess } from '@sveltejs/vite-plugin-svelte';

// Where the app is mounted. ScheduleZero serves it at the root of its own
// loopback address, so the default is empty. A fallback page is served at
// any depth and so always carries absolute asset URLs; a build for a mount
// under a prefix sets SZ_BASE_PATH (no trailing slash) and is rebuilt.
const base = process.env.SZ_BASE_PATH ?? '';

/** @type {import('@sveltejs/kit').Config} */
const config = {
	preprocess: vitePreprocess(),
	kit: {
		// A single-page app with no Node server: FastAPI serves `index.html`
		// for every path that is not a file, and the client router takes over.
		adapter: adapter({ fallback: 'index.html', strict: false }),
		paths: { base }
	}
};

export default config;
