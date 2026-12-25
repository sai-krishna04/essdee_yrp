import { formatSecondaryQuantities, secondaryEntries, secondaryRule, setSecondaryEntries } from "../../engine/stock/secondaryQuantities.js"

const QTY_PRECISION = 1000
const RATE_PRECISION = 10000
const roundQty = (value) => Math.round(Number(value || 0) * QTY_PRECISION) / QTY_PRECISION
const roundRate = (value) => Math.round(Number(value || 0) * RATE_PRECISION) / RATE_PRECISION
const roundAmount = (value) => Math.round(Number(value || 0) * 100) / 100

/** True when a row's item has Manage Stock Secondary UOM (`mandatory` non-empty). */
export function hasManagedDcSecondary(row) {
	return Boolean(row?.secondary_uoms?.mandatory?.length)
}

/**
 * Flatten grouped DC Completion `item_details` matrices into baseline rows.
 * Captures cell coordinates `(groupIndex, itemIndex, col)` plus original qty, unit rate, and secondary UOM.
 */
export function extractDcReceiptRows(groups, { quantityKey = "qty", includeZero = false } = {}) {
	const rows = []
	for (let groupIndex = 0; groupIndex < (groups || []).length; groupIndex += 1) {
		const group = groups[groupIndex]
		const primaryValues = group.primary_attribute_values?.length ? group.primary_attribute_values : ["default"]
		const items = group.items || []
		for (let itemIndex = 0; itemIndex < items.length; itemIndex += 1) {
			const item = items[itemIndex]
			const values = item.values || {}
			const keys = primaryValues.some((key) => key in values) ? primaryValues : Object.keys(values)
			for (const col of keys) {
				const cell = values[col]
				if (!cell || typeof cell !== "object") continue
				const rawQty = cell[quantityKey] ?? cell.delivered_quantity ?? cell.qty ?? 0
				const dcQty = roundQty(rawQty)
				if (!includeZero && !(dcQty > 0)) continue

				const dcRate = roundRate(cell.rate ?? item.rate ?? 0)
				const rawRule = cell.secondary_uoms || item.secondary_uoms || null
				const rule = rawRule?.mandatory?.length ? secondaryRule(rawRule) : null
				const dcSecondary = rule ? secondaryEntries(cell, rule).filter((entry) => roundQty(entry.qty) > 0) : []
				const dimensions = { ...(item.dimensions || {}), ...(cell.dimensions || {}) }
				const itemVariant = cell.item_variant || item.item_variant || item.name || ""
				const detailName = cell.against_id_detail || cell.detail_name || cell.row_name || cell.name || ""
				const uom = cell.uom || item.default_uom || item.uom || ""
				const stockUom = cell.stock_uom || item.stock_uom || uom
				const row = {
					key: `${groupIndex}:${itemIndex}:${col}`,
					groupIndex,
					itemIndex,
					col,
					detail_name: detailName,
					item_variant: itemVariant,
					label: `${itemVariant || item.name || "Item"}${col !== "default" ? ` · ${col}` : ""}`,
					uom,
					stock_uom: stockUom,
					conversion_factor: Number(cell.conversion_factor || item.conversion_factor || 1) || 1,
					lot: dimensions.lot || cell.lot || item.lot || "",
					received_type: dimensions.received_type || cell.received_type || item.received_type || "",
					dimensions,
					dc_qty: dcQty,
					dc_rate: dcRate,
					actual_qty: dcQty,
					dc_amount: roundAmount(dcQty * dcRate),
					actual_amount: roundAmount(dcQty * dcRate),
					secondary_uoms: rule,
					dc_secondary: dcSecondary,
					dc_secondary_display: dcSecondary.length ? formatSecondaryQuantities({ secondary_quantities: dcSecondary }) : "",
					secondary_quantities: [],
					secondary_uom: "",
					secondary_qty: 0,
				}
				if (rule) setSecondaryEntries(row, dcSecondary)
				rows.push(row)
			}
		}
	}
	return rows
}

