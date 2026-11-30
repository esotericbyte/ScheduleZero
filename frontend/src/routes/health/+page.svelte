<!--
  The health panel: what `/api/health` answers, and nothing else.
-->
<script lang="ts">
	import HealthChecks from '$lib/health/HealthChecks.svelte';
	import { OUTCOME, healthPanel, outcomeColumns } from '$lib/health/panel';
	import PageHeader from '$lib/page/PageHeader.svelte';
	import ReadError from '$lib/page/ReadError.svelte';
	import DataTable from '$lib/table/DataTable.svelte';

	import { HEALTH } from './+page';

	let { data } = $props();

	const panel = $derived(data.health.ok ? healthPanel(data.health.value) : null);
	const columns = $derived(outcomeColumns(data.readAt));
</script>

<svelte:head><title>Health · ScheduleZero</title></svelte:head>

<PageHeader
	title="Health"
	subtitle="Whether jobs can run, and how each schedule's last run went."
	dependency={HEALTH}
	everyMs={15_000}
	readAt={panel?.checkedAt}
/>

{#if panel}
	<HealthChecks checks={[panel.overall, panel.scheduler, panel.store]} />

	<section class="mt-6" aria-labelledby="outcomes-heading">
		<h2 id="outcomes-heading" class="h5 mb-1">Last outcome of each schedule</h2>
		<p class="mb-3 text-sm opacity-75">
			From the server's in-memory execution log, which holds the most recent runs only and starts empty when the
			server does.
		</p>
		{#if panel.schedules}
			<DataTable
				label="Last outcome of each schedule"
				{columns}
				rows={panel.schedules}
				rowId={(row) => row.id}
				noun={['schedule', 'schedules']}
				sortBy={OUTCOME}
				empty="No schedule is in the store."
			/>
		{:else}
			<ReadError what="The schedules" reason="The data store did not answer." />
		{/if}
	</section>
{:else if !data.health.ok}
	<ReadError what="The health check" reason={data.health.reason} />
{/if}
