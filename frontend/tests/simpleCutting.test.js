import assert from "node:assert/strict"
import test from "node:test"

import { createListNavigationState, createNavigationReference, LISTED_MODIFIED, resolveListedNames } from "../src/utils/listNavigation.js"
import { addableLotOptions, canCancelEntry, canCreateLotWorkOrder, createdLotDetail, ipdWarning, defaultEntryWorkOrder, defaultPanels, entryTotals, followListLink, listedSnapshot, simpleWorkOrderFilters, lotTransferPayload, lotTransferRows, newWorkOrderDefaults, toPieces } from "../src/departments/cutting/simple/simpleCutting.js"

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

test("a Simple Cutting list hands its own row order to the page for previous and next", () => {
	const route = { name: "cutting-simple-lots", fullPath: "/cutting/simple-lots" }
	const state = createListNavigationState({ ...listedSnapshot(route, "SD YRP Lot", ["L-3", "L-1", "L-2"], 1), targetRouteName: "cutting-simple-lot", targetParamName: "lot" })
	assert.deepEqual(state.names, ["L-3", "L-1", "L-2"])
	const middle = resolveListedNames({ reference: createNavigationReference(state, 1, "L-1", LISTED_MODIFIED), names: state.names })
	assert.deepEqual([middle.previousName, middle.nextName, middle.changed], ["L-3", "L-2", false])
	const first = resolveListedNames({ reference: createNavigationReference(state, 0, "L-3", LISTED_MODIFIED), names: state.names })
	assert.deepEqual([first.previousName, first.nextName], [null, "L-1"])
	const last = resolveListedNames({ reference: createNavigationReference(state, 2, "L-2", LISTED_MODIFIED), names: state.names })
	assert.deepEqual([last.previousName, last.nextName], ["L-1", null])
	assert.equal(resolveListedNames({ reference: createNavigationReference(state, 1, "L-9", LISTED_MODIFIED), names: state.names }).changed, true)
})

test("a plain row link click opens in place; Ctrl or Cmd click is left to the browser", () => {
	const event = (keys = {}) => ({ ...keys, button: 0, prevented: false, preventDefault() { this.prevented = true }, stopPropagation() {} })
	let opened = 0
	const plain = event()
	followListLink(plain, () => { opened += 1 })
	assert.deepEqual([plain.prevented, opened], [true, 1])
	const newTab = event({ ctrlKey: true })
	followListLink(newTab, () => { opened += 1 })
	assert.deepEqual([newTab.prevented, opened], [false, 1])
})

test("the Work Order list shows only the Simple Cutting orders the server listed", () => {
	assert.deepEqual(simpleWorkOrderFilters([{ name: "WO-2" }, { name: "WO-1" }]), [["name", "in", ["WO-2", "WO-1"]]])
	assert.deepEqual(simpleWorkOrderFilters([]), [["name", "in", []]])
})
