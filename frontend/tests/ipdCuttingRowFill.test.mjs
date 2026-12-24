import assert from "node:assert/strict"
import fs from "node:fs"
import test from "node:test"

import { fillColumn, fillRow, firstGroupEnd } from "../src/components/common/entryGrid.js"
import { COLUMN_SEPARATOR, panelGroupGrid } from "../src/departments/merch/ipd/sections/garmentGrids.js"

const key = (packing, part) => `${packing}${COLUMN_SEPARATOR}${part}`
const matrix = () => ({
	attributes: { primary: "Size" },
	panels: [{
		group_id: "Front",
		panel_value: "Front",
		panel_values: ["Front"],
		packing_values: ["Navy", "Red", "Black"],
		rows: [
			{ primary_value: "S", values: { Navy: { dia: "26", weight: 0.125 }, Red: { dia: "28", weight: 0.2 }, Black: { dia: null, weight: null } } },
			{ primary_value: "M", values: { Navy: { dia: null, weight: 0.15 }, Red: { dia: "30", weight: null }, Black: { dia: null, weight: null } } },
		],
	}],
})
const grid = () => panelGroupGrid(matrix(), matrix().panels[0], { diaOptions: ["26", "28", "30"] })

test("panel consumption columns are fixed narrow widths with a compact column fill", () => {
	const columns = grid().columns
	const dia = columns.find((column) => column.key === key("Navy", "dia"))
	const weight = columns.find((column) => column.key === key("Navy", "weight"))
	assert.deepEqual([dia.width, dia.configurable, dia.compact, dia.fill], [92, false, true, true])
	assert.deepEqual([weight.width, weight.configurable, weight.compact, weight.fill], [80, false, true, true])
})

test("panel consumption columns group each colour over its Dia and kg headings", () => {
	const columns = grid().columns
	assert.deepEqual(columns.map((column) => [column.group, column.heading]), [["Navy", "Dia"], ["Navy", "kg"], ["Red", "Dia"], ["Red", "kg"], ["Black", "Dia"], ["Black", "kg"]])
	assert.equal(columns[0].label, "Navy Dia")
	const entryGrid = fs.readFileSync(new URL("../src/components/common/EntryGrid.vue", import.meta.url), "utf8")
	assert.match(entryGrid, /<th v-for="group in columnGroups" :key="group\.key" scope="colgroup" :colspan="group\.span"/)
	assert.match(entryGrid, /\{\{ column\.heading \|\| column\.label \}\}/)
	// Only user-sized columns pin the table to pixel widths; fixed-only grids stretch to the card.
	assert.match(entryGrid, /width: hasTrailingColumn\.value \? `\$\{width\}px` : `max\(100%, \$\{width\}px\)`/)
})

test("the first column group ends where a field repeats", () => {
	assert.equal(firstGroupEnd(grid().columns), 1)
	assert.equal(firstGroupEnd([{ field: "dia" }, { field: "weight" }]), 1)
})

test("row fill copies the first colour's dia and kg across the row and overwrites filled cells", () => {
	const { rows, columns, model } = grid()
	const result = fillRow(model, rows, columns, 0)
	assert.deepEqual(result.model.S, {
		[key("Navy", "dia")]: "26", [key("Navy", "weight")]: 0.125,
		[key("Red", "dia")]: "26", [key("Red", "weight")]: 0.125,
		[key("Black", "dia")]: "26", [key("Black", "weight")]: 0.125,
	})
	assert.deepEqual(result.model.M, model.M)
	assert.equal(result.changes.length, 4)
})

test("row fill leaves cells alone when the first column's value is blank", () => {
	const { rows, columns, model } = grid()
	const result = fillRow(model, rows, columns, 1)
	assert.equal(result.model.M[key("Red", "dia")], "30")
	assert.equal(result.model.M[key("Red", "weight")], 0.15)
	assert.equal(result.model.M[key("Black", "weight")], 0.15)
	assert.equal(result.changes.length, 2)
})

test("row fill skips read-only rows and columns like the column fill", () => {
	const { rows, columns, model } = grid()
	const lockedColumns = columns.map((column) => column.key === key("Red", "dia") ? { ...column, readonly: true } : column)
	const result = fillRow(model, rows, lockedColumns, 0)
	assert.equal(result.model.S[key("Red", "dia")], "28")
	assert.equal(fillColumn(model, [{ ...rows[0], readonly: true }, rows[1]], columns, 0, "26").changes.length, 1)
})

test("the panel consumption grid turns on row fill and EntryGrid hides it when read-only", () => {
	const panel = fs.readFileSync(new URL("../src/departments/merch/ipd/sections/IpdPanelWiseGrids.vue", import.meta.url), "utf8")
	const entryGrid = fs.readFileSync(new URL("../src/components/common/EntryGrid.vue", import.meta.url), "utf8")
	assert.match(panel, /ref="consumptionGrid"[\s\S]*?\n\t+row-fill\n[\s\S]*?@update:model-value="update"/)
	assert.match(entryGrid, /const hasRowFill = computed\(\(\) => props\.rowFill && !props\.readonly\)/)
	assert.match(entryGrid, /<div v-if="hasRowFill" class="entry-grid__row-fill"[^>]*><span>\{\{ row\.label \}\}<\/span><Button v-if="!row\.readonly"[^>]*@click="applyRowFill\(rowIndex\)"/)
	assert.match(entryGrid, /function fillMinWidth\(column\) \{ return column\.compact \? columnMinWidth\(column\) : FILL_MIN_WIDTH \}/)
})
