<!--
  Adds a schedule, on Skeleton's `Dialog`. The handler and method choices
  are the registry's, read each time the dialog opens; the trigger is an
  interval, a cron expression or one date; and the three settings that say
  what happens to a late, a missed or a clashing run are always sent.

  What the form sends is built by `buildScheduleRequest` in `form.ts`; this
  file only holds the inputs and shows the messages.
-->
<script lang="ts">
	import CircleAlert from '@lucide/svelte/icons/circle-alert';
	import Plus from '@lucide/svelte/icons/plus';
	import X from '@lucide/svelte/icons/x';
	import { Dialog, Portal, SegmentedControl } from '@skeletonlabs/skeleton-svelte';
	import type { Read } from 'app-shell';

	import { addSchedule, readHandlers } from '$lib/api/client';
	import type { HandlerListResponse } from '$lib/api/types';

	import {
		CRON_FIELDS,
		INTERVAL_UNITS,
		buildScheduleRequest,
		chooseHandler,
		emptyForm,
		methodsOf,
		type FormErrors,
		type TriggerKind
	} from './form';

	interface Props {
		open?: boolean;
		/** Called with the new schedule's id once the server has stored it. */
		onadded: (id: string) => void;
	}

	let { open = $bindable(false), onadded }: Props = $props();

	let form = $state(emptyForm());
	let errors = $state<FormErrors>({});
	let refused = $state<string | null>(null);
	let saving = $state(false);
	let handlers = $state<Read<HandlerListResponse> | null>(null);

	const handlerList = $derived(handlers?.ok ? handlers.value.handlers : []);
	const methods = $derived(methodsOf(handlerList, form.handlerId));

	const TRIGGERS: { value: TriggerKind; label: string }[] = [
		{ value: 'interval', label: 'Every' },
		{ value: 'cron', label: 'Cron' },
		{ value: 'date', label: 'Once' }
	];

	const CRON_LABELS: Record<(typeof CRON_FIELDS)[number], string> = {
		minute: 'Minute',
		hour: 'Hour',
		day: 'Day of month',
		month: 'Month',
		day_of_week: 'Day of week'
	};

	// A fresh form and a fresh read of the registry each time it opens.
	$effect(() => {
		if (open) {
			form = emptyForm();
			errors = {};
			refused = null;
			handlers = null;
			readHandlers().then((read) => {
				handlers = read;
				if (read.ok && read.value.handlers.length === 1) {
					form = chooseHandler(form, read.value.handlers, read.value.handlers[0].id);
				}
			});
		}
	});

	function close() {
		if (!saving) open = false;
	}

	async function submit(event: SubmitEvent) {
		event.preventDefault();
		refused = null;
		const built = buildScheduleRequest(form);
		if (!built.ok) {
			errors = built.errors;
			return;
		}
		errors = {};
		saving = true;
		const result = await addSchedule(built.request);
		saving = false;
		if (result.ok) {
			open = false;
			onadded(result.value.job_id);
		} else {
			refused = result.reason;
		}
	}

	const field = 'flex flex-col gap-1 text-sm';
	const message = 'text-xs text-error-700-300';
</script>

