import { sveltekit } from '@sveltejs/kit/vite';
import tailwindcss from '@tailwindcss/vite';
import { defineConfig } from 'vite';

// `npm run dev` serves the pages and hands the API to a ScheduleZero running
// its default deployment.
const server = 'http://127.0.0.1:8888';

export default defineConfig({
	plugins: [tailwindcss(), sveltekit()],
	server: {
		proxy: {
			'/api': server,
			'/about.json': server
		}
	}
});
