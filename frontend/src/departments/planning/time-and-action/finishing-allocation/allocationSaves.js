import { clearedSplitRow, rowPayload } from "./finishingAllocation.js"

const EDITABLE = ["lot", "production_order", "quantity", "target", "accessory_details", "remarks"]
/** The user's fields of a row: editable values and the Start flag, plus the date when it was typed. */
const pick = (row) => ({
	...Object.fromEntries(EDITABLE.map((field) => [field, row[field]])),
	is_start_auto: row.is_start_auto,
	...(row.is_start_auto === false ? { start_date: row.start_date } : {}),
})

/**
 * Saves of the Finishing Allocation units: edits save after `delay` ms; a cleared Split Qty saves as a merge back.
 * Merges run one at a time through one queue, and a merge waits only on other units' plain saves (never on their
 * merges), so two units merging at once cannot wait on each other.
 */
export function createAllocationSaves({ units, save, merge, delay = 600 }) {
	let mergeQueue = Promise.resolve()

	/** Take the server's rows; when the user edited meanwhile, keep their order and editable values and take only computed fields. Rows the server removed are dropped. */
	function applyResult(unit, allocation, version) {
		const previous = new Set(unit.allocation.rows.map((row) => row.name))
		unit.allocation = allocation
		unit.error = ""
		if (unit.version === version) {
			unit.rows = allocation.rows.map((row) => ({ ...row }))
			return
		}
		const server = new Map(allocation.rows.map((row) => [row.name, row]))
		unit.rows = unit.rows
			.filter((row) => server.has(row.name) || !previous.has(row.name))
			.map((row) => ({ ...(server.get(row.name) || row), ...pick(row) }))
	}

	function queueSave(unit, extra = {}) {
		Object.assign(unit.extra, extra)
		unit.version += 1
		clearTimeout(unit.timer)
		unit.timer = setTimeout(() => flush(unit), delay)
	}

	/** One save of the unit (a merge when a Split Qty was cleared); a follow-up save starts when the user edited meanwhile. */
	function flush(unit) {
		clearTimeout(unit.timer)
		unit.timer = null
		if (unit.saving) return unit.inflight
		const version = unit.version
		const extra = unit.extra
		unit.extra = {}
		const cleared = clearedSplitRow(unit.allocation.rows, unit.rows)
		const request = cleared
			? enqueueMerge(unit, cleared.name)
			: save(unit.allocation, { rows: rowPayload(unit.rows), ...extra }).then((allocation) => applyResult(unit, allocation, version))
		return track(unit, request, version, "Could not save. Reload to see the latest rows.")
	}

	function track(unit, request, version, message) {
		unit.saving = true
		unit.inflight = request
			.catch((reason) => { unit.error = reason?.message || message })
			.finally(() => {
				unit.saving = unit.merging = false
				if (unit.version !== version && !unit.error && !unit.timer) flush(unit)
			})
		return unit.inflight
	}

	/** Finish any pending or running save of this unit before another call uses its modified stamp. */
	async function settle(unit) {
		while (unit.timer || unit.saving) await (unit.timer ? flush(unit) : unit.inflight)
	}

	function enqueueMerge(unit, row) {
		unit.merging = true
		const run = mergeQueue.then(() => mergeRows(unit, row))
		mergeQueue = run.catch(() => {})
		return run
	}

	/** Another unit's plain save, pending or running, finishes first; its merge (queued after this one) is not waited on. */
	async function settleSave(unit) {
		if (unit.merging) return
		if (unit.timer && !clearedSplitRow(unit.allocation.rows, unit.rows)) flush(unit)
		if (unit.saving && !unit.merging) await unit.inflight
	}

	async function mergeRows(unit, row) {
		const others = units().filter((item) => item !== unit)
		await Promise.all(others.map(settleSave))
		const version = unit.version
		const modified = Object.fromEntries(others.map((item) => [item.allocation.name, item.allocation.modified]))
		const result = await merge(unit.allocation, row, modified, rowPayload(unit.rows))
		applyResult(unit, result.allocation, version)
		for (const allocation of result.others) {
			const other = others.find((item) => item.allocation.name === allocation.name)
			if (other) applyResult(other, allocation, other.version)
		}
	}

	/** The Merge back action: this unit's pending save finishes first so the merge sees the latest rows. */
	async function mergeBack(unit, row) {
		await settle(unit)
		await track(unit, enqueueMerge(unit, row), unit.version, "Could not merge the rows back.")
	}

	return { applyResult, queueSave, flush, settle, mergeBack }
}