{#snippet fieldError(text: string | undefined)}
	{#if text}<span class={message}>{text}</span>{/if}
{/snippet}

<Dialog {open} onOpenChange={(details) => (details.open ? (open = true) : close())}>
	<Portal>
		<Dialog.Backdrop class="fixed inset-0 z-50 bg-surface-50-950/50" />
		<Dialog.Positioner class="fixed inset-0 z-50 flex items-center justify-center p-4">
			<Dialog.Content class="card flex max-h-[90dvh] w-full max-w-2xl flex-col gap-4 bg-surface-100-900 p-5 shadow-xl">
				<header class="flex items-center justify-between gap-2">
					<Dialog.Title class="text-lg font-semibold">Add a schedule</Dialog.Title>
					<Dialog.CloseTrigger
						class="btn-icon min-h-11 min-w-11 hover:preset-tonal focus-visible:ring-2 focus-visible:ring-primary-500"
						aria-label="Close"
						disabled={saving}
					>
						<X size={18} />
					</Dialog.CloseTrigger>
				</header>

				<form id="add-schedule" class="flex min-h-0 flex-col gap-5 overflow-y-auto pr-1" novalidate onsubmit={submit}>
					<fieldset class="grid gap-3 sm:grid-cols-2">
						<legend class="mb-2 text-sm font-semibold">What runs</legend>
						<label class={field}>
							<span>Handler</span>
							<select
								class="select min-h-11"
								value={form.handlerId}
								disabled={!handlers?.ok}
								aria-invalid={errors.handlerId ? true : undefined}
								onchange={(event) => (form = chooseHandler(form, handlerList, event.currentTarget.value))}
							>
								<option value="" disabled>
									{handlers === null ? 'Reading the registry…' : handlerList.length ? 'Choose a handler' : 'No handler is registered'}
								</option>
								{#each handlerList as handler (handler.id)}
									<option value={handler.id}>
										{handler.id}{handler.status === 'Connected' ? '' : ' (not answering)'}
									</option>
								{/each}
							</select>
							{@render fieldError(errors.handlerId)}
						</label>
						<label class={field}>
							<span>Method</span>
							<select
								class="select min-h-11"
								bind:value={form.method}
								disabled={methods.length === 0}
								aria-invalid={errors.method ? true : undefined}
							>
								<option value="" disabled>{form.handlerId ? 'Choose a method' : 'Choose a handler first'}</option>
								{#each methods as method (method)}
									<option value={method}>{method}</option>
								{/each}
							</select>
							{@render fieldError(errors.method)}
						</label>
						{#if handlers && !handlers.ok}
							<p class="text-sm {message} sm:col-span-2" role="alert">The registry could not be read: {handlers.reason}</p>
						{/if}
						<label class="{field} sm:col-span-2">
							<span>Parameters <span class="opacity-70">(a JSON object)</span></span>
							<textarea
								class="textarea min-h-20 font-mono text-xs"
								rows="3"
								spellcheck="false"
								bind:value={form.params}
								aria-invalid={errors.params ? true : undefined}
							></textarea>
							{@render fieldError(errors.params)}
						</label>
						<label class="{field} sm:col-span-2">
							<span>Schedule id <span class="opacity-70">(optional; made up from the handler and method if empty)</span></span>
							<input class="input min-h-11 font-mono text-xs" type="text" autocomplete="off" bind:value={form.scheduleId} />
						</label>
					</fieldset>

					<fieldset class="flex flex-col gap-3">
						<legend class="mb-2 text-sm font-semibold">When it runs</legend>
						<SegmentedControl
							value={form.trigger}
							onValueChange={(details) => {
								if (details.value) form.trigger = details.value as TriggerKind;
							}}
						>
							<SegmentedControl.Label class="sr-only">Trigger</SegmentedControl.Label>
							<SegmentedControl.Control>
								<SegmentedControl.Indicator />
								{#each TRIGGERS as trigger (trigger.value)}
									<SegmentedControl.Item value={trigger.value} class="min-h-11 min-w-20">
										<SegmentedControl.ItemText>{trigger.label}</SegmentedControl.ItemText>
										<SegmentedControl.ItemHiddenInput />
									</SegmentedControl.Item>
								{/each}
							</SegmentedControl.Control>
						</SegmentedControl>

						{#if form.trigger === 'interval'}
							<div class="grid grid-cols-2 gap-3 sm:grid-cols-5">
								{#each INTERVAL_UNITS as unit (unit)}
									<label class={field}>
										<span class="capitalize">{unit}</span>
										<input
											class="input min-h-11"
											type="number"
											min="0"
											step="any"
											inputmode="decimal"
											bind:value={form.interval[unit]}
											aria-invalid={errors.interval ? true : undefined}
										/>
									</label>
								{/each}
							</div>
							{@render fieldError(errors.interval)}
						{:else if form.trigger === 'cron'}
							<div class="grid grid-cols-2 gap-3 sm:grid-cols-3">
								{#each CRON_FIELDS as name (name)}
									<label class={field}>
										<span>{CRON_LABELS[name]}</span>
										<input
											class="input min-h-11 font-mono text-xs"
											type="text"
											autocomplete="off"
											spellcheck="false"
											bind:value={form.cron[name]}
											aria-invalid={errors.cron ? true : undefined}
										/>
									</label>
								{/each}
								<label class={field}>
									<span>Time zone</span>
									<input
										class="input min-h-11"
										type="text"
										autocomplete="off"
										placeholder="Server's own"
										bind:value={form.cron.timezone}
									/>
								</label>
							</div>
							<p class="text-xs opacity-75">
								Each field takes a number or an expression such as <span class="font-mono">*/15</span>,
								<span class="font-mono">1-5</span> or <span class="font-mono">mon-fri</span>. An empty field is left out.
							</p>
							{@render fieldError(errors.cron)}
						{:else}
							<label class="{field} max-w-xs">
								<span>Run at <span class="opacity-70">(your time)</span></span>
								<input
									class="input min-h-11"
									type="datetime-local"
									step="1"
									bind:value={form.runDate}
									aria-invalid={errors.runDate ? true : undefined}
								/>
								{@render fieldError(errors.runDate)}
							</label>
						{/if}

						{#if form.trigger !== 'date'}
							<label class="{field} max-w-xs">
								<span>First run from <span class="opacity-70">(optional; your time)</span></span>
								<input
									class="input min-h-11"
									type="datetime-local"
									step="1"
									bind:value={form.startTime}
									aria-invalid={errors.startTime ? true : undefined}
								/>
								{@render fieldError(errors.startTime)}
							</label>
						{/if}
					</fieldset>

					<fieldset class="grid gap-3 sm:grid-cols-3">
						<legend class="mb-2 text-sm font-semibold">Late, missed and clashing runs</legend>
						<label class={field}>
							<span>Late by at most <span class="opacity-70">(seconds)</span></span>
							<input
								class="input min-h-11"
								type="number"
								min="0"
								step="any"
								inputmode="decimal"
								placeholder="No limit"
								bind:value={form.misfireGrace}
								aria-invalid={errors.misfireGrace ? true : undefined}
							/>
							{@render fieldError(errors.misfireGrace)}
						</label>
						<label class={field}>
							<span>Several runs missed</span>
							<select class="select min-h-11" bind:value={form.coalesce}>
								<option value="latest">Run the latest once</option>
								<option value="earliest">Run the earliest once</option>
								<option value="all">Run every one</option>
							</select>
						</label>
						<label class={field}>
							<span>The id is taken</span>
							<select class="select min-h-11" bind:value={form.conflict}>
								<option value="exception">Refuse</option>
								<option value="replace">Replace it</option>
								<option value="do_nothing">Keep it, add nothing</option>
							</select>
						</label>
					</fieldset>
				</form>

				{#if refused}
					<div class="card flex items-start gap-3 preset-tonal-error p-3 text-sm" role="alert">
						<CircleAlert size={18} class="mt-0.5 shrink-0" aria-hidden="true" />
						<p>The schedule was not added: {refused}</p>
					</div>
				{/if}

				<footer class="flex flex-wrap justify-end gap-2">
					<button
						type="button"
						class="btn min-h-11 preset-tonal focus-visible:ring-2 focus-visible:ring-primary-500"
						disabled={saving}
						onclick={close}
					>
						Cancel
					</button>
					<button
						type="submit"
						form="add-schedule"
						class="btn min-h-11 preset-filled-primary-500 focus-visible:ring-2 focus-visible:ring-primary-500"
						disabled={saving}
					>
						<Plus size={16} aria-hidden="true" />
						<span>{saving ? 'Adding…' : 'Add schedule'}</span>
					</button>
				</footer>
			</Dialog.Content>
		</Dialog.Positioner>
	</Portal>
</Dialog>
