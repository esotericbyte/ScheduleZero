<!--
  The jobs in the scheduler's store: runs that are due, and runs under way.
  A job leaves the store when its run ends; the execution log keeps the
  outcome.
-->
<script lang="ts">
	import { DUE, jobColumns, toRow } from '$lib/jobs/rows';
	import PageHeader from '$lib/page/PageHeader.svelte';
	import ReadError from '$lib/page/ReadError.svelte';
	import DataTable from '$lib/table/DataTable.svelte';

	import { JOBS } from './+page';

	let { data } = $props();

	const rows = $derived(data.jobs.ok ? data.jobs.value.jobs.map(toRow) : []);
	const columns = $derived(jobColumns(data.readAt));
</script>

<svelte:head><title>Jobs · ScheduleZero</title></svelte:head>

<PageHeader
	title="Jobs"
	subtitle="Runs that are due or under way. A run's id is the one its handler reports back."
	dependency={JOBS}
	everyMs={5_000}
	readAt={data.jobs.ok ? data.readAt : undefined}
/>

{#if data.jobs.ok}
	<DataTable
		label="Jobs"
		{columns}
		{rows}
		rowId={(row) => row.id}
		noun={['job', 'jobs']}
		sortBy={DUE}
		empty="No job is due or running. A job appears when a schedule fires, and leaves when its run ends."
	/>
{:else}
	<ReadError what="The jobs" reason={data.jobs.reason} />
{/if}
