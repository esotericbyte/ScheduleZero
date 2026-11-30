<!--
  Asks before a schedule is removed, on Skeleton's `Dialog`. Removing cannot
  be undone, so the schedule is named and Cancel is the button focused first.
  Escape and a tap outside cancel too.
-->
<script lang="ts">
	import Trash2 from '@lucide/svelte/icons/trash-2';
	import { Dialog, Portal } from '@skeletonlabs/skeleton-svelte';

	interface Props {
		/** The schedule to remove, or null when the dialog is closed. */
		scheduleId: string | null;
		/** Whether the removal is under way. */
		busy: boolean;
		onconfirm: (id: string) => void;
		oncancel: () => void;
	}

	let { scheduleId, busy, onconfirm, oncancel }: Props = $props();

	let cancelButton = $state<HTMLButtonElement | null>(null);
</script>

<Dialog
	open={scheduleId !== null}
	onOpenChange={(details) => {
		if (!details.open && !busy) oncancel();
	}}
	role="alertdialog"
	initialFocusEl={() => cancelButton}
>
	<Portal>
		<Dialog.Backdrop class="fixed inset-0 z-50 bg-surface-50-950/50" />
		<Dialog.Positioner class="fixed inset-0 z-50 flex items-center justify-center p-4">
			<Dialog.Content class="card flex w-full max-w-md flex-col gap-4 bg-surface-100-900 p-5 shadow-xl">
				<Dialog.Title class="text-lg font-semibold">Remove this schedule?</Dialog.Title>
				<Dialog.Description class="text-sm">
					<span class="font-mono text-xs break-all">{scheduleId}</span> will fire no more runs and is removed
					from the store. This cannot be undone. Runs already in the history stay there.
				</Dialog.Description>
				<footer class="flex flex-wrap justify-end gap-2">
					<button
						bind:this={cancelButton}
						type="button"
						class="btn min-h-11 preset-tonal focus-visible:ring-2 focus-visible:ring-primary-500"
						disabled={busy}
						onclick={oncancel}
					>
						Cancel
					</button>
					<button
						type="button"
						class="btn min-h-11 preset-filled-error-500 focus-visible:ring-2 focus-visible:ring-primary-500"
						disabled={busy}
						onclick={() => scheduleId !== null && onconfirm(scheduleId)}
					>
						<Trash2 size={16} aria-hidden="true" />
						<span>{busy ? 'Removing…' : 'Remove'}</span>
					</button>
				</footer>
			</Dialog.Content>
		</Dialog.Positioner>
	</Portal>
</Dialog>
