import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import test from "node:test"

import { coerceCell } from "../src/components/common/entryGrid.js"

const column = { type: "select", options: [{ label: "MAIN FABRIC ", value: "MAIN FABRIC " }, "Rib"] }

test("a select cell matches an allowed option that has stray spaces", () => {
	assert.deepEqual(coerceCell(column, "MAIN FABRIC"), { value: "MAIN FABRIC ", error: "" })
	assert.deepEqual(coerceCell(column, " main fabric "), { value: "MAIN FABRIC ", error: "" })
	assert.deepEqual(coerceCell(column, "rib"), { value: "Rib", error: "" })
})

test("a select cell still rejects values outside the allowed options", () => {
	assert.equal(coerceCell(column, "Lining").error, "Lining is not one of the allowed values.")
})

test("a typed link value matches a suggestion that has stray spaces", () => {
	const source = readFileSync(new URL("../src/components/common/LinkField.vue", import.meta.url), "utf8")
	assert.match(source, /String\(option\.name\)\.trim\(\) === query \|\| String\(option\.label\)\.trim\(\) === query/)
})
