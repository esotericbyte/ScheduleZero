<!--
  A table of rows a page describes with `ColumnSpec`s: sorted by a click on
  a column's header, searched by one box across every column, in the shell's
  scroll container so the header stays put and the page does not scroll.

  A page may give `actions`, a snippet drawn in a last column for each row,
  for the buttons that act on it.

  It is on TanStack Table, which is headless: it owns the sorted and
  filtered row models and this template owns the markup, the split the
  fleet's other operator tables use. This is the only file that imports the
  table library, so drawing these tables with another widget changes this
  file and no page.
-->
<script lang="ts" generics="Row extends RowData">
	import {
		columnFilteringFeature,
		createFilteredRowModel,
		createSortedRowModel,
		createTable,
		globalFilteringFeature,
		rowSortingFeature,
		sortFn_alphanumeric,
		sortFn_basic,
		tableFeatures,
		type ColumnDef,
		type RowData,
		type SortingState
	} from '@tanstack/svelte-table';

	import ArrowDown from '@lucide/svelte/icons/arrow-down';
	import ArrowUp from '@lucide/svelte/icons/arrow-up';
	import ChevronsUpDown from '@lucide/svelte/icons/chevrons-up-down';
	import Search from '@lucide/svelte/icons/search';
	import { TableScroll } from 'app-shell';
	import type { Snippet } from 'svelte';

	import { searchText, type ColumnSpec, type Tone } from './columns';

	// Whole class names, so the style sheet's scan finds each one.
	const PILL: Record<Tone, string> = {
		success: 'preset-tonal-success',
		warning: 'preset-tonal-warning',
		error: 'preset-tonal-error',
		surface: 'preset-tonal-surface'
	};

	interface Props {
		/** What the table holds, for assistive technology: "Schedules". */
		label: string;
		columns: ColumnSpec<Row>[];
		rows: Row[];
		rowId: (row: Row) => string;
		/** One row and several, for the count: ['schedule', 'schedules']. */
		noun: [string, string];
		/** The column the table opens sorted by, ascending. Read once. */
		sortBy?: string;
		/** What an empty table says, when no search is the reason. */
		empty?: string;
		/** The buttons that act on one row, in a last column headed `actionsLabel`. */
		actions?: Snippet<[Row]>;
		actionsLabel?: string;
	}

	let {
		label,
		columns,
		rows,
		rowId,
		noun,
		sortBy = undefined,
		empty = 'Nothing to show.',
		actions = undefined,
		actionsLabel = 'Actions'
	}: Props = $props();

	const width = $derived(columns.length + (actions ? 1 : 0));

	// svelte-ignore state_referenced_locally
	let sorting = $state<SortingState>(sortBy ? [{ id: sortBy, desc: false }] : []);
	let search = $state('');

	const features = tableFeatures({
		rowSortingFeature,
		sortedRowModel: createSortedRowModel(),
		sortFns: { alphanumeric: sortFn_alphanumeric, basic: sortFn_basic },
		// Global filtering is built on column filtering in this library.
		columnFilteringFeature,
		globalFilteringFeature,
		filteredRowModel: createFilteredRowModel()
	});

	type Def = ColumnDef<typeof features, Row, any>;

	const columnDefs = $derived<Def[]>(
		columns.map(
			(column): Def => ({
				id: column.id,
				header: column.header,
				// The sortable value, not the displayed text; a missing one is
				// `undefined` to the library, which then sorts it last.
				accessorFn: (row: Row) => column.value(row) ?? undefined,
				sortUndefined: 'last' as const,
				sortFn: (a, b, id) =>
					typeof a.getValue(id) === 'number' && typeof b.getValue(id) === 'number'
						? sortFn_basic(a, b, id)
						: sortFn_alphanumeric(a, b, id),
				meta: column
			})
		)
	);

	const table = createTable({
		features,
		get data() {
			return rows;
		},
		get columns() {
			return columnDefs;
		},
		state: {
			get sorting() {
				return sorting;
			},
			get globalFilter() {
				return search;
			}
		},
		onSortingChange: (updater) => {
			sorting = typeof updater === 'function' ? updater(sorting) : updater;
		},
		onGlobalFilterChange: (updater) => {
			search = typeof updater === 'function' ? updater(search) : updater;
		},
		// One search across every column of the row: the first column asks
		// for all of them, so each row is read once.
		globalFilterFn: (row, _id, value) => searchText(columns, row.original).includes(String(value).trim().toLowerCase()),
		getColumnCanGlobalFilter: (column) => column.id === columns[0]?.id,
		getRowId: (row) => rowId(row)
	});

	const shown = $derived(table.getRowModel().rows);
	const count = $derived(
		shown.length === rows.length
			? `${rows.length} ${rows.length === 1 ? noun[0] : noun[1]}`
			: `${shown.length} of ${rows.length} ${noun[1]}`
	);

	function specOf(meta: unknown): ColumnSpec<Row> {
		return meta as ColumnSpec<Row>;
	}
