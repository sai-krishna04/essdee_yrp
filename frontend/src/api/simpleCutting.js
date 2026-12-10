import { callMethod, callRead } from "./frappe.js"

const SIMPLE = "essdee_yrp.cutting.simple"

export function getSimpleLots(search = "") {
	return callRead(`${SIMPLE}.lot_workspace.get_simple_lots`, { search })
}

export function searchAddableLots(search = "") {
	return callRead(`${SIMPLE}.add_lot.search_addable_lots`, { search })
}

export function createLotWorkOrder(lot, supplier, rate) {
	return callMethod(`${SIMPLE}.add_lot.create_lot_work_order`, { lot, supplier, rate })
}

export function getSimpleWorkOrders(search = "") {
	return callRead(`${SIMPLE}.lot_workspace.get_simple_work_orders`, { search })
}

export function getSimpleLot(lot) {
	return callRead(`${SIMPLE}.lot_workspace.get_simple_lot`, { lot })
}

export function getEntryFields(lot, workOrder, panels, colour) {
	return callRead(`${SIMPLE}.lot_workspace.get_entry_fields`, { lot, work_order: workOrder, panels, colour })
}

export function createSimpleEntry(args) {
	return callMethod(`${SIMPLE}.entry.create_simple_entry`, args)
}

export function cancelSimpleEntry(laysheet) {
	return callMethod(`${SIMPLE}.entry.cancel_simple_entry`, { laysheet })
}

export function closeSimpleCutting(workOrder, fabricUsed) {
	return callMethod(`${SIMPLE}.close.close_simple_cutting`, { work_order: workOrder, fabric_used: fabricUsed })
}

export function makeLotTransfer(lot, toLot, rows) {
	return callMethod(`${SIMPLE}.lot_transfer.make_lot_transfer`, { lot, to_lot: toLot, rows })
}
