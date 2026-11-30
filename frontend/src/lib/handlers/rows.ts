/**
 * The handlers table's rows and columns, from what the API lists.
 */

import type { HandlerInfo } from '$lib/api/types';
import type { Status } from '$lib/status/tone';
import type { ColumnSpec } from '$lib/table/columns';

export interface HandlerRow {
	id: string;
	liveness: Status;
	/** Sorts the dead first, then the busy, then the live. */
	livenessRank: number;
	runsInFlight: number;
	protocol: string;
	methods: string;
	address: string;
}

const LIVENESS: Record<HandlerInfo['status'], Status & { rank: number }> = {
	Connected: { label: 'Connected', tone: 'success', rank: 2 },
	Busy: { label: 'Busy', tone: 'progress', rank: 1 },
	Disconnected: { label: 'Disconnected', tone: 'error', rank: 0 }
};

/** What the handler said of itself when it registered, in words. */
export function protocolText(protocol: number): string {
	return protocol >= 2 ? 'Acknowledges, then reports' : 'Answers with the result';
}

export function toRow(handler: HandlerInfo): HandlerRow {
	const { rank, ...liveness } = LIVENESS[handler.status];
	return {
		id: handler.id,
		liveness,
		livenessRank: rank,
		runsInFlight: handler.runs_in_flight,
		protocol: protocolText(handler.protocol),
		// `ping` is every handler's and says nothing about this one.
		methods: handler.methods.filter((method) => method !== 'ping').join(', '),
		address: handler.address ?? ''
	};
}

/** The id of the column the table opens sorted by: the dead first. */
export const LIVENESS_COLUMN = 'status';

export function handlerColumns(): ColumnSpec<HandlerRow>[] {
	return [
		{ id: 'id', header: 'Handler', value: (row) => row.id, text: (row) => row.id, kind: 'code', nowrap: true },
		{
			id: LIVENESS_COLUMN,
			header: 'Liveness',
			value: (row) => row.livenessRank,
			text: (row) => row.liveness.label,
			kind: 'status',
			tone: (row) => row.liveness.tone,
			nowrap: true
		},
		{
			id: 'runs',
			header: 'Runs in flight',
			value: (row) => row.runsInFlight,
			text: (row) => String(row.runsInFlight),
			nowrap: true
		},
		{ id: 'protocol', header: 'Protocol', value: (row) => row.protocol, text: (row) => row.protocol, nowrap: true },
		{ id: 'methods', header: 'Methods', value: (row) => row.methods || null, text: (row) => row.methods, kind: 'code' },
		{ id: 'address', header: 'Address', value: (row) => row.address || null, text: (row) => row.address, kind: 'code', nowrap: true }
	];
}