</script>

<div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
	<label class="field-group w-full max-w-sm grid-cols-[auto_1fr]">
		<div class="label preset-tonal">
			<Search size={16} aria-hidden="true" />
		</div>
		<input class="input" type="search" placeholder="Search" aria-label="Search {label}" bind:value={search} />
	</label>
	<p class="app-numeric text-sm opacity-75" role="status">{count}</p>
</div>

<TableScroll class="mt-3 rounded-container border border-surface-200-800">
	<table class="w-full text-sm" aria-label={label}>
		<thead class="bg-surface-100-900 text-left text-xs">
			{#each table.getHeaderGroups() as headerGroup (headerGroup.id)}
				<tr>
					{#each headerGroup.headers as header (header.id)}
						{@const direction = header.column.getIsSorted()}
						<th
							scope="col"
							class="px-3 py-0 font-semibold whitespace-nowrap"
							aria-sort={direction === 'asc' ? 'ascending' : direction === 'desc' ? 'descending' : undefined}
						>
							<button
								type="button"
								class="inline-flex min-h-11 items-center gap-1 rounded-base focus-visible:ring-2 focus-visible:ring-primary-500"
								onclick={header.column.getToggleSortingHandler()}
							>
								<span>{specOf(header.column.columnDef.meta).header}</span>
								{#if direction === 'asc'}
									<ArrowUp size={12} aria-hidden="true" />
								{:else if direction === 'desc'}
									<ArrowDown size={12} aria-hidden="true" />
								{:else}
									<ChevronsUpDown size={12} class="opacity-40" aria-hidden="true" />
								{/if}
							</button>
						</th>
					{/each}
					{#if actions}
						<!-- Held at the right edge, so a wide table scrolled sideways keeps its buttons in reach. -->
						<th scope="col" class="sticky right-0 border-l border-surface-200-800 bg-surface-100-900 px-3 py-0 text-right font-semibold whitespace-nowrap">
							{actionsLabel}
						</th>
					{/if}
				</tr>
			{/each}
		</thead>
		<tbody>
			{#each shown as row (row.id)}
				<tr class="border-t border-surface-200-800 hover:bg-surface-100-900">
					{#each columns as column (column.id)}
						{@const note = column.note?.(row.original)}
						<td class="px-3 py-2 align-top">
							<!-- A wrapping cell breaks anywhere, so long identifiers and JSON
							     fold; the floor keeps a narrow screen from folding it to a
							     column one character wide. -->
							<div class={column.nowrap ? 'whitespace-nowrap' : 'max-w-md min-w-64 wrap-anywhere'}>
								<!-- A span, not <code>: Skeleton draws every <code> as a filled chip. -->
								{#if column.kind === 'status'}
									<span class={['badge', PILL[column.tone?.(row.original) ?? 'surface']]}>{column.text(row.original)}</span>
								{:else}
									<span class={column.kind === 'code' ? 'font-mono text-xs' : 'app-numeric'}>{column.text(row.original)}</span>
								{/if}
								{#if note}<div class="app-numeric text-xs opacity-75">{note}</div>{/if}
							</div>
						</td>
					{/each}
					{#if actions}
						<td class="sticky right-0 border-l border-surface-200-800 bg-surface-50-950 px-2 py-1 align-top">
							<div class="flex justify-end gap-1 whitespace-nowrap">{@render actions(row.original)}</div>
						</td>
					{/if}
				</tr>
			{/each}
			{#if shown.length === 0}
				<tr>
					<td colspan={width} class="px-3 py-8 text-center opacity-75">
						{rows.length === 0 ? empty : `No ${noun[1]} match the search.`}
					</td>
				</tr>
			{/if}
		</tbody>
	</table>
</TableScroll>
