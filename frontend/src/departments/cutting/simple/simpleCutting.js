import { openListDocument } from "../../../router/listDocumentNavigation.js"
import { formatSecondaryQuantities, hasSecondaryQuantity, secondaryEntries, setSecondaryEntries } from "../../../engine/stock/secondaryQuantities.js"

/** Pure helpers for the Simple Cutting Lot page. */

const PRECISION = 1000
const round = (value) => Math.round(Number(value || 0) * PRECISION) / PRECISION
const unique = (values) => [...new Set(values.filter(Boolean))]

export const ENTRY_UOMS = ["Piece", "Dozen"]

/** True only when `row` carries a Manage Stock Secondary UOM rule (`mandatory` non-empty). */
export function hasManagedSecondaryUom(row) {
	return Boolean(row?.secondary_uoms?.mandatory?.length)
}

function managedSecondaryPayload(row) {
	if (!hasManagedSecondaryUom(row) || !hasSecondaryQuantity(row)) return undefined
	return secondaryEntries(row, row.secondary_uoms)
}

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

/** `sizes` argument of `create_simple_entry`: sizes with a positive qty, in the chosen uom (with managed secondary quantities when configured). */
export function entrySizes(sizes, quantities, sizeSecondary = null, pieceSecondaryRule = null) {
	return (sizes || [])
		.map((size) => {
			const qty = Number(quantities?.[size] || 0)
			if (!(qty > 0)) return null
			const row = { size, qty }
			if (pieceSecondaryRule && sizeSecondary?.[size]) {
				const secondary = managedSecondaryPayload({ ...sizeSecondary[size], secondary_uoms: pieceSecondaryRule })
				if (secondary) row.secondary_quantities = secondary
			}
			return row
		})
		.filter(Boolean)
}

/** Editable Lot Transfer rows: the server balance prefilled as qty (and managed secondary balances when present). */
export function lotTransferRows(serverRows) {
	return (serverRows || []).map((row) => {
		const next = { ...row, balance: Number(row.qty || 0), qty: Number(row.qty || 0) }
		if (hasManagedSecondaryUom(next)) {
			setSecondaryEntries(next, next.secondary_balances || [])
		}
		return next
	})
}

