<!--
  The runs the server has made, from its execution log: when each was due,
  sent, acknowledged and finished, the handler's own start and end, and how
  it ended. The log is in memory: it holds the newest runs and is empty
  after a restart. The server's run trace keeps every run.
-->
<script lang="ts">
	import PageHeader from '$lib/page/PageHeader.svelte';
	import ReadError from '$lib/page/ReadError.svelte';
	import { SENT, runColumns, toRow } from '$lib/runs/rows';
	import DataTable from '$lib/table/DataTable.svelte';

	import { RUNS } from './+page';

	let { data } = $props();

	const rows = $derived(data.runs.ok ? data.runs.value.records.map(toRow) : []);
	const columns = $derived(runColumns(data.readAt));
</script>

<svelte:head><title>Runs · ScheduleZero</title></svelte:head>

<PageHeader
	title="Runs"
	subtitle="Each run's times, newest first: due, sent, acknowledged and finished by the server's clock, and the handler's own start and end."
	dependency={RUNS}
	everyMs={10_000}
	readAt={data.runs.ok ? data.readAt : undefined}
/>

{#if data.runs.ok}
	<DataTable
		label="Runs"
		{columns}
		{rows}
		rowId={(row) => row.id}
		noun={['run', 'runs']}
		sortBy={SENT}
		sortDescending
		empty="No run since the server started. A run appears when a schedule fires or a job is run now."
	/>
{:else}
	<ReadError what="The runs" reason={data.runs.reason} />
{/if}
