import assert from "node:assert/strict"
import test from "node:test"

import { addableLotOptions, canCancelEntry, canCreateLotWorkOrder, canSaveSimpleDc, canSaveSimpleGrn, closeHasRemaining, closePayload, closeRowResult, closeRows, createdLotDetail, extractReportLots, ipdWarning, defaultEntryWorkOrder, defaultPanels, entryTotals, lotTransferPayload, lotTransferRows, newWorkOrderDefaults, reduceStockPreview, resolveReportWarehouse, toPieces, toggleLotSelection, workOrderRowActions } from "../src/departments/cutting/simple/simpleCutting.js"

const PANELS = [{ panel: "Front", quantity: 1, is_major: 1 }, { panel: "Back", quantity: 1, is_major: 0 }, { panel: "Sleeve", quantity: 2, is_major: 0 }]

test("Dozen quantities convert to pieces and drive the totals line", () => {
	assert.equal(toPieces(2, "Dozen"), 24)
	assert.equal(toPieces("5", "Dozen"), 60)
	assert.equal(toPieces(7, "Piece"), 7)
	assert.equal(toPieces("", "Dozen"), 0)
	const totals = entryTotals({ "55 cm": 0, "60 cm": 2, "65 cm": 5 }, "Dozen", PANELS, ["Back", "Sleeve"])
	assert.deepEqual(totals, { pieces: 84, bundles: 4, panelPieces: 252 })
})

test("every panel is ticked by default", () => {
	assert.deepEqual(defaultPanels(PANELS), ["Front", "Back", "Sleeve"])
	assert.deepEqual(defaultPanels([]), [])
	assert.deepEqual(defaultPanels(undefined), [])
})

test("Cancel shows only when the server allows it", () => {
	assert.equal(canCancelEntry({ can_cancel: true }), true)
	assert.equal(canCancelEntry({ can_cancel: false }), false)
	assert.equal(canCancelEntry({}), false)
	assert.equal(canCancelEntry(null), false)
})

test("Lot Transfer rows edit qty only and copy every other field from the server rows", () => {
	const serverRows = [
		{ item: "Cloth-White-26", warehouse: "Unit K", received_type: "Accepted", qty: 77.5, uom: "Kg" },
		{ item: "Cloth-White-22", warehouse: "Unit K", received_type: "Accepted", qty: 41.4, uom: "Kg" },
	]
	const rows = lotTransferRows(serverRows)
	assert.deepEqual(rows.map((row) => [row.balance, row.qty]), [[77.5, 77.5], [41.4, 41.4]])
	rows[0].qty = 5
	rows[0].item = "Tampered"
	rows[0].warehouse = "Elsewhere"
	rows[1].qty = 0
	assert.deepEqual(lotTransferPayload(rows, serverRows), [{ item: "Cloth-White-26", warehouse: "Unit K", received_type: "Accepted", qty: 5 }])
})

test("a new Work Order defaults the supplier only when the user has one unit", () => {
	assert.deepEqual(newWorkOrderDefaults([{ name: "Kunnathur", supplier_name: "Kunnathur" }]), { supplier: "Kunnathur" })
	assert.deepEqual(newWorkOrderDefaults([{ name: "A" }, { name: "B" }]), {})
	assert.deepEqual(newWorkOrderDefaults([]), {})
	assert.deepEqual(newWorkOrderDefaults(undefined), {})
})

test("New Entry defaults to the open Work Order with fabric delivered, else the newest open one", () => {
	const rows = [{ name: "WO-3", open_status: "Open" }, { name: "WO-2", open_status: "Open", has_fabric_delivered: true }, { name: "WO-1", open_status: "Close", has_fabric_delivered: true }]
	assert.equal(defaultEntryWorkOrder(rows), "WO-2")
	assert.equal(defaultEntryWorkOrder([rows[0], rows[2]]), "WO-3")
	assert.equal(defaultEntryWorkOrder([rows[2]]), "")
	assert.equal(defaultEntryWorkOrder(undefined), "")
})

test("Add Lot needs a lot, a unit and a rate above 0", () => {
	assert.equal(canCreateLotWorkOrder("L1", "U1", 2.5), true)
	for (const rate of [null, "", 0, -1]) assert.equal(canCreateLotWorkOrder("L1", "U1", rate), false)
	assert.equal(canCreateLotWorkOrder("", "U1", 2), false)
	assert.equal(canCreateLotWorkOrder("L1", "", 2), false)
})

test("Add Lot flags lots whose IPD is not Approved without hiding them", () => {
	const rows = [
		{ name: "L1", description: "Vest", production_detail: "Vest-1", ipd_status: "Approved" },
		{ name: "L2", description: "Gym", production_detail: "Gym-8", ipd_status: "Not Approved" },
	]
	assert.deepEqual(addableLotOptions(rows).map((row) => row.description), ["Vest", "Gym · IPD Not Approved"])
	assert.equal(ipdWarning(rows[0]), "")
	assert.match(ipdWarning(rows[1]), /Item Production Detail Gym-8 is not Approved \(status: Not Approved\)/)
	assert.equal(ipdWarning(undefined), "")
})

test("Add Lot toast names the Process Cost and the one it replaced", () => {
	assert.equal(createdLotDetail({ work_order: "WO-1", process_cost: "PC-2", expired_process_cost: null }), "WO-1 · Process Cost PC-2")
	assert.equal(createdLotDetail({ work_order: "WO-1", process_cost: "PC-2", expired_process_cost: "PC-1" }), "WO-1 · Process Cost PC-2, replaced PC-1")
})

