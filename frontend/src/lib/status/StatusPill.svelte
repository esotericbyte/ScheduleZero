<!-- A state as a pill: its label, in its tone's colour. -->
<script lang="ts">
	import type { Tone } from '$lib/table/columns';

	let { tone, text }: { tone: Tone; text: string } = $props();

	// Whole class names, so the style sheet's scan finds each one.
	const PILL: Record<Tone, string> = {
		success: 'preset-tonal-success',
		progress: 'preset-tonal-primary',
		warning: 'preset-tonal-warning',
		error: 'preset-tonal-error',
		surface: 'preset-tonal-surface'
	};
</script>

<span class={['badge whitespace-nowrap', PILL[tone]]}>{text}</span>
