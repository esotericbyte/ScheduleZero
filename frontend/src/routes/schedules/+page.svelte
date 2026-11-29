<!--
  The schedules in the scheduler's store. Read-only: the page lists them and
  acts on none.

  The list is read when the page opens, on Refresh, and every thirty seconds
  while the tab is in view, so "next run" does not go stale under an operator
  who leaves the page open.
-->
<script lang="ts">
	import { invalidate } from '$app/navigation';
	import CircleAlert from '@lucide/svelte/icons/circle-alert';
	import RefreshCw from '@lucide/svelte/icons/refresh-cw';

	import { formatDateTime } from '$lib/format';
	import { NEXT_RUN, scheduleColumns, toRow } from '$lib/schedules/rows';
	import DataTable from '$lib/table/DataTable.svelte';

	import { SCHEDULES } from './+page';

	const REFRESH_EVERY_MS = 30_000;

	let { data } = $props();

	const rows = $derived(data.schedules.ok ? data.schedules.value.schedules.map(toRow) : []);
	const columns = $derived(scheduleColumns(data.readAt));

	let refreshing = $state(false);

	async function refresh() {
		if (refreshing) return;
		refreshing = true;
		try {
			await invalidate(SCHEDULES);
		} finally {
			refreshing = false;
		}
	}

	$effect(() => {
		const timer = setInterval(() => {
			if (document.visibilityState === 'visible') void refresh();
		}, REFRESH_EVERY_MS);
		return () => clearInterval(timer);
	});
</script>

<svelte:head><title>Schedules · ScheduleZero</title></svelte:head>

<header class="mb-4 flex flex-wrap items-end justify-between gap-x-6 gap-y-2">
	<div>
		<h1 class="h3">Schedules</h1>
		<p class="text-sm opacity-75">What the scheduler will run, and when it runs next.</p>
	</div>
	<div class="flex items-center gap-3">
		{#if data.schedules.ok}
			<p class="app-numeric text-xs opacity-75">Read {formatDateTime(data.readAt)}</p>
		{/if}
		<button
			type="button"
			class="btn btn-sm preset-tonal-surface focus-visible:ring-2 focus-visible:ring-primary-500"
			disabled={refreshing}
			onclick={refresh}
		>
			<RefreshCw size={16} class={refreshing ? 'animate-spin' : ''} aria-hidden="true" />
			<span>Refresh</span>
		</button>
	</div>
</header>

{#if data.schedules.ok}
	<DataTable
		label="Schedules"
		{columns}
		{rows}
		rowId={(row) => row.id}
		noun={['schedule', 'schedules']}
		sortBy={NEXT_RUN}
		empty="No schedule is in the store. Schedules are added through the API: POST /api/schedule."
	/>
{:else}
	<div class="card flex items-start gap-3 preset-tonal-error p-4" role="alert">
		<CircleAlert size={20} class="mt-0.5 shrink-0" aria-hidden="true" />
		<div>
			<p class="font-semibold">The schedules could not be read.</p>
			<p class="text-sm">{data.schedules.reason}</p>
		</div>
	</div>
{/if}