test("Entries list a serial number first and a Cancel Entry column instead of Lay No and Status", async () => {
	const { readFileSync } = await import("node:fs")
	const table = readFileSync(new URL("../src/departments/cutting/simple/SimpleEntriesTable.vue", import.meta.url), "utf8")
	assert.match(table, /<tr><th class="erp-number">S\.No<\/th><th>Date<\/th>/)
	assert.match(table, /<th>Cancel Entry<\/th><\/tr>/)
	assert.doesNotMatch(table, /<th>Lay No<\/th>|<th>Status<\/th>/)
})

test("Create Work Order saves only with pieces above 0 and within their balance", async () => {
	const { canSaveProcessWorkOrder } = await import("../src/departments/cutting/simple/simpleCutting.js")
	const values = { process: "Stitching", fromLocation: "Cutting Unit", supplier: "Stitching Unit", rate: 8, expectedDeliveryDate: "2026-12-22", makeDc: false }
	const grid = (...quantities) => [{ lines: [{ cells: Object.fromEntries(quantities.map((qty, index) => [index, { qty, required_qty: 10 }])) }] }]
	assert.equal(canSaveProcessWorkOrder(values, grid(10, null)), true)
	for (const key of ["process", "fromLocation", "supplier", "rate", "expectedDeliveryDate"]) assert.equal(canSaveProcessWorkOrder({ ...values, [key]: "" }, grid(10)), false, key)
	assert.equal(canSaveProcessWorkOrder(values, grid(null, 0)), false)
	assert.equal(canSaveProcessWorkOrder(values, grid(11)), false)
	assert.equal(canSaveProcessWorkOrder(values, grid(5, -1)), false)
	assert.equal(canSaveProcessWorkOrder({ ...values, makeDc: true }, grid(5), grid(0)), true)
	assert.equal(canSaveProcessWorkOrder({ ...values, makeDc: true }, grid(5), grid(-1)), false)
})

test("pieces start at their balance on a colour × size grid and send their lot rows", async () => {
	const { accessoryPayload, pieceGrid, piecePayload, quantityGrid } = await import("../src/departments/cutting/simple/simpleCutting.js")
	const piece = (row, size, colour, balance) => ({ source_row: row, item: "Tee", item_variant: `Tee-${size}-${colour}`, attributes: { Size: size, Colour: colour, Stage: "Piece" }, balance })
	const [tee] = pieceGrid([piece("r1", "S", "White", 40), piece("r2", "M", "White", 30), piece("r3", "S", "Black", 20)], "Size")
	assert.deepEqual([tee.columns, tee.lines.map((line) => line.label), tee.uom], [["S", "M"], ["White", "Black"], "Pcs"])
	assert.deepEqual([tee.lines[0].cells.S.qty, tee.lines[0].cells.S.required_qty], [40, 40])
	tee.lines[0].cells.S.qty = 15
	assert.deepEqual(piecePayload([tee]), [{ source_row: "r1", qty: 15 }, { source_row: "r2", qty: 30 }, { source_row: "r3", qty: 20 }])
	const [tape] = quantityGrid([{ item: "Tape", item_variant: "Tape-S", set_combination: "{}", uom: "Meter", attributes: { Size: "S" }, required_qty: 30 }], "Size")
	assert.deepEqual(accessoryPayload([tape]), [{ item_variant: "Tape-S", set_combination: "{}", qty: 30 }])
	const { accessoryGrid } = await import("../src/departments/cutting/simple/simpleCutting.js")
	const tapeRow = { item: "Tape", item_variant: "Tape-S", set_combination: "{}", uom: "Meter", attributes: { Size: "S" }, required_qty: 30 }
	const [fresh] = accessoryGrid([tapeRow], "Size")
	assert.deepEqual([fresh.lines[0].cells.S.qty, fresh.lines[0].cells.S.required_qty], [0, 30])
	fresh.lines[0].cells.S.qty = 12
	const [white] = pieceGrid([piece("r1", "S", "White", 40), piece("r2", "M", "White", 30)], "Size", "Colour")
	assert.deepEqual([white.attributes, white.lines.map((line) => line.label)], [["Colour"], ["White"]])
	const [refreshed] = accessoryGrid([{ ...tapeRow, required_qty: 20 }], "Size", [fresh])
	assert.deepEqual([refreshed.lines[0].cells.S.qty, refreshed.lines[0].cells.S.required_qty], [12, 20])
})

test("deliverables show as a size grid: sizes as columns, changing attributes as lines, fixed ones hidden", async () => {
	const { deliverableGrid } = await import("../src/departments/cutting/simple/simpleCutting.js")
	const panel = (size, part) => ({ item: "Tee", item_variant: `Tee-${size}-${part}`, attributes: { Size: size, Colour: "White", Panel: part, Stage: "Cut" }, required_qty: 10 })
	const [tee, tape] = deliverableGrid([panel("S", "Front"), panel("S", "Back"), panel("M", "Front"), panel("M", "Back"), { item: "Tape", uom: "Meter", attributes: { Size: "S" }, required_qty: 30 }], "Size")
	assert.deepEqual([tee.attributes, tee.columns, tee.lines.map((line) => line.label)], [["Panel"], ["S", "M"], ["Front", "Back"]])
	assert.equal(tee.lines[1].cells.M[0].item_variant, "Tee-M-Back")
	assert.deepEqual([tape.attributes, tape.columns, tape.uom, tape.lines.length], [[], ["S"], "Meter", 1])
})

test("opening from a Simple Cutting list hands the page back and prev/next through that list", async () => {
	const { openFromList } = await import("../src/departments/cutting/simple/simpleCutting.js")
	const pushed = []
	const router = { push: (target) => pushed.push(target) }
	const route = { name: "cutting-simple-lot", fullPath: "/cutting/simple-lots/LOT-7" }
	await openFromList(router, route, { doctype: "YRP Work Order", filters: [["lot", "=", "LOT-7"]], orderBy: "creation desc, name desc", names: ["WO-2", "WO-1"], name: "WO-1", routeName: "cutting-work-order", paramName: "workOrderId", backPath: "/cutting/simple-lots/LOT-7?tab=work-orders" })
	assert.deepEqual(pushed[0].params, { workOrderId: "WO-1" })
	assert.equal(pushed[0].name, "cutting-work-order")
})

