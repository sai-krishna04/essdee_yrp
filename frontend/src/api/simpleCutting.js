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

export function getRecentProcessRate(lot, supplier, process = "") {
	return callRead(`${SIMPLE}.add_lot.get_recent_process_rate`, {
		lot,
		supplier,
		...(process ? { process } : {}),
	})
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

export function closeSimpleCutting(workOrder, fabricRemaining) {
	return callMethod(`${SIMPLE}.close.close_simple_cutting`, { work_order: workOrder, fabric_remaining: fabricRemaining })
}

export function makeLotTransfer(lot, toLot, rows) {
	return callMethod(`${SIMPLE}.lot_transfer.make_lot_transfer`, { lot, to_lot: toLot, rows })
}

export function getProcessPreview(lot, process, pieces, fromLocation) {
	return callRead(`${SIMPLE}.process_work_order.get_process_preview`, { lot, process, pieces, from_location: fromLocation })
}

export function createProcessWorkOrder(lot, values, pieces, accessories) {
	return callMethod(`${SIMPLE}.process_work_order.create_process_work_order`, { lot, process: values.process, from_location: values.fromLocation, supplier: values.supplier, rate: values.rate, expected_delivery_date: values.expectedDeliveryDate, pieces, make_dc: values.makeDc ? 1 : 0, accessories })
}

export function getSupplierWarehouse(supplier) {
	return callRead(`${SIMPLE}.stock_reduce.get_supplier_warehouse`, { supplier })
}

export function getReducibleItems(warehouse, lots) {
	return callRead(`${SIMPLE}.stock_reduce.get_reducible_items`, { warehouse, lots })
}

export function reduceLotStock(warehouse, lots, item, supplier = "", comments = "", secondaryQuantities = null) {
	return callMethod(`${SIMPLE}.stock_reduce.reduce_lot_stock`, {
		warehouse,
		lots,
		item,
		supplier,
		comments,
		...(secondaryQuantities ? { secondary_quantities: secondaryQuantities } : {}),
	})
}

export function getWorkOrderDcPreview(workOrder, pieces) {
	return callRead(`${SIMPLE}.work_order_docs.get_work_order_dc_preview`, { work_order: workOrder, pieces })
}

export function createWorkOrderDc(workOrder, fromLocation, { pieces, accessories, items } = {}) {
	return callMethod(`${SIMPLE}.work_order_docs.create_work_order_dc`, { work_order: workOrder, from_location: fromLocation, pieces, accessories, items })
}

export function getWorkOrderGrnPreview(workOrder, deliveryChallan) {
	return callRead(`${SIMPLE}.work_order_docs.get_work_order_grn_preview`, { work_order: workOrder, delivery_challan: deliveryChallan })
}

export function createWorkOrderGrn(workOrder, deliveryLocation, receivables, deliveryChallan = "") {
	return callMethod(`${SIMPLE}.work_order_docs.create_work_order_grn`, { work_order: workOrder, delivery_location: deliveryLocation, receivables, delivery_challan: deliveryChallan })
}

export function getLotProcessPendingReport(lotsOrOptions, extra = {}) {
	const options = lotsOrOptions && typeof lotsOrOptions === "object" && !Array.isArray(lotsOrOptions)
		? lotsOrOptions
		: { lots: lotsOrOptions, ...extra }
	const lotList = Array.isArray(options.lots) ? options.lots.filter(Boolean) : options.lots ? [options.lots] : []
	const supplierList = Array.isArray(options.suppliers)
		? options.suppliers.filter(Boolean)
		: options.suppliers
			? [options.suppliers]
			: []
	const params = {}
	if (lotList.length) {
		params.lots = JSON.stringify(lotList)
		if (lotList.length === 1) params.lot = lotList[0]
	}
	if (supplierList.length) {
		params.suppliers = JSON.stringify(supplierList)
		if (supplierList.length === 1) params.supplier = supplierList[0]
	}
	if (options.process) params.process = options.process
	return callRead(`${SIMPLE}.process_pending.get_lot_process_pending_report`, params)
}

export function getCutterSalaryFilterOptions() {
	return callRead(`${SIMPLE}.cutter_salary.get_cutter_salary_filter_options`)
}

export function getCutterSalaryReport(params) {
	return callRead(`${SIMPLE}.cutter_salary.get_cutter_salary_report`, params)
}

export function cutterSalaryExcelUrl(params = {}) {
	const query = new URLSearchParams()
	for (const [key, value] of Object.entries(params)) {
		if (value === undefined || value === null || value === "") continue
		if (Array.isArray(value)) {
			if (!value.length) continue
			query.set(key, JSON.stringify(value))
		} else {
			query.set(key, String(value))
		}
	}
	return `/api/method/${SIMPLE}.cutter_salary.download_cutter_salary_excel?${query.toString()}`
}
