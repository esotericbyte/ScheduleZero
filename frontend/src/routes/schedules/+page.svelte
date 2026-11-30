<!--
  The schedules in the scheduler's store, and what can be done to them:
  pause and resume, run now, remove (after a confirming dialog), and add.

  The list is read when the page opens, on Refresh, after every action, and
  every thirty seconds while the tab is in view, so "next run" does not go
  stale under an operator who leaves the page open.
-->
<script lang="ts">
	import { invalidate } from '$app/navigation';
	import CircleAlert from '@lucide/svelte/icons/circle-alert';
	import CircleCheck from '@lucide/svelte/icons/circle-check';
	import Pause from '@lucide/svelte/icons/pause';
	import Play from '@lucide/svelte/icons/play';
	import Plus from '@lucide/svelte/icons/plus';
	import RefreshCw from '@lucide/svelte/icons/refresh-cw';
	import Trash2 from '@lucide/svelte/icons/trash-2';
	import X from '@lucide/svelte/icons/x';
	import Zap from '@lucide/svelte/icons/zap';
	import type { Read } from 'app-shell';

	import { pauseSchedule, removeSchedule, resumeSchedule, runScheduleNow } from '$lib/api/client';
	import { formatDateTime } from '$lib/format';
	import AddScheduleDialog from '$lib/schedules/AddScheduleDialog.svelte';
	import RemoveDialog from '$lib/schedules/RemoveDialog.svelte';
	import { NEXT_RUN, scheduleColumns, toRow, type ScheduleRow } from '$lib/schedules/rows';
	import DataTable from '$lib/table/DataTable.svelte';

	import { SCHEDULES } from './+page';

	const REFRESH_EVERY_MS = 30_000;

	let { data } = $props();

	const rows = $derived(data.schedules.ok ? data.schedules.value.schedules.map(toRow) : []);
	const columns = $derived(scheduleColumns(data.readAt));

	let refreshing = $state(false);
	/** The schedule an action is under way on, so its buttons wait. */
	let busy = $state<string | null>(null);
	let removing = $state<string | null>(null);
	let adding = $state(false);
	let notice = $state<{ ok: boolean; text: string } | null>(null);

	async function refresh() {
		if (refreshing) return;
		refreshing = true;
		try {
			await invalidate(SCHEDULES);
		} finally {
			refreshing = false;
		}
	}

	/** Do one action on one schedule, say how it went, and read the list again. */
	async function act<T>(id: string, action: () => Promise<Read<T>>, done: string, failed: string) {
		if (busy) return;
		busy = id;
		const result = await action();
		notice = result.ok ? { ok: true, text: done } : { ok: false, text: `${failed}: ${result.reason}` };
		await refresh();
		busy = null;
	}

	const pause = (row: ScheduleRow) =>
		act(row.id, () => pauseSchedule(row.id), `Paused ${row.id}.`, `${row.id} was not paused`);

	const resume = (row: ScheduleRow) =>
		act(row.id, () => resumeSchedule(row.id), `Resumed ${row.id}.`, `${row.id} was not resumed`);

	const runNow = (row: ScheduleRow) =>
		act(
			row.id,
			() => runScheduleNow(row.id),
			`A run of ${row.id} was handed to the scheduler. It is in the run history under the schedule's id.`,
			`${row.id} was not run`
		);

	async function remove(id: string) {
		await act(id, () => removeSchedule(id), `Removed ${id}.`, `${id} was not removed`);
		removing = null;
	}

	async function added(id: string) {
		notice = { ok: true, text: `Added ${id}.` };
		await refresh();
	}

	$effect(() => {
		const timer = setInterval(() => {
			if (document.visibilityState === 'visible') void refresh();
		}, REFRESH_EVERY_MS);
		return () => clearInterval(timer);
	});

	// Icon buttons at least 44 px square, so a finger on a tablet finds them.
	const iconButton =
		'btn-icon min-h-11 min-w-11 hover:preset-tonal focus-visible:ring-2 focus-visible:ring-primary-500 disabled:opacity-40';
</script>

<svelte:head><title>Schedules · ScheduleZero</title></svelte:head>

<header class="mb-4 flex flex-wrap items-end justify-between gap-x-6 gap-y-2">
	<div>
		<h1 class="h3">Schedules</h1>
		<p class="text-sm opacity-75">What the scheduler will run, and when it runs next.</p>
	</div>
	<div class="flex flex-wrap items-center gap-3">
		{#if data.schedules.ok}
			<p class="app-numeric text-xs opacity-75">Read {formatDateTime(data.readAt)}</p>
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
		<button
			type="button"
			class="btn min-h-11 preset-filled-primary-500 focus-visible:ring-2 focus-visible:ring-primary-500"
			onclick={() => (adding = true)}
		>
			<Plus size={16} aria-hidden="true" />
			<span>Add schedule</span>
		</button>
	</div>
</header>

<div aria-live="polite">
	{#if notice}
		<div
			class={['card mb-3 flex items-center gap-3 px-3 py-1 text-sm', notice.ok ? 'preset-tonal-success' : 'preset-tonal-error']}
		>
			{#if notice.ok}
				<CircleCheck size={18} class="shrink-0" aria-hidden="true" />
			{:else}
				<CircleAlert size={18} class="shrink-0" aria-hidden="true" />
			{/if}
			<p class="flex-1 wrap-anywhere">{notice.text}</p>
			<button type="button" class={iconButton} aria-label="Dismiss" onclick={() => (notice = null)}>
				<X size={16} aria-hidden="true" />
			</button>
		</div>
	{/if}
</div>

{#if data.schedules.ok}
	<DataTable
		label="Schedules"
		{columns}
		{rows}
		rowId={(row) => row.id}
		noun={['schedule', 'schedules']}
		sortBy={NEXT_RUN}
		empty="No schedule is in the store. Add one with Add schedule."
	>
		{#snippet actions(row)}
			{@const waiting = busy !== null}
			{#if row.paused}
				<button
					type="button"
					class={iconButton}
					title="Resume"
					aria-label="Resume {row.id}"
					disabled={waiting}
					onclick={() => resume(row)}
				>
					<Play size={18} aria-hidden="true" />
				</button>
			{:else}
				<button
					type="button"
					class={iconButton}
					title="Pause"
					aria-label="Pause {row.id}"
					disabled={waiting}
					onclick={() => pause(row)}
				>
					<Pause size={18} aria-hidden="true" />
				</button>
			{/if}
			<button
				type="button"
				class={iconButton}
				title="Run now"
				aria-label="Run {row.id} now"
				disabled={waiting}
				onclick={() => runNow(row)}
			>
				<Zap size={18} aria-hidden="true" />
			</button>
			<button
				type="button"
				class="{iconButton} text-error-700-300"
				title="Remove"
				aria-label="Remove {row.id}"
				disabled={waiting}
				onclick={() => (removing = row.id)}
			>
				<Trash2 size={18} aria-hidden="true" />
			</button>
		{/snippet}
	</DataTable>
{:else}
	<div class="card flex items-start gap-3 preset-tonal-error p-4" role="alert">
		<CircleAlert size={20} class="mt-0.5 shrink-0" aria-hidden="true" />
		<div>
			<p class="font-semibold">The schedules could not be read.</p>
			<p class="text-sm">{data.schedules.reason}</p>
		</div>
	</div>
{/if}

<RemoveDialog scheduleId={removing} busy={busy !== null && busy === removing} onconfirm={remove} oncancel={() => (removing = null)} />

<AddScheduleDialog bind:open={adding} onadded={added} />