test("Close Cutting asks for remaining stock and values only consumed balance while keeping remaining in unit", async () => {
	const [row] = closeRows([{ deliverable_row: "d1", item_variant: "Fabric-Black-34", delivered: 50, used_in_entries: 0, balance_at_unit: 50 }])
	assert.equal(row.remaining, 0)
	assert.equal(closeHasRemaining([row]), false)
	assert.deepEqual(closeRowResult(row), { used: 50, writtenOff: 50, keptInUnit: 0, secondaryWrittenOffDisplay: "", secondaryKeptDisplay: "", invalid: false })
	row.remaining = 5
	assert.equal(closeHasRemaining([row]), true)
	assert.deepEqual(closeRowResult(row), { used: 45, writtenOff: 45, keptInUnit: 5, secondaryWrittenOffDisplay: "", secondaryKeptDisplay: "", invalid: false })
	assert.deepEqual(closePayload([row]), [{ deliverable_row: "d1", remaining: 5 }])
	// When 45 kg was already used in entries (5 kg balance at unit) and 5 kg remains, written off is 0 and 5 kg stays.
	assert.deepEqual(closeRowResult({ delivered: 50, used_in_entries: 45, balance_at_unit: 5, remaining: 5 }), { used: 45, writtenOff: 0, keptInUnit: 5, secondaryWrittenOffDisplay: "", secondaryKeptDisplay: "", invalid: false })
	// With Manage Stock secondary UOM (Roll), entering remaining secondary previews both written-off and kept secondary qty.
	const rollRule = { uoms: ["Roll"], mandatory: ["Roll"], default: null, primary: "Roll" }
	const [secRow] = closeRows([{ deliverable_row: "d2", item_variant: "Fabric-22", delivered: 90, used_in_entries: 0, balance_at_unit: 90, secondary_uoms: rollRule, secondary_balances: [{ uom: "Roll", qty: 9 }] }])
	secRow.remaining = 10
	secRow.secondary_quantities = [{ uom: "Roll", qty: 1 }]
	assert.deepEqual(closeRowResult(secRow), { used: 80, writtenOff: 80, keptInUnit: 10, secondaryWrittenOffDisplay: "8 Roll", secondaryKeptDisplay: "1 Roll", invalid: false })
	assert.deepEqual(closePayload([secRow]), [{ deliverable_row: "d2", remaining: 10, secondary_quantities: [{ uom: "Roll", qty: 1 }] }])
	assert.equal(closeRowResult({ ...secRow, secondary_quantities: [{ uom: "Roll", qty: 10 }] }).invalid, true)
	assert.equal(closeRowResult({ ...row, remaining: 51 }).invalid, true)
	assert.equal(closeRowResult({ ...row, remaining: -1 }).invalid, true)
	const { readFileSync } = await import("node:fs")
	const dialog = readFileSync(new URL("../src/departments/cutting/simple/SimpleCloseDialog.vue", import.meta.url), "utf8")
	assert.match(dialog, /<th class="erp-number">Remaining stock<\/th>/)
	assert.match(dialog, /v-model="row\.remaining"/)
	assert.match(dialog, /Remaining Secondary/)
	assert.match(dialog, /SecondaryQtyInputs/)
	assert.match(dialog, /No Stock Reduce will be checked/)
	const editor = readFileSync(new URL("../src/departments/fabric-store/WorkOrderEditor.vue", import.meta.url), "utf8")
	const overview = readFileSync(new URL("../src/departments/fabric-store/WorkOrderOverview.vue", import.meta.url), "utf8")
	const actionPanel = readFileSync(new URL("../src/departments/fabric-store/WorkOrderActionPanel.vue", import.meta.url), "utf8")
	assert.doesNotMatch(editor, /wo-no-stock-reduce/)
	assert.match(overview, /"no_stock_reduce"/)
	assert.doesNotMatch(actionPanel, /draft\.no_stock_reduce/)
})

test("Simple Cutting owns dedicated Work Order, Delivery Challan and GRN components and routes", async () => {
	const { readFileSync } = await import("node:fs")
	const { webDocumentPath } = await import("../src/router/webDocumentRoutes.js")
	const router = readFileSync(new URL("../src/router/index.js", import.meta.url), "utf8")
	assert.match(router, /path: "\/cutting\/work-orders\/:workOrderId", name: "cutting-work-order", component: SimpleWorkOrder/)
	assert.match(router, /path: "\/cutting\/delivery-challans\/:deliveryChallanId", name: "cutting-delivery-challan", component: SimpleDeliveryChallan/)
	assert.match(router, /path: "\/cutting\/goods-received-notes\/:goodsReceivedNoteId", name: "cutting-goods-received-note", component: SimpleGoodsReceivedNote/)
	const wo = readFileSync(new URL("../src/departments/cutting/simple/SimpleWorkOrder.vue", import.meta.url), "utf8")
	const dc = readFileSync(new URL("../src/departments/cutting/simple/SimpleDeliveryChallan.vue", import.meta.url), "utf8")
	const grn = readFileSync(new URL("../src/departments/cutting/simple/SimpleGoodsReceivedNote.vue", import.meta.url), "utf8")
	const rel = readFileSync(new URL("../src/departments/cutting/simple/SimpleRelatedDocumentDialog.vue", import.meta.url), "utf8")
	assert.match(wo, /SimpleRelatedDocumentDialog/)
	assert.match(dc, /SimpleDeliveryChallanWorkspace/)
	assert.match(grn, /SimpleGoodsReceivedNoteWorkspace/)
	assert.match(rel, /SimpleDeliveryChallan\.vue/)
	assert.match(rel, /SimpleGoodsReceivedNote\.vue/)
	assert.equal(webDocumentPath("YRP Work Order", "WO-1", "/web/cutting/simple-lots/LOT-1"), "/web/cutting/work-orders/WO-1")
	assert.equal(webDocumentPath("YRP Delivery Challan", "DC-1", "/web/cutting/work-orders/WO-1"), "/web/cutting/delivery-challans/DC-1")
	assert.equal(webDocumentPath("YRP Goods Received Note", "GRN-1", "/web/cutting/work-orders/WO-1"), "/web/cutting/goods-received-notes/GRN-1")
	assert.equal(webDocumentPath("YRP Work Order", "WO-1", "/web/cutting"), "/web/fabric-store/work-orders/WO-1")
})

