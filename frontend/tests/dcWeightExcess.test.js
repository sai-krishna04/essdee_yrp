import assert from "node:assert/strict"
import { existsSync, readFileSync } from "node:fs"
import test from "node:test"

import {
	compareDcCompletionGroups,
	evaluateDcReceiptRow,
	extractDcReceiptRows,
} from "../src/departments/fabric-store/dcWeightExcess.js"

const ROLL_RULE = { uoms: ["Roll"], mandatory: ["Roll"], default: null, primary: "Roll" }

function makeGroups(qty, rolls, rate = 1) {
	return [
		{
			primary_attribute_values: ["default"],
			items: [
				{
					name: "Fabric-22",
					item_variant: "Fabric-22-White",
					default_uom: "Kg",
					dimensions: { lot: "LOT-1", received_type: "Accepted" },
					secondary_uoms: ROLL_RULE,
					values: {
						default: {
							against_id_detail: "DCI-1",
							qty,
							rate,
							secondary_quantities: rolls > 0 ? [{ uom: "Roll", qty: rolls }] : [],
						},
					},
				},
			],
		},
	]
}

test("compareDcCompletionGroups keeps unit rate unchanged and scales total value on add and reduce", () => {
	const baselineRows = extractDcReceiptRows(makeGroups(10, 1, 1), { quantityKey: "qty" })
	assert.equal(baselineRows.length, 1)
	assert.equal(baselineRows[0].dc_qty, 10)
	assert.equal(baselineRows[0].dc_rate, 1)
	assert.equal(baselineRows[0].dc_amount, 10)
	assert.equal(baselineRows[0].dc_secondary_display, "1 Roll")

	// Weight excess (10 Kg @ 1 -> 11 Kg, same 1 Roll): unit rate stays 1, total value becomes 11.
	const excessGroups = makeGroups(11, 1, 1)
	const excess = compareDcCompletionGroups(baselineRows, excessGroups)
	assert.equal(evaluateDcReceiptRow(excess.rows[0]).primaryDiff, 1)
	assert.equal(excess.rows[0].dc_rate, 1)
	assert.equal(excess.rows[0].actual_amount, 11)
	assert.equal(excess.summary.hasPrimaryExcess, true)
	assert.equal(excess.summary.totalExcessQty, 1)
	assert.equal(excess.summary.canPostWeightExcess, true)
	assert.match(excess.summary.amountNotes[0], /₹10\.00 → ₹11\.00 \(@ ₹1\.00\)/)

	// Weight shortage (10 Kg @ 1 -> 9 Kg, same 1 Roll): unit rate stays 1, total value becomes 9.
	const shortageGroups = makeGroups(9, 1, 1)
	const shortage = compareDcCompletionGroups(baselineRows, shortageGroups)
	assert.equal(shortage.rows[0].dc_rate, 1)
	assert.equal(shortage.rows[0].actual_amount, 9)
	assert.equal(shortage.summary.hasPrimaryShortage, true)
	assert.equal(shortage.summary.totalShortageQty, 1)
	assert.equal(shortage.summary.canPostWeightExcess, true)
	assert.match(shortage.summary.amountNotes[0], /₹10\.00 → ₹9\.00 \(@ ₹1\.00\)/)

	// Zero actual qty -> rejected as invalid.
	const zeroQty = compareDcCompletionGroups(baselineRows, makeGroups(0, 1, 1))
	assert.equal(zeroQty.summary.hasInvalid, true)
	assert.equal(zeroQty.summary.canPostWeightExcess, false)

	// Missing Roll (0 Rolls < 1 Roll) -> blocks weight-only adjustment.
	const missingRoll = compareDcCompletionGroups(baselineRows, makeGroups(9, 0, 1))
	assert.equal(missingRoll.summary.hasShortageSecondary, true)
	assert.equal(missingRoll.summary.canPostWeightExcess, false)

	// Extra Roll (2 Rolls > 1 Roll) -> blocks and asks for second DC.
	const extraRoll = compareDcCompletionGroups(baselineRows, makeGroups(11, 2, 1))
	assert.equal(extraRoll.summary.hasExtraSecondary, true)
	assert.equal(extraRoll.summary.canPostWeightExcess, false)
})

test("DC Completion edits inline without mutating unit rate, preserves secondary UOM, and uses no extra popup", () => {
	assert.equal(
		existsSync(new URL("../src/departments/fabric-store/DcActualReceiptDialog.vue", import.meta.url)),
		false,
	)

	const composer = readFileSync(new URL("../src/components/stock/StockItemComposer.vue", import.meta.url), "utf8")
	assert.match(composer, /v-if="inlineEditable"/)
	assert.match(composer, /props\.purpose !== "DC Completion"/)

	const dialog = readFileSync(new URL("../src/departments/fabric-store/FabricStockOperationDialog.vue", import.meta.url), "utf8")
	assert.match(dialog, /:inline-editable="operation === 'stock_entry' && \(!editor\.protected_completion \|\| isDcCompletion\)"/)
	assert.match(dialog, /compareDcCompletionGroups/)
	assert.match(dialog, /second Delivery Challan/)
	assert.doesNotMatch(dialog, /syncDcCompletionRates/)
	assert.doesNotMatch(dialog, /DcActualReceiptDialog/)
	assert.doesNotMatch(dialog, /postDcWeightExcess/)

	for (const rel of [
		"../src/departments/fabric-store/DeliveryChallanWorkspace.vue",
		"../src/departments/cutting/simple/SimpleDeliveryChallanWorkspace.vue",
	]) {
		const source = readFileSync(new URL(rel, import.meta.url), "utf8")
		assert.doesNotMatch(source, /DcActualReceiptDialog/, rel)
		assert.doesNotMatch(source, /postDcWeightExcess/, rel)
	}
})
