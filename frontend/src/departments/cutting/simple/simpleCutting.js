/** Pure helpers for the Simple Cutting Lot page. */

const PRECISION = 1000
const round = (value) => Math.round(Number(value || 0) * PRECISION) / PRECISION
const unique = (values) => [...new Set(values.filter(Boolean))]

export const ENTRY_UOMS = ["Piece", "Dozen"]

/** Pieces for `qty` entered in `uom` ("Piece" or "Dozen"). */
export function toPieces(qty, uom) {
	const value = Number(qty || 0)
	return uom === "Dozen" ? value * 12 : value
}

/** Panel names ticked when the New Entry dialog opens: all of them. */
export function defaultPanels(panels) {
	return (panels || []).map((row) => row.panel)
}

export function canCancelEntry(entry) {
	return Boolean(entry?.can_cancel)
}

/** Totals line of the New Entry dialog: pieces, bundles (size × panel) and GRN panel pieces. */
export function entryTotals(quantities, uom, panels, tickedPanels) {
	const sizes = Object.values(quantities || {}).map((qty) => toPieces(qty, uom)).filter((pieces) => pieces > 0)
	const pieces = sizes.reduce((total, value) => total + value, 0)
	const ticked = (panels || []).filter((row) => (tickedPanels || []).includes(row.panel))
	const panelQuantity = ticked.reduce((total, row) => total + Number(row.quantity || 0), 0)
	return { pieces, bundles: sizes.length * ticked.length, panelPieces: pieces * panelQuantity }
}

/** `sizes` argument of `create_simple_entry`: sizes with a positive qty, in the chosen uom. */
export function entrySizes(sizes, quantities) {
	return (sizes || []).map((size) => ({ size, qty: Number(quantities?.[size] || 0) })).filter((row) => row.qty > 0)
}

/** Editable Lot Transfer rows: the server balance prefilled as qty. */
export function lotTransferRows(serverRows) {
	return (serverRows || []).map((row) => ({ ...row, balance: Number(row.qty || 0), qty: Number(row.qty || 0) }))
}

/** `rows` argument of `make_lot_transfer`: only qty comes from the edited rows; rows with qty 0 are skipped. */
export function lotTransferPayload(rows, serverRows) {
	return (serverRows || [])
		.map((row, index) => ({ item: row.item, warehouse: row.warehouse, received_type: row.received_type, qty: Number(rows?.[index]?.qty || 0) }))
		.filter((row) => row.qty > 0)
}

/** A plain click on a row link opens it with list navigation; Ctrl/Cmd/Shift-click keeps the browser's new tab. */
export function followListLink(event, open) {
	if (event.ctrlKey || event.metaKey || event.shiftKey || event.button) {
		event.stopPropagation()
		return
	}
	event.preventDefault()
	event.stopPropagation()
	open()
}

/** List filter for the Simple Cutting Work Orders: the unit's own orders and the stitching orders of its lots. */
export function simpleWorkOrderFilters(workOrders) {
	return [["name", "in", (workOrders || []).map((row) => row.name)]]
}

/** List navigation snapshot of a Simple Cutting list, so its pages step through `names` in list order. */
export function listedSnapshot(route, doctype, names, index) {
	return {
		sourceRouteName: route.name,
		sourceFullPath: route.fullPath,
		doctype,
		names,
		globalIndex: index,
		pageSize: Math.max(names.length, 1),
		total: names.length,
	}
}

/** Ordered − cut per colour × size, from the Order tab rows. */
export function balanceToCut(order) {
	return (order?.rows || []).map((row) => ({
		colour: row.colour,
		values: Object.fromEntries(Object.entries(row.values || {}).map(([size, value]) => [size, round(Number(value?.qty || 0) - Number(value?.cut_qty || 0))])),
	}))
}

