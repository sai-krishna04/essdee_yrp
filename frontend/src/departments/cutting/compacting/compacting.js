import { hasSecondaryQuantity, secondaryEntries } from "../../../engine/stock/secondaryQuantities.js"

/** Popup rows for the lot's deliverables, each with an empty quantity box. */
export function deliverableRows(deliverables) {
	return (deliverables || []).map((row) => ({ ...row, qty: null }))
}

/** Save needs a lot, both locations and at least one quantity above 0, with none negative. */
export function canSaveCompactingLot(lot, fromLocation, supplier, rows) {
	const quantities = (rows || []).map((row) => Number(row.qty) || 0)
	return Boolean(lot && fromLocation && supplier) && quantities.some((qty) => qty > 0) && quantities.every((qty) => qty >= 0)
}

/** Server payload: each deliverable's key, entered quantity and any Manage Stock secondary quantities. */
export function quantityPayload(rows) {
	return (rows || []).map((row) => {
		const secondary = row?.secondary_uoms?.mandatory?.length && hasSecondaryQuantity(row)
			? secondaryEntries(row, row.secondary_uoms)
			: undefined
		return {
			item_variant: row.item_variant,
			set_combination: row.set_combination,
			qty: Number(row.qty) || 0,
			...(secondary ? { secondary_quantities: secondary } : {}),
		}
	})
}

export function createdDetail(result) {
	return `Work Order ${result.work_order} and DC ${result.delivery_challan} created for Lot ${result.lot}.`
}

/** Deliverable rows grouped per item, with that item's attribute columns, as on the Work Order. */
export function deliverableSections(rows) {
	const sections = new Map()
	for (const row of rows || []) {
		const item = row.item || row.item_variant
		if (!sections.has(item)) sections.set(item, { item, attributes: [], rows: [] })
		const section = sections.get(item)
		for (const attribute of Object.keys(row.attributes || {})) if (!section.attributes.includes(attribute)) section.attributes.push(attribute)
		section.rows.push(row)
	}
	return [...sections.values()]
}

/** List filters: submitted or draft Work Orders made by Compacting Users; none match while there are none. */
export function compactingWorkOrderFilters(users) {
	return [["owner", "in", users?.length ? users : [""]], ["docstatus", "<", 2]]
}