/** Analyze one row's difference between DC qty and Actual Received qty (primary + managed secondary). */
export function evaluateDcReceiptRow(row) {
	const dcQty = roundQty(row.dc_qty)
	const actualQty = roundQty(row.actual_qty)
	const unitRate = roundRate(row.dc_rate)
	const primaryDiff = roundQty(actualQty - dcQty)
	const dcAmount = roundAmount(dcQty * unitRate)
	const actualAmount = roundAmount(actualQty * unitRate)
	let invalid = actualQty <= 0
	let extraSecondary = []
	let shortageSecondary = []
	let secondaryDiffs = []

	if (hasManagedDcSecondary(row)) {
		const dcByUom = new Map((row.dc_secondary || []).map((entry) => [entry.uom, roundQty(entry.qty)]))
		for (const entry of secondaryEntries(row, row.secondary_uoms)) {
			const actualU = roundQty(entry.qty)
			const dcU = dcByUom.get(entry.uom) || 0
			if (actualU < 0) invalid = true
			const diffU = roundQty(actualU - dcU)
			if (diffU !== 0) secondaryDiffs.push({ uom: entry.uom, diff: diffU })
			if (diffU > 0) extraSecondary.push({ uom: entry.uom, diff: diffU, dc: dcU, actual: actualU })
			if (diffU < 0) shortageSecondary.push({ uom: entry.uom, diff: diffU, dc: dcU, actual: actualU })
		}
	}

	return {
		primaryDiff,
		unitRate,
		dcAmount,
		actualAmount,
		hasPrimaryExcess: primaryDiff > 0,
		hasPrimaryShortage: primaryDiff < 0,
		hasPrimaryDifference: primaryDiff !== 0,
		extraSecondary,
		shortageSecondary,
		hasExtraSecondary: extraSecondary.length > 0,
		hasShortageSecondary: shortageSecondary.length > 0,
		hasSecondaryChanged: extraSecondary.length > 0 || shortageSecondary.length > 0,
		secondaryDiffs,
		invalid,
	}
}

/** Summarize all rows in a DC Completion comparison. */
export function summarizeDcReceiptRows(rows) {
	const list = (rows || []).map((row) => ({ row, eval: evaluateDcReceiptRow(row) }))
	const hasInvalid = list.some((entry) => entry.eval.invalid)
	const hasExtraSecondary = list.some((entry) => entry.eval.hasExtraSecondary)
	const hasShortageSecondary = list.some((entry) => entry.eval.hasShortageSecondary)
	const hasSecondaryChanged = hasExtraSecondary || hasShortageSecondary
	const hasPrimaryExcess = list.some((entry) => entry.eval.hasPrimaryExcess)
	const hasPrimaryShortage = list.some((entry) => entry.eval.hasPrimaryShortage)
	const hasPrimaryDifference = hasPrimaryExcess || hasPrimaryShortage
	const totalExcessQty = roundQty(list.reduce((sum, entry) => sum + (entry.eval.primaryDiff > 0 ? entry.eval.primaryDiff : 0), 0))
	const totalShortageQty = roundQty(list.reduce((sum, entry) => sum + (entry.eval.primaryDiff < 0 ? Math.abs(entry.eval.primaryDiff) : 0), 0))
	const extraSecondaryNotes = list.flatMap((entry) =>
		entry.eval.extraSecondary.map(
			(item) => `${entry.row.label}: +${item.diff} ${item.uom} (DC ${item.dc} → Actual ${item.actual})`,
		),
	)
	const shortageSecondaryNotes = list.flatMap((entry) =>
		entry.eval.shortageSecondary.map(
			(item) => `${entry.row.label}: ${item.diff} ${item.uom} (DC ${item.dc} → Actual ${item.actual})`,
		),
	)
	const amountNotes = list
		.filter((entry) => entry.eval.hasPrimaryDifference && entry.eval.unitRate > 0 && entry.row.actual_qty > 0)
		.map(
			(entry) =>
				`${entry.row.label}: ₹${Number(entry.eval.dcAmount).toFixed(2)} → ₹${Number(entry.eval.actualAmount).toFixed(2)} (@ ₹${Number(entry.eval.unitRate).toFixed(2)})`,
		)
	return {
		hasInvalid,
		hasExtraSecondary,
		hasShortageSecondary,
		hasSecondaryChanged,
		hasPrimaryExcess,
		hasPrimaryShortage,
		hasPrimaryDifference,
		totalExcessQty,
		totalShortageQty,
		extraSecondaryNotes,
		shortageSecondaryNotes,
		amountNotes,
		canPostWeightExcess: !hasInvalid && hasPrimaryDifference && !hasSecondaryChanged,
	}
}

/** Compare edited DC Completion `currentGroups` against the original `baselineRows` loaded from the DC. */
export function compareDcCompletionGroups(baselineRows, currentGroups) {
	const merged = (baselineRows || []).map((base) => {
		const cell = currentGroups?.[base.groupIndex]?.items?.[base.itemIndex]?.values?.[base.col]
		const actualQty = cell ? roundQty(cell.qty) : 0
		const row = {
			...base,
			actual_qty: actualQty,
			dc_amount: roundAmount(base.dc_qty * base.dc_rate),
			actual_amount: roundAmount(actualQty * base.dc_rate),
			secondary_quantities: [],
			secondary_uom: "",
			secondary_qty: 0,
		}
		if (hasManagedDcSecondary(row)) {
			const actualSec = cell ? secondaryEntries(cell, row.secondary_uoms) : []
			setSecondaryEntries(row, actualSec)
		}
		return row
	})
	return {
		rows: merged,
		summary: summarizeDcReceiptRows(merged),
	}
}
