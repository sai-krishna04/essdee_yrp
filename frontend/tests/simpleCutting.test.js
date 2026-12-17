import assert from "node:assert/strict"
import test from "node:test"

import { addableLotOptions, canCancelEntry, canCreateLotWorkOrder, createdLotDetail, ipdWarning, defaultEntryWorkOrder, defaultPanels, entryTotals, lotTransferPayload, lotTransferRows, newWorkOrderDefaults, toPieces } from "../src/departments/cutting/simple/simpleCutting.js"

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