test("Simple Stock Balance extracts lots, resolves warehouse, toggles lot selection and previews reduction", async () => {
	const reportRows = [
		{ lot: "LOT-2", warehouse: "Unit A", item: "Fab-Black", bal_qty: 10 },
		{ lot: "LOT-1", warehouse: "Unit A", item: "Fab-Black", bal_qty: 5 },
		{ lot: "LOT-1", warehouse: "Unit A", item: "Fab-White", bal_qty: 3 },
		{ lot: "", warehouse: "Unit A", is_total_row: true, bal_qty: 18 },
	]
	assert.deepEqual(extractReportLots(reportRows), ["LOT-1", "LOT-2"])
	assert.equal(resolveReportWarehouse("", reportRows), "Unit A")
	assert.equal(resolveReportWarehouse("Unit B", reportRows), "Unit B")
	assert.equal(resolveReportWarehouse("", [...reportRows, { lot: "LOT-3", warehouse: "Unit B" }]), "")
	assert.deepEqual(toggleLotSelection(["LOT-1"], "LOT-2"), ["LOT-1", "LOT-2"])
	assert.deepEqual(toggleLotSelection(["LOT-1", "LOT-2"], "LOT-1"), ["LOT-2"])

	const liveRows = [
		{ lot: "LOT-1", item: "Fab-Black", uom: "Kg", qty: 5.5 },
		{ lot: "LOT-2", item: "Fab-Black", uom: "Kg", qty: 10.25 },
		{ lot: "LOT-1", item: "Fab-White", uom: "Kg", qty: 3 },
	]
	assert.deepEqual(reduceStockPreview(liveRows, "Fab-Black"), {
		rows: [liveRows[0], liveRows[1]],
		lots: ["LOT-1", "LOT-2"],
		uom: "Kg",
		totalQty: 15.75,
	})
	const { readFileSync } = await import("node:fs")
	const cuttingReports = readFileSync(new URL("../src/departments/CuttingReports.vue", import.meta.url), "utf8")
	const stockReport = readFileSync(new URL("../src/departments/cutting/simple/SimpleStockBalanceReport.vue", import.meta.url), "utf8")
	const dialog = readFileSync(new URL("../src/departments/cutting/simple/SimpleReduceStockDialog.vue", import.meta.url), "utf8")
	assert.match(cuttingReports, /SimpleStockBalanceReport/)
	assert.match(stockReport, /label="Supplier Location"/)
	assert.match(stockReport, /label="Reduce Stock"/)
	assert.match(stockReport, /SimpleReduceStockDialog/)
	assert.match(dialog, /reduceLotStock/)
})

test("Layout Builder catalogue exposes Simple Work Order, Simple DC, Simple GRN and Simple Report cards", async () => {
	const { getCatalogueCard } = await import("../src/departments/cardCatalogue.js")
	const expected = [
		["cutting:simple-lots", "Simple Lot", "Lot", "/cutting/simple-lots"],
		["cutting:work-orders", "Simple Work Order", "Work Order", "/cutting/work-orders"],
		["cutting:simple-delivery-challans", "Simple DC", "Delivery Challan", "/cutting/delivery-challans"],
		["cutting:simple-goods-received-notes", "Simple GRN", "Goods Received Note", "/cutting/goods-received-notes"],
		["cutting:simple-reports", "Simple Report", "Reports", "/cutting/simple-reports"],
		["cutting:compacting-reports", "Compacting Report", "Reports", "/cutting/compacting-reports"],
	]
	for (const [id, builderLabel, uiLabel, to] of expected) {
		const entry = getCatalogueCard(id)
		assert.ok(entry, id)
		assert.equal(entry.builderLabel, builderLabel, id)
		assert.equal(entry.label, `${builderLabel} · Cutting`, id)
		assert.equal(entry.card.label, uiLabel, id)
		assert.equal(entry.card.to, to, id)
	}
	const { readFileSync } = await import("node:fs")
	const compactingReports = readFileSync(new URL("../src/departments/cutting/compacting/CompactingReports.vue", import.meta.url), "utf8")
	assert.match(compactingReports, /value:\s*"process-pending"/)
	assert.match(compactingReports, /value:\s*"stock-balance"/)
	assert.match(compactingReports, /SimpleProcessPendingReport/)
	assert.match(compactingReports, /SimpleStockBalanceReport/)
})