/** `rows` argument of `make_lot_transfer`: only qty (and managed secondary quantities) come from edited rows; rows with qty 0 are skipped. */
export function lotTransferPayload(rows, serverRows) {
	return (serverRows || [])
		.map((row, index) => {
			const edited = rows?.[index]
			const secondary = managedSecondaryPayload(edited)
			return {
				item: row.item,
				warehouse: row.warehouse,
				received_type: row.received_type,
				qty: Number(edited?.qty || 0),
				...(secondary ? { secondary_quantities: secondary } : {}),
			}
		})
		.filter((row) => row.qty > 0)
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

/** Close Cutting rows with Remaining stock starting at 0 (standard close writes off all balance at unit). */
export function closeRows(rows) {
	return (rows || []).map((row) => ({ ...row, remaining: 0, secondary_quantities: [], secondary_uom: "", secondary_qty: 0 }))
}

/** True when any Close Cutting row has Remaining stock (or remaining managed secondary qty) > 0, which auto-checks No Stock Reduce on the Work Order. */
export function closeHasRemaining(rows) {
	return (rows || []).some((row) => round(row?.remaining) > 0 || (hasManagedSecondaryUom(row) && hasSecondaryQuantity(row)))
}

/** Preview of one Close Cutting row: writes off (balance - remaining) for GRN valuation and keeps `remaining` (and remaining secondary UOM) in the unit. */
export function closeRowResult(row) {
	const balance = round(row.balance_at_unit)
	const remaining = round(row.remaining)
	let invalid = remaining < 0 || remaining > balance
	let secondaryWrittenOffDisplay = ""
	let secondaryKeptDisplay = ""
	if (hasManagedSecondaryUom(row)) {
		const balancesByUom = new Map((row.secondary_balances || []).map((entry) => [entry.uom, round(entry.qty)]))
		const keptEntries = []
		const writtenOffEntries = []
		for (const entry of secondaryEntries(row, row.secondary_uoms)) {
			const secBal = balancesByUom.get(entry.uom) || 0
			const secRem = round(entry.qty)
			if (secRem < 0 || secRem > secBal) invalid = true
			if (secRem > 0) keptEntries.push({ uom: entry.uom, qty: secRem })
			const secWriteOff = round(Math.max(secBal - secRem, 0))
			if (secWriteOff > 0) writtenOffEntries.push({ uom: entry.uom, qty: secWriteOff })
		}
		secondaryKeptDisplay = formatSecondaryQuantities({ secondary_quantities: keptEntries })
		secondaryWrittenOffDisplay = formatSecondaryQuantities({ secondary_quantities: writtenOffEntries })
	}
	const writtenOff = invalid ? 0 : round(balance - remaining)
	const keptInUnit = invalid ? 0 : remaining
	const used = round(Number(row.used_in_entries || 0) + writtenOff)
	return {
		used,
		writtenOff,
		keptInUnit,
		secondaryWrittenOffDisplay,
		secondaryKeptDisplay,
		invalid,
	}
}

export function closePayload(rows) {
	return (rows || []).map((row) => {
		const secondary = managedSecondaryPayload(row)
		return {
			deliverable_row: row.deliverable_row,
			remaining: Number(row.remaining || 0),
			...(secondary ? { secondary_quantities: secondary } : {}),
		}
	})
}

const LOT_STATUS_TONES = { Cutting: "warning", Closed: "success", "Not Started": "neutral" }

/** Cutting progress keeps its tone; a later process (e.g. Stitching) shows as info. */
export function lotStatusTone(status) {
	return LOT_STATUS_TONES[status] || (status ? "info" : "neutral")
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

/** Opens `name` from a list of `doctype` rows so its page offers back to this list and prev/next through it. */
export function openFromList(router, route, { doctype, filters, orderBy, names, name, routeName, paramName, backPath }) {
	const index = names.indexOf(name)
	const snapshot = index < 0 ? null : { sourceRouteName: String(route.name), sourceFullPath: backPath || route.fullPath, doctype, filters, sortField: "creation", sortOrder: "desc", orderBy, pageSize: names.length || 1, globalIndex: index, total: names.length }
	return openListDocument(router, { name }, snapshot, { routeName, paramName })
}

export function workOrderDisplayStatus(row) {
	return Number(row?.docstatus) === 0 ? "Draft" : row?.open_status || "Open"
}

function isoDatePart(value) {
	const text = String(value || "").trim()
	return text ? text.slice(0, 10) : ""
}

function matchesDateRange(value, fromDate, toDate) {
	if (!fromDate && !toDate) return true
	const day = isoDatePart(value)
	if (!day) return false
	if (fromDate && day < isoDatePart(fromDate)) return false
	if (toDate && day > isoDatePart(toDate)) return false
	return true
}

/** Client-side filtration for Simple Lot list rows. */
export function filterSimpleLots(lots, { search = "", status = "", unit = "", item = "", fromDate = "", toDate = "" } = {}) {
	const needle = String(search || "").trim().toLowerCase()
	return (lots || []).filter((row) => {
		if (status && row.status !== status) return false
		if (unit && !(row.suppliers || []).includes(unit)) return false
		if (item && row.item !== item) return false
		if (!matchesDateRange(row.last_entry_date, fromDate, toDate)) return false
		if (!needle) return true
		const haystack = [row.lot, row.item, ...(row.work_orders || []), ...(row.suppliers || [])]
			.filter(Boolean)
			.join(" ")
			.toLowerCase()
		return haystack.includes(needle)
	})
}

/** Client-side filtration for Simple Work Order rows (list and lot Work Orders tab). */
export function filterSimpleWorkOrders(workOrders, { search = "", process = "", supplier = "", status = "", fromDate = "", toDate = "" } = {}) {
	const needle = String(search || "").trim().toLowerCase()
	return (workOrders || []).filter((row) => {
		if (process && row.process_name !== process) return false
		if (supplier && row.supplier !== supplier) return false
		if (status && workOrderDisplayStatus(row) !== status) return false
		if (!matchesDateRange(row.posting_date || row.wo_date, fromDate, toDate)) return false
		if (!needle) return true
		const haystack = [row.name, row.lot, row.item, row.process_name, row.supplier, row.supplier_name]
			.filter(Boolean)
			.join(" ")
			.toLowerCase()
		return haystack.includes(needle)
	})
}

/** Create Work Order needs a process, both suppliers, a rate above 0, a delivery date and pieces: one above 0, none negative or above its balance; accessories none negative. */
export function canSaveProcessWorkOrder(values, pieceSections, accessorySections = []) {
	if (!(values?.process && values?.fromLocation && values?.supplier && Number(values?.rate) > 0 && values?.expectedDeliveryDate)) return false
	const pieces = gridCells(pieceSections)
	if (!pieces.some((cell) => Number(cell.qty) > 0)) return false
	if (pieces.some((cell) => Number(cell.qty) < 0 || Number(cell.qty) > Number(cell.required_qty))) return false
	return !values.makeDc || gridCells(accessorySections).every((cell) => !(Number(cell.qty) < 0))
}

function gridCells(sections) {
	return (sections || []).flatMap((section) => section.lines.flatMap((line) => Object.values(line.cells)))
}

/** One box per row on the size grid, starting at the row's `required_qty` (and managed `secondary_balances` when present), or 0 with `startAtZero`. */
export function quantityGrid(rows, primary, startAtZero = false, keep = []) {
	return deliverableGrid(rows, primary, keep).map((section) => ({
		...section,
		lines: section.lines.map((line) => ({
			...line,
			cells: Object.fromEntries(
				Object.entries(line.cells).map(([column, cellRows]) => {
					const cell = { ...cellRows[0], qty: startAtZero ? 0 : cellRows[0].required_qty }
					if (!startAtZero && hasManagedSecondaryUom(cell) && cell.secondary_balances?.length) {
						setSecondaryEntries(cell, cell.secondary_balances)
					}
					return [column, cell]
				}),
			),
		})),
	}))
}

/** The lot's cut pieces as a colour × size grid (the `colour` column always shown); each box starts at its balance. */
export function pieceGrid(pieces, primary, colour = "") {
	return quantityGrid((pieces || []).map((row) => ({ ...row, uom: "Pcs", required_qty: row.balance })), primary, false, colour ? [colour] : [])
}

export function piecePayload(sections) {
	return gridCells(sections).map((cell) => {
		const secondary = managedSecondaryPayload(cell)
		return {
			source_row: cell.source_row,
			qty: Number(cell.qty) || 0,
			...(secondary ? { secondary_quantities: secondary } : {}),
		}
	})
}

/** Accessories as a size grid starting at 0, keeping quantities (and managed secondary quantities) already typed in `previous`. */
export function accessoryGrid(rows, primary, previous = [], colour = "") {
	const typed = new Map(gridCells(previous).map((cell) => [`${cell.item_variant}|${cell.set_combination}`, cell]))
	const sections = quantityGrid(rows, primary, true, colour ? [colour] : [])
	for (const cell of gridCells(sections)) {
		const prev = typed.get(`${cell.item_variant}|${cell.set_combination}`)
		cell.qty = prev?.qty ?? 0
		if (prev?.secondary_quantities && hasManagedSecondaryUom(cell)) {
			setSecondaryEntries(cell, prev.secondary_quantities)
		}
	}
	return sections
}

export function accessoryPayload(sections) {
	return gridCells(sections).map((cell) => {
		const secondary = managedSecondaryPayload(cell)
		return {
			item_variant: cell.item_variant,
			set_combination: cell.set_combination,
			qty: Number(cell.qty) || 0,
			...(secondary ? { secondary_quantities: secondary } : {}),
		}
	})
}

/** Deliverables as a size grid per item: `primary` values become columns, the other changing attributes (and `keep` ones always) name the lines, and each cell lists its rows. */
export function deliverableGrid(rows, primary, keep = []) {
	const sections = new Map()
	for (const row of rows || []) {
		const item = row.item || row.item_variant
		if (!sections.has(item)) sections.set(item, { item, uom: row.uom || "", rows: [] })
		sections.get(item).rows.push(row)
	}
	return [...sections.values()].map((section) => {
		const names = [...new Set(section.rows.flatMap((row) => Object.keys(row.attributes || {})))].filter((name) => name !== primary).sort()
		const attributes = names.filter((name) => keep.includes(name) || new Set(section.rows.map((row) => row.attributes?.[name] ?? "")).size > 1)
		const columns = []
		const lines = new Map()
		for (const row of section.rows) {
			const column = row.attributes?.[primary] || "Qty"
			if (!columns.includes(column)) columns.push(column)
			const label = attributes.map((name) => row.attributes?.[name] || "—").join(" · ")
			if (!lines.has(label)) lines.set(label, { label, cells: {} })
			const cells = lines.get(label).cells
			cells[column] = [...(cells[column] || []), row]
		}
		return { item: section.item, uom: section.uom, attributes, columns, lines: [...lines.values()] }
	})
}

/** Unique non-empty lots from Stock Balance data rows (excluding total rows), sorted alphabetically. */
export function extractReportLots(rows) {
	return unique((rows || []).filter((row) => !row?.is_total_row).map((row) => row?.lot)).sort()
}

/** Warehouse for Reduce Stock: explicit warehouse filter, else the single warehouse shared by all data rows. */
export function resolveReportWarehouse(filterWarehouse, rows) {
	if (filterWarehouse) return filterWarehouse
	const warehouses = unique((rows || []).filter((row) => !row?.is_total_row).map((row) => row?.warehouse))
	return warehouses.length === 1 ? warehouses[0] : ""
}

/** Toggle a lot inside a selected lots list while keeping unique order. */
export function toggleLotSelection(selectedLots, lot) {
	if (!lot) return [...(selectedLots || [])]
	const list = unique(selectedLots || [])
	return list.includes(lot) ? list.filter((entry) => entry !== lot) : [...list, lot]
}

/** Rows, affected lots, uom and total quantity (plus managed secondary UOM totals) to reduce for one item across selected lots. */
export function reduceStockPreview(rows, item) {
	const matching = (rows || []).filter((row) => row?.item === item && Number(row?.qty || 0) > 0)
	const totalQty = round(matching.reduce((sum, row) => sum + Number(row.qty || 0), 0))
	const secondaryUoms = matching.find((row) => hasManagedSecondaryUom(row))?.secondary_uoms || null
	const totalsByUom = new Map()
	if (secondaryUoms) {
		for (const row of matching) {
			for (const entry of secondaryEntries(row, secondaryUoms)) {
				totalsByUom.set(entry.uom, round((totalsByUom.get(entry.uom) || 0) + Number(entry.qty || 0)))
			}
		}
	}
	const secondaryTotals = [...totalsByUom].map(([uom, qty]) => ({ uom, qty }))
	const result = {
		rows: matching,
		lots: unique(matching.map((row) => row.lot)).sort(),
		uom: matching[0]?.uom || "",
		totalQty,
	}
	if (secondaryUoms) {
		result.secondaryUoms = secondaryUoms
		result.secondaryTotalDisplay = formatSecondaryQuantities({ secondary_quantities: secondaryTotals })
	}
	return result
}

/** Whether a Simple Lot Work Order row can create a DC or GRN directly from the Work Orders tab. */
export function workOrderRowActions(row) {
	const isOpenSubmitted = Boolean(row && Number(row.docstatus) === 1 && (row.open_status || "Open") === "Open")
	return {
		canCreateDc: isOpenSubmitted,
		canCreateGrn: isOpenSubmitted && !Number(row.is_process_cost_pending || 0),
	}
}

/** Create DC popup needs From Supplier and at least one positive qty (with none negative). */
export function canSaveSimpleDc(fromLocation, mode, pieceSections, accessorySections = [], itemSections = []) {
	if (!fromLocation) return false
	const cells = mode === "pieces" ? [...gridCells(pieceSections), ...gridCells(accessorySections)] : gridCells(itemSections)
	return cells.some((cell) => Number(cell.qty) > 0) && cells.every((cell) => !(Number(cell.qty) < 0))
}

/** Create GRN popup needs Delivery Location (plus DC for rework) and at least one positive receivable qty (none negative). */
export function canSaveSimpleGrn(deliveryLocation, receivableSections, { requiresDeliveryChallan = false, deliveryChallan = "" } = {}) {
	if (!deliveryLocation) return false
	if (requiresDeliveryChallan && !deliveryChallan) return false
	const cells = gridCells(receivableSections)
	return cells.some((cell) => Number(cell.qty) > 0) && cells.every((cell) => !(Number(cell.qty) < 0))
}
