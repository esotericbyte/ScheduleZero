/**
 * A state as a page shows it: a label, and the tone its pill is drawn in.
 * The tones are the table's, so a state looks the same in a table cell and
 * anywhere else.
 */

import type { Tone } from '$lib/table/columns';

export type { Tone };

export interface Status {
	label: string;
	tone: Tone;
}
