import { callMethod, callRead } from "./frappe.js"

const COMPACTING = "essdee_yrp.cutting.compacting"

export function getCompactingUsers() {
	return callRead(`${COMPACTING}.workspace.get_compacting_users`)
}

export function searchCompactingLots(search = "") {
	return callRead(`${COMPACTING}.add_lot.search_compacting_lots`, { search })
}

export function getCompactingLotDeliverables(lot) {
	return callRead(`${COMPACTING}.add_lot.get_compacting_lot_deliverables`, { lot })
}

export function createCompactingLot(lot, fromLocation, supplier, quantities) {
	return callMethod(`${COMPACTING}.add_lot.create_compacting_lot`, { lot, from_location: fromLocation, supplier, quantities })
}

export function updateProcessCost(workOrder, rate) {
	return callMethod(`${COMPACTING}.process_cost.update_process_cost`, { work_order: workOrder, rate })
}
