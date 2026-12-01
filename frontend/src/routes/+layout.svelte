<script lang="ts">
	// The shell every page wears, and the app's navigation in it.
	//
	// `context={null}` and `config={null}` tell the shell to ask no hosting
	// platform who is signed in or what the deployment is called: this app is
	// served by ScheduleZero itself, on loopback. `coreApp` makes the top
	// bar's lead the app's own: its name as a link to its root, and its
	// version as the button that opens the version dialog, both read from
	// `<root>about.json`.
	import '../app.css';

	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import Activity from '@lucide/svelte/icons/activity';
	import CalendarClock from '@lucide/svelte/icons/calendar-clock';
	import HeartPulse from '@lucide/svelte/icons/heart-pulse';
	import History from '@lucide/svelte/icons/history';
	import Server from '@lucide/svelte/icons/server';
	import { ShellFrame } from 'app-shell';

	let { children } = $props();

	const PAGES = [
		{ href: resolve('/schedules'), label: 'Schedules', icon: CalendarClock },
		{ href: resolve('/jobs'), label: 'Jobs', icon: Activity },
		{ href: resolve('/runs'), label: 'Runs', icon: History },
		{ href: resolve('/handlers'), label: 'Handlers', icon: Server },
		{ href: resolve('/health'), label: 'Health', icon: HeartPulse }
	];
</script>

<ShellFrame title="ScheduleZero" context={null} config={null} coreApp={{ root: resolve('/') }} topBarSize="3/4" fill>
	{#snippet nav()}
		<ul class="flex flex-wrap items-center gap-1">
			{#each PAGES as item (item.href)}
				{@const current = page.url.pathname === item.href || page.url.pathname.startsWith(`${item.href}/`)}
				<li>
					<a
						href={item.href}
						class={[
							'app-nav-item btn btn-sm focus-visible:ring-2 focus-visible:ring-primary-500 pointer-coarse:min-h-11',
							current ? 'preset-tonal-primary' : 'hover:preset-tonal'
						]}
						aria-current={current ? 'page' : undefined}
					>
						<item.icon size={16} aria-hidden="true" />
						<span>{item.label}</span>
					</a>
				</li>
			{/each}
		</ul>
	{/snippet}

	{@render children?.()}
</ShellFrame>
