/** Helpers for GRN -> More -> Create FG Stock popup and payload generation. */

function pad2(value) {
	return String(value).padStart(2, "0")
}

function todayIso() {
	const now = new Date()
	return `${now.getFullYear()}-${pad2(now.getMonth() + 1)}-${pad2(now.getDate())}`
}

function nowTimeIso() {
	const now = new Date()
	return `${pad2(now.getHours())}:${pad2(now.getMinutes())}:${pad2(now.getSeconds())}`
}

function sortedAttrKey(attributes) {
	return Object.keys(attributes || {})
		.sort()
		.map((key) => `${key}=${attributes[key] ?? ""}`)
		.join("|")
}

/** Extract autofilled positive-qty FG Stock rows from GRN receivable groups and loose piece groups. */
export function extractGrnFgStockItems(itemGroups = [], loosePieceGroups = [], defaultLot = "") {
	const merged = new Map()
	for (const group of [...(itemGroups || []), ...(loosePieceGroups || [])]) {
		for (const entry of group?.items || []) {
			const values = entry?.values || {}
			const hasPrimary = Boolean(
				entry?.primary_attribute && !("default" in values) && Object.keys(values).length,
			)
			const cells = hasPrimary
				? Object.entries(values)
				: [["default", values.default]]

			for (const [primaryValue, cell] of cells) {
				const qty = Number(cell?.qty || 0)
				if (!(qty > 0)) continue
				const attributes = {
					...(entry?.attributes || {}),
					...(hasPrimary ? { [entry.primary_attribute]: primaryValue } : {}),
				}
				const lot = entry?.dimensions?.lot || defaultLot || ""
				const receivedType = entry?.dimensions?.received_type || ""
				const item = entry?.name || ""
				const itemVariant = cell?.item_variant || ""
				const key = `${itemVariant || item}::${sortedAttrKey(attributes)}::${lot}::${receivedType}`
				const existing = merged.get(key)
				if (existing) {
					existing.qty = Math.round((existing.qty + qty) * 1000) / 1000
				} else {
					const attrSummary = Object.values(attributes).filter(Boolean)
					merged.set(key, {
						key,
						item,
						item_variant: itemVariant,
						label: [item || itemVariant, ...attrSummary].filter(Boolean).join(" · "),
						attributes,
						lot,
						received_type: receivedType,
						uom: entry?.default_uom || entry?.uom || "",
						rate: Number(cell?.rate || 0),
						qty,
					})
				}
			}
		}
	}
	return [...merged.values()]
}

export function buildFgStockDefaults({ form = {}, itemGroups = [], loosePieceGroups = [], savedPayload = null, user = "" } = {}) {
	const autofilledItems = extractGrnFgStockItems(itemGroups, loosePieceGroups, form.lot || "")
	const firstLot = form.lot || autofilledItems.find((row) => row.lot)?.lot || ""
	const baseHeader = {
		warehouse: form.to_warehouse || "",
		posting_date: form.posting_date || todayIso(),
		posting_time: form.posting_time || nowTimeIso(),
		supplier: form.supplier || "",
		lot: firstLot,
		dc_number: form.dc_no || form.supplier_document_no || "",
		received_by: user || "",
		comments: "",
	}
	if (!savedPayload) {
		return { ...baseHeader, items: autofilledItems }
	}
	return {
		warehouse: savedPayload.warehouse || baseHeader.warehouse,
		posting_date: savedPayload.posting_date || baseHeader.posting_date,
		posting_time: savedPayload.posting_time || baseHeader.posting_time,
		supplier: savedPayload.supplier ?? baseHeader.supplier,
		lot: savedPayload.lot ?? baseHeader.lot,
		dc_number: savedPayload.dc_number ?? baseHeader.dc_number,
		received_by: savedPayload.received_by ?? baseHeader.received_by,
		comments: savedPayload.comments || "",
		items: (savedPayload.items || []).length
			? savedPayload.items.map((row, index) => ({
				key: `${row.item_variant || row.item || index}-${index}`,
				item: row.item || "",
				item_variant: row.item_variant || "",
				label: row.label || row.item_variant || row.item || "",
				attributes: { ...(row.attributes || {}) },
				lot: row.lot || "",
				received_type: row.received_type || "",
				uom: row.uom || "",
				rate: Number(row.rate || 0),
				qty: Number(row.qty || 0),
			}))
			: autofilledItems,
	}
}

export function canSaveFgStock(draft) {
	if (!draft) return false
	if (!(String(draft.warehouse || "").trim() && String(draft.posting_date || "").trim() && String(draft.posting_time || "").trim())) {
		return false
	}
	const items = draft.items || []
	return items.some((row) => Number(row.qty || 0) > 0) && items.every((row) => Number(row.qty || 0) >= 0)
}

export function buildFgStockPayload(draft) {
	return {
		warehouse: String(draft.warehouse || "").trim(),
		posting_date: String(draft.posting_date || "").trim(),
		posting_time: String(draft.posting_time || "").trim(),
		supplier: String(draft.supplier || "").trim(),
		lot: String(draft.lot || "").trim(),
		dc_number: String(draft.dc_number || "").trim(),
		received_by: String(draft.received_by || "").trim(),
		comments: String(draft.comments || "").trim(),
		items: (draft.items || [])
			.filter((row) => Number(row.qty || 0) > 0)
			.map((row) => ({
				item: row.item || "",
				item_variant: row.item_variant || "",
				label: row.label || row.item_variant || row.item || "",
				attributes: { ...(row.attributes || {}) },
				lot: row.lot || "",
				received_type: row.received_type || "",
				uom: row.uom || "",
				rate: Number(row.rate || 0),
				qty: Number(row.qty || 0),
			})),
	}
}
