import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import test from "node:test"

import { hideCompleted } from "../src/departments/planning/time-and-action/sheet/sheetFilters.js"
import {
	CUTTING_SHEET_TABS, cuttingTabCounts, isCuttingRowCompleted, layoutFromLegacy, rowsOfTab, sheetLayoutKey, tabFromQuery,
} from "../src/departments/planning/time-and-action/sheet/sheetTabs.js"

const rows = [
	{ name: "A", cutting_type: "Machine" },
	{ name: "B", cutting_type: "Manual" },
	{ name: "C", cutting_type: null },
	{ name: "D", cutting_type: "Machine" },
	{ name: "E", cutting_type: "" },
]
const tab = (value) => CUTTING_SHEET_TABS.find((item) => item.value === value)

test("cutting is split into Machine and Manual sheets like the Excel; a T&A with no Cutting Type yet shows on Machine", () => {
	assert.deepEqual(CUTTING_SHEET_TABS.map((item) => item.label), ["Machine", "Manual"])
	assert.deepEqual(rowsOfTab(rows, tab("machine")).map((row) => row.name), ["A", "C", "D", "E"])
	assert.deepEqual(rowsOfTab(rows, tab("manual")).map((row) => row.name), ["B"])
	assert.deepEqual(cuttingTabCounts(rows), { machine: 4, manual: 1 })
})

test("tab badges count only pending T&As, the X of the sheet's X of Y with Show completed off", () => {
	const pendingRows = [
		{ name: "Open", cutting_type: "Machine" },
		{ name: "Last action done", cutting_type: "Machine", is_completed: true },
		{ name: "Dispatched", cutting_type: "Machine", dispatched_qty: 10, pending_qty: 0 },
		{ name: "Manual open", cutting_type: "Manual" },
		{ name: "Manual done", cutting_type: "Manual", is_completed: true },
	]
	assert.deepEqual(cuttingTabCounts(pendingRows), { machine: 1, manual: 1 })
	const view = readFileSync(new URL("../src/departments/planning/time-and-action/sheet/CuttingSheetView.vue", import.meta.url), "utf8")
	assert.ok(view.includes("hideCompleted(props.rows, layout.value.showCompleted, isCuttingRowCompleted)"))
	assert.ok(view.includes("completedCount(props.rows, isCuttingRowCompleted)"))
})

test("every T&A of the tab is on the sheet; fully dispatched ones are completed, shown only with Show completed", () => {
	const dispatchRows = [
		{ name: "Open", cutting_type: "Manual", dispatched_qty: 20, pending_qty: 84 },
		{ name: "Done", cutting_type: "Manual", dispatched_qty: 104, pending_qty: 0 },
		{ name: "New", cutting_type: "Manual", dispatched_qty: 0, pending_qty: 0 },
		{ name: "Machine open", cutting_type: "Machine", dispatched_qty: 20, pending_qty: 84 },
		{ name: "Machine done", cutting_type: "Machine", dispatched_qty: 50, pending_qty: 0 },
		{ name: "Untyped done", cutting_type: "", dispatched_qty: 50, pending_qty: 0 },
	]
	assert.deepEqual(rowsOfTab(dispatchRows, tab("manual")).map((row) => row.name), ["Open", "Done", "New"])
	assert.deepEqual(rowsOfTab(dispatchRows, tab("machine")).map((row) => row.name), ["Machine open", "Machine done", "Untyped done"])
	assert.deepEqual(dispatchRows.filter(isCuttingRowCompleted).map((row) => row.name), ["Done", "Machine done", "Untyped done"])
	assert.deepEqual(cuttingTabCounts(dispatchRows), { machine: 1, manual: 2 })
})

test("a fully dispatched T&A with its last action done (F0826-34) is listed with Show completed on", () => {
	const manual = rowsOfTab([{ name: "TA-2026-00163", cutting_type: "Manual", is_completed: true, dispatched_qty: 12180, pending_qty: 0 }], tab("manual"))
	assert.deepEqual(hideCompleted(manual, true, isCuttingRowCompleted).map((row) => row.name), ["TA-2026-00163"])
	assert.deepEqual(hideCompleted(manual, false, isCuttingRowCompleted), [])
})

test("Machine and Manual both show the qty as Pending Qty", () => {
	assert.ok(CUTTING_SHEET_TABS.every((sheetTab) => sheetTab.pendingQty))
})

test("?tab= routes to a cutting sheet, Finishing or Leave Allocation; the old Sheet and Unassigned tabs open Machine", () => {
	assert.equal(tabFromQuery(undefined), "machine")
	assert.equal(tabFromQuery("sheet"), "machine")
	assert.equal(tabFromQuery("manual"), "manual")
	assert.equal(tabFromQuery("unassigned"), "machine")
	assert.equal(tabFromQuery("finishing-allocation"), "finishing-allocation")
	assert.equal(tabFromQuery("leave-allocation"), "leave-allocation")
	assert.equal(tabFromQuery("nonsense"), "machine")
})

test("each cutting sheet saves its layout, filters and sorts under its own user-settings key", () => {
	assert.deepEqual(CUTTING_SHEET_TABS.map(sheetLayoutKey), ["WebTimeAndActionSheet:Machine", "WebTimeAndActionSheet:Manual"])
})

test("a sheet without its own saved layout starts from the old single sheet's, minus its Cutting Type filter", () => {
	const legacy = { order: ["lot"], widths: { lot: 140 }, filters: { cutting_type: { values: ["Machine"] }, item: { values: ["X"] } }, sorts: [{ key: "cutting_priority", direction: "asc" }] }
	const layout = layoutFromLegacy(legacy)
	assert.deepEqual(layout.order, ["lot"])
	assert.deepEqual(layout.widths, { lot: 140 })
	assert.deepEqual(Object.keys(layout.filters), ["item"])
	assert.deepEqual(layout.sorts, [{ key: "cutting_priority", direction: "asc" }])
	assert.deepEqual(layoutFromLegacy(null).order, [])
})

const source = (file) => readFileSync(new URL(`../src/departments/planning/time-and-action/${file}`, import.meta.url), "utf8")

test("the page shows Machine and Manual tabs with counts, then Finishing and Leave Allocation", () => {
	const page = source("sheet/TimeAndActionSheet.vue")
	assert.match(page, /<Tab v-for="item in CUTTING_SHEET_TABS" :key="item.value" :value="item.value">\{\{ item.label \}\} <span class="ta-page-tabs__count">\{\{ counts\[item.value\] \}\}<\/span><\/Tab>/)
	assert.match(page, /<Tab value="finishing-allocation">Finishing Allocation <span v-if="finishingPending !== null" class="ta-page-tabs__count">\{\{ finishingPending \}\}<\/span><\/Tab><Tab value="leave-allocation">Leave Allocation<\/Tab>/)
	assert.match(page, /<CuttingSheetView v-if="sheetTab" :key="tab" ref="activeView" :tab="sheetTab"/)
	const view = source("sheet/CuttingSheetView.vue")
	assert.match(view, /useSheetLayout\(sheetLayoutKey\(props\.tab\), \{ fallback: layoutFromLegacy \}\)/)
})