test("Create Work Order dialog previews available qty by fromLocation and explains WO vs DC quantities", async () => {
	const { readFileSync } = await import("node:fs")
	const dialog = readFileSync(new URL("../src/departments/cutting/simple/SimpleProcessWorkOrderDialog.vue", import.meta.url), "utf8")
	assert.match(dialog, /getProcessPreview\(props\.lot, process \|\| undefined, undefined, values\.fromLocation \|\| undefined\)/)
	assert.match(dialog, /watch\(\(\) => values\.fromLocation/)
	assert.doesNotMatch(dialog, /if \(props\.visible && previous && process && process !== previous\) loadPreview\(process\)/)
	assert.match(dialog, /autoSettingProcess/)
	assert.match(dialog, /full available quantity in/)
	assert.match(dialog, /rows with 0 are omitted/)
	assert.match(dialog, /Draft DC \$\{result\.delivery_challan\}/)
	const lotPage = readFileSync(new URL("../src/departments/cutting/simple/SimpleLotPage.vue", import.meta.url), "utf8")
	assert.match(lotPage, /if \(result\?\.delivery_challan\)[\s\S]*name:\s*"cutting-delivery-challan"/)
})

test("Simple Lot Work Orders tab exposes Action -> Create DC and Create GRN popups matching Create Work Order style", async () => {
	assert.deepEqual(workOrderRowActions({ docstatus: 1, open_status: "Open", is_process_cost_pending: 0 }), { canCreateDc: true, canCreateGrn: true })
	assert.deepEqual(workOrderRowActions({ docstatus: 1, open_status: "Open", is_process_cost_pending: 1 }), { canCreateDc: true, canCreateGrn: false })
	assert.deepEqual(workOrderRowActions({ docstatus: 1, open_status: "Close" }), { canCreateDc: false, canCreateGrn: false })
	assert.deepEqual(workOrderRowActions({ docstatus: 0, open_status: "Open" }), { canCreateDc: false, canCreateGrn: false })
	const grid = (...quantities) => [{ lines: [{ cells: Object.fromEntries(quantities.map((qty, index) => [index, { qty, required_qty: 10 }])) }] }]
	assert.equal(canSaveSimpleDc("Unit A", "pieces", grid(5, 0)), true)
	assert.equal(canSaveSimpleDc("", "pieces", grid(5)), false)
	assert.equal(canSaveSimpleDc("Unit A", "pieces", grid(0), grid(0)), false)
	assert.equal(canSaveSimpleDc("Unit A", "pieces", grid(0), grid(2)), true)
	assert.equal(canSaveSimpleDc("Unit A", "pieces", grid(5, -1)), false)
	assert.equal(canSaveSimpleGrn("Unit A", grid(3, 0)), true)
	assert.equal(canSaveSimpleGrn("", grid(3)), false)
	assert.equal(canSaveSimpleGrn("Unit A", grid(0)), false)
	assert.equal(canSaveSimpleGrn("Unit A", grid(3), { requiresDeliveryChallan: true, deliveryChallan: "" }), false)
	assert.equal(canSaveSimpleGrn("Unit A", grid(3), { requiresDeliveryChallan: true, deliveryChallan: "DC-1" }), true)
	const { readFileSync } = await import("node:fs")
	const tab = readFileSync(new URL("../src/departments/cutting/simple/SimpleLotWorkOrders.vue", import.meta.url), "utf8")
	const dcDialog = readFileSync(new URL("../src/departments/cutting/simple/SimpleWorkOrderDcDialog.vue", import.meta.url), "utf8")
	const grnDialog = readFileSync(new URL("../src/departments/cutting/simple/SimpleWorkOrderGrnDialog.vue", import.meta.url), "utf8")
	assert.match(tab, /<th>Action<\/th>/)
	assert.match(tab, /SimpleWorkOrderDcDialog/)
	assert.match(tab, /if \(result\?\.delivery_challan\)[\s\S]*name:\s*"cutting-delivery-challan"/)
	assert.match(tab, /SimpleWorkOrderGrnDialog/)
	assert.match(tab, /if \(result\?\.goods_received_note\)[\s\S]*name:\s*"cutting-goods-received-note"/)
	assert.match(dcDialog, /SimpleDeliverablesGrid/)
	assert.match(dcDialog, /Draft Delivery Challan created/)
	assert.doesNotMatch(dcDialog, /Expected Delivery Date|doctype="YRP Process"/)
	assert.match(grnDialog, /SimpleDeliverablesGrid/)
	assert.match(grnDialog, /Draft GRN created/)
	assert.match(grnDialog, /Receivables for this GRN/)
	assert.doesNotMatch(grnDialog, /Expected Delivery Date|doctype="YRP Process"/)
})

test("Simple workspaces support filtration, back navigation and prev/next list navigation", async () => {
	const { readFileSync } = await import("node:fs")
	const { filterSimpleLots, filterSimpleWorkOrders } = await import("../src/departments/cutting/simple/simpleCutting.js")

	const lots = [
		{ lot: "LOT-1", item: "Vest", work_orders: ["WO-1"], suppliers: ["Unit A"], last_entry_date: "2026-04-10", status: "Cutting" },
		{ lot: "LOT-2", item: "Brief", work_orders: ["WO-2"], suppliers: ["Unit B"], last_entry_date: "2026-04-15", status: "Closed" },
	]
	assert.deepEqual(filterSimpleLots(lots, { status: "Cutting" }).map((r) => r.lot), ["LOT-1"])
	assert.deepEqual(filterSimpleLots(lots, { unit: "Unit B" }).map((r) => r.lot), ["LOT-2"])
	assert.deepEqual(filterSimpleLots(lots, { item: "Vest" }).map((r) => r.lot), ["LOT-1"])
	assert.deepEqual(filterSimpleLots(lots, { fromDate: "2026-04-12" }).map((r) => r.lot), ["LOT-2"])
	assert.deepEqual(filterSimpleLots(lots, { search: "wo-2" }).map((r) => r.lot), ["LOT-2"])

	const workOrders = [
		{ name: "WO-1", lot: "LOT-1", item: "Vest", process_name: "Cutting", supplier: "Unit A", supplier_name: "Unit A", posting_date: "2026-04-10", docstatus: 0, open_status: "Open" },
		{ name: "WO-2", lot: "LOT-1", item: "Vest", process_name: "Stitching", supplier: "Unit B", supplier_name: "Stitch Co", posting_date: "2026-04-16", docstatus: 1, open_status: "Open" },
	]
	assert.deepEqual(filterSimpleWorkOrders(workOrders, { process: "Stitching" }).map((r) => r.name), ["WO-2"])
	assert.deepEqual(filterSimpleWorkOrders(workOrders, { supplier: "Unit A" }).map((r) => r.name), ["WO-1"])
	assert.deepEqual(filterSimpleWorkOrders(workOrders, { status: "Draft" }).map((r) => r.name), ["WO-1"])
	assert.deepEqual(filterSimpleWorkOrders(workOrders, { fromDate: "2026-04-15" }).map((r) => r.name), ["WO-2"])
	assert.deepEqual(filterSimpleWorkOrders(workOrders, { search: "stitch co" }).map((r) => r.name), ["WO-2"])

	const woList = readFileSync(new URL("../src/departments/cutting/simple/SimpleWorkOrderList.vue", import.meta.url), "utf8")
	const lotList = readFileSync(new URL("../src/departments/cutting/simple/SimpleLotList.vue", import.meta.url), "utf8")
	const lotPage = readFileSync(new URL("../src/departments/cutting/simple/SimpleLotPage.vue", import.meta.url), "utf8")
	const reports = readFileSync(new URL("../src/departments/cutting/simple/SimpleReports.vue", import.meta.url), "utf8")

	assert.match(woList, /<InlinePageNavigation/)
	assert.match(woList, /openFromList\(/)
	assert.match(woList, /filterSimpleWorkOrders/)
	assert.match(lotList, /<InlinePageNavigation/)
	assert.match(lotList, /filterSimpleLots/)
	assert.match(lotPage, /<InlinePageNavigation show-document-navigation/)
	assert.match(reports, /<InlinePageNavigation/)
})

test("GRN workspaces expose Create Loose Piece GRN in the 3-dots menu with StockItemComposer under receivables", async () => {
	const { readFileSync } = await import("node:fs")
	for (const rel of [
		"../src/departments/fabric-store/GoodsReceivedNoteWorkspace.vue",
		"../src/departments/cutting/simple/SimpleGoodsReceivedNoteWorkspace.vue",
	]) {
		const source = readFileSync(new URL(rel, import.meta.url), "utf8")
		assert.match(source, /create_loose_piece_grn/)
		assert.match(source, /Create Loose Piece GRN/)
		assert.match(source, /menuOnly:\s*true/)
		assert.match(source, /<StockItemComposer/)
		assert.match(source, /loose_piece_items:\s*clone\(loosePieceGroups\.value\)/)
		assert.doesNotMatch(source, /loosePieceOpen\.value \|\| loosePieceGroups\.value\.length \? \{ loose_piece_items/)
		assert.match(source, /create_fg_stock/)
		assert.match(source, /Create FG Stock/)
		assert.match(source, /GrnFgStockDialog/)
	}

	const { buildFgStockDefaults, buildFgStockPayload, canSaveFgStock, extractGrnFgStockItems } = await import("../src/departments/fabric-store/grnFgStock.js")
	const itemGroups = [{
		items: [{
			name: "Round Neck Tee",
			default_uom: "Nos",
			primary_attribute: "Size",
			attributes: { Colour: "Red" },
			dimensions: { lot: "LOT-1", received_type: "Accepted" },
			values: { S: { qty: 10, rate: 50 }, M: { qty: 0, rate: 50 } },
		}],
	}]
	const looseGroups = [{
		items: [{
			name: "Loose Piece Tee",
			default_uom: "Nos",
			primary_attribute: null,
			attributes: {},
			dimensions: { lot: "LOT-1", received_type: "Accepted" },
			values: { default: { qty: 4, rate: 0 } },
		}],
	}]
	const extracted = extractGrnFgStockItems(itemGroups, looseGroups, "LOT-1")
	assert.equal(extracted.length, 2)
	assert.equal(extracted[0].qty, 10)
	assert.equal(extracted[1].qty, 4)
	const defaults = buildFgStockDefaults({
		form: { to_warehouse: "WH-FG", posting_date: "2026-12-22", posting_time: "12:00:00", supplier: "SUP-1", lot: "LOT-1" },
		itemGroups,
		loosePieceGroups: looseGroups,
		user: "Operator",
	})
	assert.equal(canSaveFgStock(defaults), true)
	assert.equal(canSaveFgStock({ ...defaults, warehouse: "" }), false)
	const payload = buildFgStockPayload(defaults)
	assert.equal(payload.items.length, 2)
})

test("Simple Cutting Work Order dialogs prefill Rate from recent matching Process Cost", async () => {
	const { readFileSync } = await import("node:fs")
	const addLot = readFileSync(new URL("../src/departments/cutting/simple/SimpleAddLotDialog.vue", import.meta.url), "utf8")
	const processWo = readFileSync(new URL("../src/departments/cutting/simple/SimpleProcessWorkOrderDialog.vue", import.meta.url), "utf8")
	const api = readFileSync(new URL("../src/api/simpleCutting.js", import.meta.url), "utf8")
	assert.match(api, /getRecentProcessRate/)
	assert.match(api, /add_lot\.get_recent_process_rate/)
	assert.match(addLot, /getRecentProcessRate/)
	assert.match(addLot, /loadRecentRate/)
	assert.match(processWo, /getRecentProcessRate/)
	assert.match(processWo, /loadRecentRate/)
})

test("Simple Cutting New Entry dialog asks for Processed Date and sends processed_date", async () => {
	const { readFileSync } = await import("node:fs")
	const dialog = readFileSync(new URL("../src/departments/cutting/simple/SimpleEntryDialog.vue", import.meta.url), "utf8")
	assert.match(dialog, /label="Processed Date"/)
	assert.match(dialog, /processed_date:\s*processedDate\.value/)
})

test("Process Pending Report is wired into Simple Report and Cutting Reports", async () => {
	const { readFileSync } = await import("node:fs")
	const report = readFileSync(new URL("../src/departments/cutting/simple/SimpleProcessPendingReport.vue", import.meta.url), "utf8")
	const simpleReports = readFileSync(new URL("../src/departments/cutting/simple/SimpleReports.vue", import.meta.url), "utf8")
	const cuttingReports = readFileSync(new URL("../src/departments/CuttingReports.vue", import.meta.url), "utf8")
	const deptReports = readFileSync(new URL("../src/departments/departmentReports.js", import.meta.url), "utf8")
	assert.match(report, /getLotProcessPendingReport/)
	assert.match(report, /<LinkMultiSelectField[\s\S]*doctype="SD YRP Lot"/)
	assert.match(report, /doctype="YRP Process"/)
	assert.match(report, /<LinkMultiSelectField[\s\S]*doctype="Supplier"[\s\S]*apply-supplier-preference/)
	assert.match(report, /!filters\.lot\.length && !filters\.supplier\.length/)
	assert.match(report, /suppliers:\s*filters\.supplier/)
	assert.doesNotMatch(report, /<th>Progress<\/th>|Progress<\/th>/)
	assert.match(report, /Process Pipeline/)
	assert.match(report, /Supplier &amp; Work Order Details/)
	assert.match(simpleReports, /"process-pending":\s*SimpleProcessPendingReport/)
	assert.match(cuttingReports, /"process-pending":\s*SimpleProcessPendingReport/)
	assert.match(deptReports, /value:\s*"process-pending"/)
})

test("Cutter fields filter by cutting unit across Simple Entry, LaySheet and Bulk LaySheet dialogs", async () => {
	const { readFileSync } = await import("node:fs")
	const simpleEntry = readFileSync(new URL("../src/departments/cutting/simple/SimpleEntryDialog.vue", import.meta.url), "utf8")
	const laysheet = readFileSync(new URL("../src/departments/cutting/CuttingLaySheetDialog.vue", import.meta.url), "utf8")
	const bulk = readFileSync(new URL("../src/departments/cutting/bulk/BulkSetupEditor.vue", import.meta.url), "utf8")
	assert.match(simpleEntry, /cutters_by_work_order/)
	assert.match(simpleEntry, /availableCutters/)
	assert.match(laysheet, /doctype="SD YRP Cutter" :filters="cutterFilters"/)
	assert.match(bulk, /doctype="SD YRP Cutter" :filters="cutterFilters"/)
})

test("Cutter Salary Report has date range, per-employee tables, Excel download and tab wiring", async () => {
	const { readFileSync } = await import("node:fs")
	const report = readFileSync(new URL("../src/departments/cutting/simple/SimpleCutterSalaryReport.vue", import.meta.url), "utf8")
	const simpleReports = readFileSync(new URL("../src/departments/cutting/simple/SimpleReports.vue", import.meta.url), "utf8")
	const cuttingReports = readFileSync(new URL("../src/departments/CuttingReports.vue", import.meta.url), "utf8")
	const deptReports = readFileSync(new URL("../src/departments/departmentReports.js", import.meta.url), "utf8")
	assert.match(report, /getCutterSalaryReport/)
	assert.match(report, /cutterSalaryExcelUrl/)
	assert.match(report, /Download Excel/)
	assert.match(report, /v-for="emp in report\.employees"/)
	assert.match(report, /v-for="\(itemRow, idx\) in emp\.items \|\| \[\]"/)
	assert.match(report, /<th>Cutter Name<\/th>/)
	assert.match(report, /Total Amount<\/th>/)
	assert.match(simpleReports, /"cutter-salary":\s*SimpleCutterSalaryReport/)
	assert.match(cuttingReports, /"cutter-salary":\s*SimpleCutterSalaryReport/)
	assert.match(deptReports, /value:\s*"cutter-salary"/)
})

test("Prev and Next document navigation works inside Work Orders, Lots, DCs and GRNs even without list state", async () => {
	const { readFileSync } = await import("node:fs")
	const composable = readFileSync(new URL("../src/composables/useDocumentListNavigation.js", import.meta.url), "utf8")
	const inlineNav = readFileSync(new URL("../src/components/navigation/InlinePageNavigation.vue", import.meta.url), "utf8")
	const fabricDoc = readFileSync(new URL("../src/departments/fabric-store/FabricDocumentWorkspace.vue", import.meta.url), "utf8")
	const simpleLot = readFileSync(new URL("../src/departments/cutting/simple/SimpleLotPage.vue", import.meta.url), "utf8")
	assert.match(composable, /essdee_yrp\.api\.document_navigation\.get_adjacent_documents/)
	assert.match(composable, /workOrderId:\s*"YRP Work Order"/)
	assert.match(composable, /deliveryChallanId:\s*"YRP Delivery Challan"/)
	assert.match(composable, /goodsReceivedNoteId:\s*"YRP Goods Received Note"/)
	assert.match(composable, /lot:\s*"SD YRP Lot"/)
	assert.match(inlineNav, /doctype:\s*\{\s*type:\s*String/)
	assert.match(fabricDoc, /:doctype="doctype"/)
	assert.match(simpleLot, /doctype="SD YRP Lot" navigation-scope="simple_lots"/)
})

test("Simple Cutting enables Secondary UOM across workspaces, popups and tables only for Manage Stock UOM items", async () => {
	const { readFileSync } = await import("node:fs")
	const { hasManagedSecondaryUom, lotTransferPayload, lotTransferRows, accessoryGrid, accessoryPayload, reduceStockPreview } = await import("../src/departments/cutting/simple/simpleCutting.js")
	const { setSecondaryEntries } = await import("../src/engine/stock/secondaryQuantities.js")

	const managedRule = { uoms: ["Roll"], mandatory: ["Roll"], default: null, primary: "Roll" }
	const defaultOnlyRule = { uoms: ["Roll"], mandatory: [], default: "Roll", primary: "Roll" }
	assert.equal(hasManagedSecondaryUom({ secondary_uoms: managedRule }), true)
	assert.equal(hasManagedSecondaryUom({ secondary_uoms: defaultOnlyRule }), false)
	assert.equal(hasManagedSecondaryUom({ secondary_uoms: null }), false)

	const serverTransfer = [
		{ item: "Fabric-22", warehouse: "WH-1", received_type: "Accepted", qty: 12, uom: "Kg", secondary_uoms: managedRule, secondary_balances: [{ uom: "Roll", qty: 3 }] },
		{ item: "Trim-1", warehouse: "WH-1", received_type: "Accepted", qty: 5, uom: "Nos", secondary_uoms: null, secondary_balances: [] },
	]
	const transferDraft = lotTransferRows(serverTransfer)
	assert.deepEqual(transferDraft[0].secondary_quantities, [{ uom: "Roll", qty: 3 }])
	assert.equal(transferDraft[1].secondary_quantities, undefined)
	const payload = lotTransferPayload(transferDraft, serverTransfer)
	assert.deepEqual(payload[0].secondary_quantities, [{ uom: "Roll", qty: 3 }])
	assert.equal("secondary_quantities" in payload[1], false)

	const accSections = accessoryGrid(
		[{ item_variant: "Fabric-22", item: "Fabric", attributes: { Size: "M" }, set_combination: "{}", qty: 10, uom: "Kg", secondary_uoms: managedRule }],
		"Size",
	)
	accSections[0].lines[0].cells.M.qty = 10
	setSecondaryEntries(accSections[0].lines[0].cells.M, [{ uom: "Roll", qty: 2 }])
	const accPayload = accessoryPayload(accSections)
	assert.deepEqual(accPayload[0].secondary_quantities, [{ uom: "Roll", qty: 2 }])

	const reduceRows = [
		{ item: "Fabric-22", lot: "LOT-1", qty: 10, uom: "Kg", secondary_uoms: managedRule, secondary_quantities: [{ uom: "Roll", qty: 2 }] },
		{ item: "Fabric-22", lot: "LOT-2", qty: 5, uom: "Kg", secondary_uoms: managedRule, secondary_quantities: [{ uom: "Roll", qty: 1 }] },
	]
	const preview = reduceStockPreview(reduceRows, "Fabric-22")
	assert.equal(preview.secondaryTotalDisplay, "3 Roll")

	for (const rel of [
		"../src/departments/cutting/simple/SimpleDeliveryChallanWorkspace.vue",
		"../src/departments/cutting/simple/SimpleGoodsReceivedNoteWorkspace.vue",
		"../src/departments/cutting/simple/SimpleDeliverablesGrid.vue",
		"../src/departments/cutting/simple/SimpleLotTransferDialog.vue",
		"../src/departments/cutting/simple/SimpleEntryDialog.vue",
		"../src/departments/cutting/simple/SimpleFabricRows.vue",
		"../src/departments/cutting/simple/SimpleReduceStockDialog.vue",
		"../src/departments/cutting/compacting/CompactingDeliverablesMatrix.vue",
	]) {
		const source = readFileSync(new URL(rel, import.meta.url), "utf8")
		assert.match(source, /SecondaryQtyInputs/, rel)
		assert.match(source, /mandatory/, rel)
	}
	const { entrySizes, pieceGrid, piecePayload } = await import("../src/departments/cutting/simple/simpleCutting.js")
	const bagRule = { uoms: ["Bag"], mandatory: ["Bag"], default: null, primary: "Bag" }
	assert.deepEqual(
		entrySizes(["S", "M"], { S: 10, M: 0 }, { S: { secondary_quantities: [{ uom: "Bag", qty: 2 }] } }, bagRule),
		[{ size: "S", qty: 10, secondary_quantities: [{ uom: "Bag", qty: 2 }] }],
	)
	assert.deepEqual(entrySizes(["S"], { S: 10 }, { S: { secondary_quantities: [{ uom: "Bag", qty: 2 }] } }, null), [{ size: "S", qty: 10 }])
	const prefilledSections = pieceGrid(
		[{ source_row: "r1", item: "Tee", item_variant: "Tee-S-White", attributes: { Size: "S", Colour: "White" }, balance: 50, secondary_uoms: bagRule, secondary_balances: [{ uom: "Bag", qty: 10 }] }],
		"Size",
		"Colour",
	)
	assert.deepEqual(piecePayload(prefilledSections), [{ source_row: "r1", qty: 50, secondary_quantities: [{ uom: "Bag", qty: 10 }] }])
	assert.match(readFileSync(new URL("../src/departments/cutting/simple/SimpleCloseDialog.vue", import.meta.url), "utf8"), /secondary_balance_display/)
	assert.match(readFileSync(new URL("../src/departments/cutting/simple/SimpleLotSummary.vue", import.meta.url), "utf8"), /secondary_qty_display/)
	assert.match(readFileSync(new URL("../src/departments/cutting/simple/SimpleEntriesTable.vue", import.meta.url), "utf8"), /fabric_secondary_display/)
})