/** Backend summary groups in the shape `WorkOrderItemMatrix` reads, with explicit stages. */
export function summaryMatrixGroups(summary, lot) {
	return (summary?.groups || []).map((group) => ({
		key: group.key,
		kind: group.kind,
		stages: (group.stages || []).map((stage) => [stage.key, stage.label]),
		subtitle: group.subtitle,
		fraction_digits: group.kind === "fabric" ? 2 : null,
		attributes: [group.identity_label],
		primary_attribute_values: group.columns || [],
		items: (group.rows || []).map((row) => ({ name: group.title, lot, attributes: { [group.identity_label]: row.identity }, values: row.values || {}, totals: row.totals || {} })),
	}))
}

/** Cloth, colour and dia choices for a fabric row, narrowed by what is already picked. */
export function fabricChoices(options, row = {}) {
	const list = options || []
	const forCloth = list.filter((option) => option.cloth_type === row.cloth_type)
	return {
		cloths: unique(list.map((option) => option.cloth_type)),
		colours: unique(forCloth.map((option) => option.colour)),
		dias: unique(forCloth.filter((option) => !row.colour || option.colour === row.colour).map((option) => option.dia)),
	}
}

/** Close Cutting rows with Fabric used prefilled as Used in entries + Balance at unit. */
export function closeRows(rows) {
	return (rows || []).map((row) => ({ ...row, used: round(Number(row.used_in_entries || 0) + Number(row.balance_at_unit || 0)) }))
}

/** Written off now, back to pending and validity of one Close Cutting row. */
export function closeRowResult(row) {
	const used = Number(row.used || 0)
	return {
		writtenOff: round(used - Number(row.used_in_entries || 0)),
		backToPending: round(Number(row.delivered || 0) - used),
		invalid: used < Number(row.used_in_entries || 0),
	}
}

const LOT_STATUS_TONES = { Cutting: "warning", Closed: "success" }

export function lotStatusTone(status) {
	return LOT_STATUS_TONES[status] || "neutral"
}

/** Quantity text: "—" for no value, else en-IN grouping with `digits` fixed decimals when given. */
export function formatNumber(value, digits = null) {
	if (value === null || value === undefined || value === "") return "—"
	const options = digits === null ? { maximumFractionDigits: 3 } : { minimumFractionDigits: digits, maximumFractionDigits: digits }
	return Number(value).toLocaleString("en-IN", options)
}

/** New Work Order defaults: the supplier when the user has exactly one unit. */
export function newWorkOrderDefaults(units) {
	return units?.length === 1 ? { supplier: units[0].name } : {}
}

/** New Entry Work Order: the newest open one with fabric delivered, else the newest open one. */
export function defaultEntryWorkOrder(workOrders) {
	const open = (workOrders || []).filter((row) => (row.open_status || "Open") === "Open")
	return (open.find((row) => row.has_fabric_delivered) || open[0])?.name || ""
}

/** Add Lot needs a lot, a unit and a rate above 0. */
export function canCreateLotWorkOrder(lot, supplier, rate) {
	return Boolean(lot && supplier && Number(rate) > 0)
}

/** Warning for a picked Add Lot row whose Item Production Detail is not Approved, else "". */
export function ipdWarning(row) {
	if (!row || row.ipd_status === "Approved") return ""
	return `Item Production Detail ${row.production_detail} is not Approved (status: ${row.ipd_status}). The Work Order cannot be created until it is approved.`
}

/** Picker rows for Add Lot: the item, flagged when its Item Production Detail is not Approved. */
export function addableLotOptions(rows) {
	return (rows || []).map((row) => ({ ...row, description: ipdWarning(row) ? `${row.description} · IPD ${row.ipd_status}` : row.description }))
}

/** Toast detail after Add Lot: the Work Order, its Process Cost and any cost it replaced. */
export function createdLotDetail(result) {
	const expired = result.expired_process_cost ? `, replaced ${result.expired_process_cost}` : ""
	return `${result.work_order} · Process Cost ${result.process_cost}${expired}`
}
