<!--
  The registered handlers, each pinged when the page reads them. A ping
  opens a socket of its own on the server, never one a running job uses.
-->
<script lang="ts">
	import { LIVENESS_COLUMN, handlerColumns, toRow } from '$lib/handlers/rows';
	import PageHeader from '$lib/page/PageHeader.svelte';
	import ReadError from '$lib/page/ReadError.svelte';
	import DataTable from '$lib/table/DataTable.svelte';

	import { HANDLERS } from './+page';

	let { data } = $props();

	const rows = $derived(data.handlers.ok ? data.handlers.value.handlers.map(toRow) : []);
	const columns = handlerColumns();
</script>

<svelte:head><title>Handlers · ScheduleZero</title></svelte:head>

<PageHeader
	title="Handlers"
	subtitle="Who runs the jobs, and whether each answers right now."
	dependency={HANDLERS}
	everyMs={15_000}
	readAt={data.handlers.ok ? new Date(data.handlers.value.checked_at) : undefined}
/>

{#if data.handlers.ok}
	<DataTable
		label="Handlers"
		{columns}
		{rows}
		rowId={(row) => row.id}
		noun={['handler', 'handlers']}
		sortBy={LIVENESS_COLUMN}
		empty="No handler has registered. A handler registers itself with the server when it starts."
	/>
{:else}
	<ReadError what="The handlers" reason={data.handlers.reason} />
{/if}
