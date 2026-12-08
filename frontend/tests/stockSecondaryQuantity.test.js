import assert from "node:assert/strict"
import test from "node:test"
import { offersSecondaryQuantity } from "../src/utils/stockItemComposer.js"

test("secondary qty is offered on stock and purchase editors when the Item has a secondary UOM rule", () => {
	const fabric = { uoms: ["Roll", "Bag"], mandatory: ["Roll", "Bag"], default: null }
	for (const operation of ["stock_entry", "stock_update", "stock_reconciliation", "lot_transfer", "purchase_order"]) {
		assert.equal(offersSecondaryQuantity(operation, fabric), true, operation)
	}
	assert.equal(offersSecondaryQuantity("work_order", fabric), false)
	assert.equal(offersSecondaryQuantity("stock_entry", { uoms: [] }), false)
	assert.equal(offersSecondaryQuantity("stock_entry", null), false)
})
