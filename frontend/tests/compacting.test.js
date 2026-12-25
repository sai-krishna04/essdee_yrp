import assert from "node:assert/strict"
import test from "node:test"

import { canSaveCompactingLot, createdDetail, deliverableRows, quantityPayload } from "../src/departments/cutting/compacting/compacting.js"

const ROWS = [
	{ item_variant: "Jersey-20", set_combination: "{}", required_qty: 30, uom: "Kg" },
	{ item_variant: "Jersey-22", set_combination: "{}", required_qty: 5.4, uom: "Kg" },
]

test("each deliverable starts with an empty quantity box", () => {
	assert.deepEqual(deliverableRows(ROWS).map((row) => row.qty), [null, null])
	assert.deepEqual(deliverableRows(undefined), [])
})

test("Save needs the lot, both locations and one quantity above 0", () => {
	const rows = [{ ...ROWS[0], qty: 15 }, { ...ROWS[1], qty: null }]
	assert.equal(canSaveCompactingLot("LOT-1", "Compacting Unit", "Cutting Unit", rows), true)
	assert.equal(canSaveCompactingLot("", "Compacting Unit", "Cutting Unit", rows), false)
	assert.equal(canSaveCompactingLot("LOT-1", "", "Cutting Unit", rows), false)
	assert.equal(canSaveCompactingLot("LOT-1", "Compacting Unit", "", rows), false)
	assert.equal(canSaveCompactingLot("LOT-1", "Compacting Unit", "Cutting Unit", deliverableRows(ROWS)), false)
	assert.equal(canSaveCompactingLot("LOT-1", "Compacting Unit", "Cutting Unit", [{ ...ROWS[0], qty: 5 }, { ...ROWS[1], qty: -1 }]), false)
})

test("the payload sends each deliverable key with its quantity, blanks as 0", () => {
	assert.deepEqual(quantityPayload([{ ...ROWS[0], qty: 15 }, { ...ROWS[1], qty: null }]), [
		{ item_variant: "Jersey-20", set_combination: "{}", qty: 15 },
		{ item_variant: "Jersey-22", set_combination: "{}", qty: 0 },
	])
})

test("the payload includes optional Default secondary UOM quantities when entered", () => {
	const optionalRule = { uoms: ["Roll"], mandatory: [], default: "Roll", primary: "Roll" }
	const rows = [
		{ ...ROWS[0], qty: 15, secondary_uoms: optionalRule, secondary_quantities: [{ uom: "Roll", qty: 2 }] },
		{ ...ROWS[1], qty: 10, secondary_uoms: optionalRule, secondary_quantities: [{ uom: "Roll", qty: 0 }] },
	]
	assert.deepEqual(quantityPayload(rows), [
		{ item_variant: "Jersey-20", set_combination: "{}", qty: 15, secondary_quantities: [{ uom: "Roll", qty: 2 }] },
		{ item_variant: "Jersey-22", set_combination: "{}", qty: 10 },
	])
})

test("the toast names the Work Order, DC and lot", () => {
	assert.equal(createdDetail({ lot: "LOT-1", work_order: "WO-1", delivery_challan: "DC-1" }), "Work Order WO-1 and DC DC-1 created for Lot LOT-1.")
})

test("deliverables group per item with that item's attribute columns, like the Work Order", async () => {
	const { deliverableSections } = await import("../src/departments/cutting/compacting/compacting.js")
	const sections = deliverableSections([
		{ item_variant: "Jersey-20-White", item: "Jersey", attributes: { Dia: "20", Colour: "White" } },
		{ item_variant: "Jersey-22-White", item: "Jersey", attributes: { Dia: "22", Colour: "White" } },
		{ item_variant: "Rib-White", item: "Rib", attributes: { Colour: "White" } },
	])
	assert.deepEqual(sections.map((section) => [section.item, section.attributes, section.rows.length]), [["Jersey", ["Dia", "Colour"], 2], ["Rib", ["Colour"], 1]])
	assert.deepEqual(deliverableSections(undefined), [])
})

test("the Cutting DC list shows only Work Orders made by Compacting Users", async () => {
	const { compactingWorkOrderFilters } = await import("../src/departments/cutting/compacting/compacting.js")
	assert.deepEqual(compactingWorkOrderFilters(["compact@example.com"]), [["owner", "in", ["compact@example.com"]], ["docstatus", "<", 2]])
	assert.deepEqual(compactingWorkOrderFilters([])[0], ["owner", "in", [""]])
})

test("saving the Cutting DC Add Lot popup navigates to the drafted Delivery Challan", async () => {
	const { readFileSync } = await import("node:fs")
	const list = readFileSync(new URL("../src/departments/cutting/compacting/CompactingDcList.vue", import.meta.url), "utf8")
	const router = readFileSync(new URL("../src/router/index.js", import.meta.url), "utf8")
	const { webDocumentRoute } = await import("../src/router/webDocumentRoutes.js")
	assert.match(list, /@created="handleCreated"/)
	assert.match(list, /name:\s*"cutting-compacting-delivery-challan"/)
	assert.match(list, /deliveryChallanId:\s*result\.delivery_challan/)
	assert.match(router, /path:\s*"\/cutting\/compacting-dcs\/delivery-challans\/:deliveryChallanId"/)
	assert.equal(
		webDocumentRoute("YRP Delivery Challan", "DC-001", "/web/cutting/compacting-dcs"),
		"/cutting/compacting-dcs/delivery-challans/DC-001",
	)
})
