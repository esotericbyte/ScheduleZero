<script lang="ts">
	// A path the app has no page for, inside the shell: the server answers
	// every path a browser asks for with the app, and the app says so here.
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
</script>

<svelte:head><title>{page.status} · ScheduleZero</title></svelte:head>

<section class="flex flex-col items-start gap-3">
	<h1 class="h3">{page.status === 404 ? 'No such page' : 'Something went wrong'}</h1>
	<p class="opacity-75">
		{page.status === 404 ? `There is no page at ${page.url.pathname}.` : (page.error?.message ?? '')}
	</p>
	<a class="btn preset-tonal-primary" href={resolve('/schedules')}>Schedules</a>
</section>
