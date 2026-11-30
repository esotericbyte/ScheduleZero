/**
 * What a page tells a table about one of its columns. The page describes
 * the column; `DataTable.svelte` is the only file that knows which table
 * library draws it.
 */

/** The colour a status pill is drawn in. */
export type Tone = 'success' | 'progress' | 'warning' | 'error' | 'surface';

/** A value a column sorts by. A missing one sorts last in both directions. */
export type SortValue = string | number | null;

export interface ColumnSpec<Row> {
	id: string;
	header: string;
	/** The value the column sorts by, which is not always the text it shows. */
	value: (row: Row) => SortValue;
	/** The text the cell shows. */
	text: (row: Row) => string;
	/** A second, quieter line under the text, when there is one. */
	note?: (row: Row) => string;
	/**
	 * How the text is set: prose, an identifier in a fixed-width face, or a
	 * status shown as a pill in the colour `tone` names.
	 */
	kind?: 'text' | 'code' | 'status';
	tone?: (row: Row) => Tone;
	/** Keep the cell on one line. */
	nowrap?: boolean;
}

/** Every text a row shows, lower-cased, for the table's one search box. */
export function searchText<Row>(columns: ColumnSpec<Row>[], row: Row): string {
	return columns
		.map((column) => column.text(row))
		.join('\n')
		.toLowerCase();
}
