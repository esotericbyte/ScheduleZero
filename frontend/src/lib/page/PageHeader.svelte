<!--
  A page's title, when its data was read, and its Refresh button.

  Refresh invalidates the page's dependency, so its `load` reads again. The
  page also refreshes itself every `everyMs` while the tab is in view, so a
  page left open does not go stale.
-->
<script lang="ts">
	import { invalidate } from '$app/navigation';
	import RefreshCw from '@lucide/svelte/icons/refresh-cw';

	import { formatDateTime } from '$lib/format';

	interface Props {
		title: string;
		subtitle: string;
		/** What the page's `load` depends on. */
		dependency: string;
		everyMs: number;
		/** When the data shown was read; left out while there is none. */
		readAt?: Date;
	}

	let { title, subtitle, dependency, everyMs, readAt = undefined }: Props = $props();

	let refreshing = $state(false);

	async function refresh() {
		if (refreshing) return;
		refreshing = true;
		try {
			await invalidate(dependency);
		} finally {
			refreshing = false;
		}
	}

	$effect(() => {
		const timer = setInterval(() => {
			if (document.visibilityState === 'visible') void refresh();
		}, everyMs);
		return () => clearInterval(timer);
	});
</script>

<header class="mb-4 flex flex-wrap items-end justify-between gap-x-6 gap-y-2">
	<div>
		<h1 class="h3">{title}</h1>
		<p class="text-sm opacity-75">{subtitle}</p>
	</div>
	<div class="flex items-center gap-3">
		{#if readAt}
			<p class="app-numeric text-xs opacity-75">Read {formatDateTime(readAt)}</p>
		{/if}
		<button
			type="button"
			class="btn min-h-11 preset-tonal-surface focus-visible:ring-2 focus-visible:ring-primary-500"
			disabled={refreshing}
			onclick={refresh}
		>
			<RefreshCw size={16} class={refreshing ? 'animate-spin' : ''} aria-hidden="true" />
			<span>Refresh</span>
		</button>
	</div>
</header>
