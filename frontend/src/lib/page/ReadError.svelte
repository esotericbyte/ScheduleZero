<!-- What a page shows in place of its data when the data could not be read. -->
<script lang="ts">
	import CircleAlert from '@lucide/svelte/icons/circle-alert';

	let { what, reason }: { what: string; reason: string } = $props();
</script>

<div class="card flex items-start gap-3 preset-tonal-error p-4" role="alert">
	<CircleAlert size={20} class="mt-0.5 shrink-0" aria-hidden="true" />
	<div>
		<p class="font-semibold">{what} could not be read.</p>
		<p class="text-sm">{reason}</p>
	</div>
</div>
