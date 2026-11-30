<!-- The health check's verdicts, one card each. -->
<script lang="ts">
	import StatusPill from '$lib/status/StatusPill.svelte';

	import type { Check } from './panel';

	let { checks }: { checks: Check[] } = $props();
</script>

<ul class="grid grid-cols-1 gap-3 sm:grid-cols-3" aria-label="Health checks">
	{#each checks as check (check.label)}
		<li class="card flex items-center justify-between gap-3 border border-surface-200-800 p-4" data-check={check.label}>
			<span class="text-sm font-semibold">{check.label}</span>
			<StatusPill tone={check.status.tone} text={check.status.label} />
		</li>
	{/each}
</ul>
