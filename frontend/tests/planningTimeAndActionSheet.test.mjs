import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import test from "node:test"

import { PLANNING_WORKSPACES, visiblePlanningWorkspaces } from "../src/departments/planning/planningViews.js"
import { departments, getWorkspacePaths } from "../src/departments/registry.js"
import { cellText, cellTone, getSheetColumns, stepCard, updateTarget } from "../src/departments/planning/time-and-action/sheet/sheetColumns.js"
import {
	MIN_COLUMN_WIDTH, arrangeColumns, headerMinWidth, emptySheetLayout, frozenOffsets, isLayoutCustomized, moveColumn, parseSheetLayout, setFrozen, setVisible, setWidth,
} from "../src/departments/planning/time-and-action/sheet/sheetLayout.js"

const steps = [{ action: "CUTTING" }, { action: "SEWING" }]
const columns = getSheetColumns(steps)
const keys = (list) => list.map((column) => column.key)
const visibleKeys = (layout) => keys(arrangeColumns(columns, layout))

test("Planning shows a Time and Action card right after Time and Action Update", () => {
	const cardKeys = PLANNING_WORKSPACES.map((item) => item.key)
	assert.equal(cardKeys.indexOf("time_and_action_sheet"), cardKeys.indexOf("time_and_action_update") + 1)
	assert.deepEqual(visiblePlanningWorkspaces({ time_and_action_sheet: { can_read: true } }).map((item) => item.label), ["Time and Action"])
	const paths = getWorkspacePaths(departments.find((item) => item.key === "planning"))
	assert.deepEqual(paths.time_and_action_sheet, ["/planning/time-and-action"])
})

test("each action gets planned, rescheduled, actual and diff columns between the lot facts and status", () => {
	const all = keys(columns)
	assert.deepEqual(all.slice(0, 3), ["cutting_priority", "lot", "ppo"])
	assert.deepEqual(all.filter((key) => key.startsWith("CUTTING::")), ["CUTTING::planned", "CUTTING::rescheduled", "CUTTING::actual", "CUTTING::diff"])
	assert.ok(all.indexOf("SEWING::planned") > all.indexOf("CUTTING::diff"))
	assert.ok(all.indexOf("stage") > all.indexOf("SEWING::diff"))
	assert.equal(columns.find((column) => column.key === "CUTTING::actual").group, "CUTTING")
})

test("Finishing GRN Qty sits before Ironing and Packing and Dispatched Qty before Dispatch, as plain numbers", () => {
	const all = keys(getSheetColumns([{ action: "SEWING" }, { action: "IRONNING  AND PACKING" }, { action: "DISPATCH" }]))
	assert.equal(all.indexOf("finishing_grn_qty"), all.indexOf("IRONNING  AND PACKING::planned") - 1)
	assert.equal(all.indexOf("dispatched_qty"), all.indexOf("DISPATCH::planned") - 1)
	assert.ok(all.indexOf("finishing_grn_qty") > all.indexOf("SEWING::diff"))
	assert.ok(!keys(columns).includes("finishing_grn_qty") && !keys(columns).includes("dispatched_qty"))
	const column = getSheetColumns([{ action: "DISPATCH" }]).find((entry) => entry.key === "dispatched_qty")
	assert.equal(column.kind, "number")
	assert.equal(cellText(column, { dispatched_qty: 15915 }), "15,915")
	assert.equal(cellText(column, { dispatched_qty: null }), "")
})

const LEAD = ["cutting_priority", "lot", "ppo", "item", "season"]

test("default layout hides the optional columns, starts with Serial No, Lot, PPO, Style and Season, and freezes only Serial No", () => {
	const shown = visibleKeys(emptySheetLayout())
	assert.ok(shown.includes("lot") && shown.includes("CUTTING::actual"))
	assert.ok(!shown.includes("CUTTING::rescheduled") && !shown.includes("fabric"))
	const arranged = arrangeColumns(columns, emptySheetLayout())
	assert.deepEqual(arranged.slice(0, 5).map((column) => [column.label, column.frozen]), [["Serial No", true], ["Lot", false], ["PPO", false], ["Style", false], ["Season", false]])
	assert.equal(arranged[0].lastFrozen, true)
	for (const tab of [{ pendingQty: true }, {}]) assert.deepEqual(keys(getSheetColumns(steps, tab)).slice(0, 5), LEAD)
	assert.deepEqual(getSheetColumns(steps).filter((column) => column.locked).map((column) => column.key), ["cutting_priority"])
})

test("Serial No stays first, frozen and shown whatever the saved layout says", () => {
	const layout = { ...setFrozen(emptySheetLayout(), "cutting_priority", false), order: ["stage", "season", "cutting_priority"], visibility: { cutting_priority: false } }
	const arranged = arrangeColumns(columns, layout)
	assert.deepEqual(arranged.slice(0, 2).map((column) => [column.key, column.frozen]), [["cutting_priority", true], ["stage", false]])
	assert.equal(arranged[0].lastFrozen, true)
})

test("Lot, PPO, Style and Season can be hidden, frozen, unfrozen and dragged like any other column", () => {
	assert.ok(!visibleKeys(setVisible(emptySheetLayout(), "ppo", false)).includes("ppo"))
	const frozen = arrangeColumns(columns, setFrozen(setFrozen(emptySheetLayout(), "season", true), "lot", true))
	assert.deepEqual(frozen.slice(0, 4).map((column) => [column.key, column.frozen]), [["cutting_priority", true], ["lot", true], ["season", true], ["ppo", false]])
	const saved = arrangeColumns(columns, setFrozen({ ...emptySheetLayout(), frozen: [...LEAD.slice(1)] }, "item", false))
	assert.deepEqual(saved.slice(0, 5).map((column) => [column.key, column.frozen]), [["cutting_priority", true], ["lot", true], ["ppo", true], ["season", true], ["item", false]])
	assert.deepEqual(visibleKeys(moveColumn(columns, emptySheetLayout(), "season", "lot")).slice(0, 3), ["cutting_priority", "season", "lot"])
})

test("Serial No cannot be dragged; dropping before it lands right after it", () => {
	assert.deepEqual(moveColumn(columns, emptySheetLayout(), "cutting_priority", "stage").order, [])
	assert.deepEqual(visibleKeys(moveColumn(columns, emptySheetLayout(), "stage", "cutting_priority")).slice(0, 3), ["cutting_priority", "stage", "lot"])
})

test("frozen columns move to the left in their own order and get sticky offsets", () => {
	let layout = setFrozen(emptySheetLayout(), "stage", true)
	layout = setFrozen(layout, "qty", true)
	const arranged = arrangeColumns(columns, layout)
	assert.deepEqual(keys(arranged.slice(0, 4)), ["cutting_priority", "qty", "stage", "lot"])
	assert.deepEqual(arranged.slice(0, 4).map((column) => column.frozen), [true, true, true, false])
	const offsets = frozenOffsets(arranged)
	assert.equal(offsets.cutting_priority, 0)
	assert.equal(offsets.qty, arranged[0].width)
	assert.equal(offsets.stage, arranged[0].width + arranged[1].width)
	assert.equal(offsets.lot, undefined)
	assert.equal(arranged[2].lastFrozen, true)
})

test("dragging a column drops it before the target and keeps hidden columns in place", () => {
	const layout = moveColumn(columns, emptySheetLayout(), "stage", "qty")
	assert.equal(visibleKeys(layout)[5], "stage")
	assert.deepEqual(visibleKeys(moveColumn(columns, layout, "qty", "stage")).slice(5, 7), ["qty", "stage"])
	assert.equal(layout.order.length, columns.length)
})

test("hide and show override the column default", () => {
	const hidden = setVisible(emptySheetLayout(), "qty", false)
	assert.ok(!visibleKeys(hidden).includes("qty"))
	assert.ok(visibleKeys(setVisible(emptySheetLayout(), "cutting_priority", false)).includes("cutting_priority"))
	assert.ok(visibleKeys(setVisible(hidden, "CUTTING::rescheduled", true)).includes("CUTTING::rescheduled"))
	assert.equal(isLayoutCustomized(hidden), true)
	assert.equal(isLayoutCustomized(emptySheetLayout()), false)
})

test("a column missing from a saved order stays after the column it followed", () => {
	const saved = { ...emptySheetLayout(), order: ["stage", "item", "cutting_priority", "lot", "ppo"] }
	const shown = visibleKeys(saved)
	assert.deepEqual(shown.slice(0, 2), ["cutting_priority", "stage"])
	assert.deepEqual(shown.filter((key) => ["item", "lot", "ppo"].includes(key)), ["item", "lot", "ppo"])
	assert.ok(shown.includes("qty") && shown.includes("CUTTING::planned"))
})

test("saved layouts are parsed defensively", () => {
	assert.deepEqual(parseSheetLayout(null), emptySheetLayout())
	assert.deepEqual(parseSheetLayout({ order: "x", visibility: [], frozen: {} }), emptySheetLayout())
	assert.deepEqual(parseSheetLayout({ order: ["lot"], visibility: { lot: false }, frozen: ["lot"] }), { order: ["lot"], visibility: { lot: false }, frozen: ["lot"], widths: {}, filters: {}, sorts: [], showCompleted: false })
	assert.deepEqual(parseSheetLayout({ widths: { lot: 200, item: "wide", season: 5 } }).widths, { lot: 200 })
})

test("Status shows the delivery plan stage and the raw T&A status is an optional column", () => {
	const stage = columns.find((column) => column.key === "stage")
	const status = columns.find((column) => column.key === "status")
	assert.equal(stage.label, "Status")
	assert.equal(status.label, "T&A Status")
	assert.equal(status.defaultHidden, true)
	assert.equal(keys(columns).indexOf("status"), keys(columns).indexOf("stage") + 1)
	const row = { stage: "In sewing", status: "In Progress", steps: {} }
	assert.equal(cellText(stage, row), "In sewing")
	assert.equal(cellText(status, row), "In Progress")
	const shown = visibleKeys(emptySheetLayout())
	assert.ok(shown.includes("stage") && !shown.includes("status"))
})

test("resized widths are kept in the layout, never below the minimum, and cleared by reset", () => {
	const layout = setWidth(setWidth(emptySheetLayout(), "item", 321.6), "lot", 10)
	assert.deepEqual(layout.widths, { item: 322, lot: MIN_COLUMN_WIDTH })
	assert.equal(isLayoutCustomized(layout), true)
	assert.deepEqual(parseSheetLayout(JSON.parse(JSON.stringify(layout))), layout)
	const arranged = arrangeColumns(columns, layout)
	assert.equal(arranged.find((column) => column.key === "item").width, 322)
	assert.equal(arranged.find((column) => column.key === "season").width, columns.find((column) => column.key === "season").width)
	assert.deepEqual(emptySheetLayout().widths, {})
	assert.equal(isLayoutCustomized(emptySheetLayout()), false)
})

test("a column is never narrower than its longest header word, nor than the 60px floor", () => {
	assert.equal(headerMinWidth({ label: "Cutting Target / Day" }), Math.ceil(7 * 9.2 + 42))
	assert.equal(headerMinWidth({ label: "#" }), MIN_COLUMN_WIDTH)
	assert.ok(headerMinWidth({ label: "Diff", group: "Fabric receiving" }) >= Math.ceil(9 * 8.6 + 20))
	const allocation = { key: "cutting_allocation_qty", label: "Cutting Allocation Qty", width: 108 }
	const [arranged] = arrangeColumns([allocation], setWidth(emptySheetLayout(), "cutting_allocation_qty", 70))
	assert.equal(arranged.width, arranged.minWidth)
	assert.equal(arranged.minWidth, headerMinWidth(allocation))
})

test("frozen offsets follow the resized widths", () => {
	let layout = ["lot", "ppo", "item", "season", "stage"].reduce((current, key) => setFrozen(current, key, true), emptySheetLayout())
	layout = setWidth(setWidth(layout, "lot", 90), "item", 400)
	const arranged = arrangeColumns(columns, layout)
	const width = Object.fromEntries(arranged.map((column) => [column.key, column.width]))
	const serial = width.cutting_priority
	assert.deepEqual(frozenOffsets(arranged), { cutting_priority: 0, lot: serial, ppo: serial + 90, item: serial + 90 + width.ppo, season: serial + 490 + width.ppo, stage: serial + 490 + width.ppo + width.season })
})

test("dates show as DD-MM-YYYY and empty cells stay blank", () => {
	const row = { qty: 32469, start_date: "2026-06-11", steps: { CUTTING: { planned: "2026-07-03", actual: null, diff: 0 } } }
	const byKey = Object.fromEntries(columns.map((column) => [column.key, column]))
	assert.equal(cellText(byKey["CUTTING::planned"], row), "03-07-2026")
	assert.equal(cellText(byKey["CUTTING::actual"], row), "")
	assert.equal(cellText(byKey["CUTTING::diff"], row), "")
	assert.equal(cellText(byKey["SEWING::planned"], row), "")
	assert.equal(cellText(byKey.qty, row), "32,469")
})

test("delays are highlighted: late actuals, negative diffs and overdue pending actions", () => {
	const byKey = Object.fromEntries(columns.map((column) => [column.key, column]))
	const today = "2026-11-30"
	const late = { steps: { CUTTING: { planned: "2026-07-03", rescheduled: "2026-07-03", actual: "2026-07-06", diff: -2 } } }
	const early = { steps: { CUTTING: { planned: "2026-07-03", rescheduled: "2026-07-03", actual: "2026-07-01", diff: 2 } } }
	const overdue = { steps: { CUTTING: { planned: "2026-07-03", rescheduled: "2026-11-20", actual: null, diff: 0 } } }
	assert.equal(cellTone(byKey["CUTTING::actual"], late, today), "late")
	assert.equal(cellTone(byKey["CUTTING::diff"], late, today), "late")
	assert.equal(cellText(byKey["CUTTING::diff"], late), "-2")
	assert.equal(cellTone(byKey["CUTTING::actual"], early, today), "done")
	assert.equal(cellTone(byKey["CUTTING::diff"], early, today), "early")
	assert.equal(cellText(byKey["CUTTING::diff"], early), "+2")
	assert.equal(cellTone(byKey["CUTTING::planned"], overdue, today), "overdue")
	assert.equal(cellTone(byKey["CUTTING::planned"], late, today), "")
	assert.equal(cellTone(byKey.delay, { delay: -4 }, today), "late")
})

test("Serial No is the first column; Lot and PPO are separate columns, each blank for the other kind of T&A", () => {
	const byKey = Object.fromEntries(columns.map((column) => [column.key, column]))
	assert.equal(columns[0].label, "Serial No")
	assert.equal(byKey.ppo.label, "PPO")
	assert.equal(cellText(byKey.lot, { lot: "L-1", ppo: null }), "L-1")
	assert.equal(cellText(byKey.ppo, { lot: null, ppo: "PPO-1" }), "PPO-1")
	assert.equal(cellText(byKey.lot, { lot: null, ppo: "PPO-1" }), "")
	assert.equal(stepCard({ ppo: "PPO-1", steps: { CUTTING: { planned: "2026-07-03" } } }, "CUTTING").title, "PPO-1 · CUTTING")
})

test("a pendingQty tab shows the not yet dispatched qty as Pending Qty", () => {
	const qty = (tab) => getSheetColumns(steps, tab).find((column) => column.key === "qty")
	const row = { qty: 104, dispatched_qty: 20, pending_qty: 84 }
	assert.equal(cellText(qty({}), row), "104")
	assert.equal(cellText(qty({ pendingQty: true }), row), "84")
	assert.deepEqual([qty({}).label, qty({ pendingQty: true }).label], ["Planned Qty", "Pending Qty"])
})

test("hover card lists the action's dates as DD-MM-YYYY", () => {
	const row = { lot: "C0226-18", steps: { CUTTING: { lead_time: 10, planned: "2026-07-03", rescheduled: "2026-07-03", actual: "2026-07-06", diff: -2, reason: "Late fabric" } } }
	const card = stepCard(row, "CUTTING")
	assert.equal(card.title, "C0226-18 · CUTTING")
	assert.deepEqual(card.lines.map((line) => line.value), ["03-07-2026", "03-07-2026", "06-07-2026", "2 working days late", "10 days", "Late fabric"])
	assert.equal(stepCard({ steps: {} }, "CUTTING"), null)
})

const sheetSource = (file) => readFileSync(new URL(`../src/departments/planning/time-and-action/${file}`, import.meta.url), "utf8")

test("Lot and T&A cells open the update pop-up for the row's T&A, filtered to its Lot", () => {
	assert.deepEqual(updateTarget({ against: "SD YRP Lot", lot: "LOT-1", name: "TA-1" }), { lot: "LOT-1", ta: "TA-1" })
	assert.deepEqual(updateTarget({ against: "YRP Production Order", lot: "PO-1", name: "TA-2" }), { lot: "", ta: "TA-2" })
	const grid = sheetSource("sheet/SheetGrid.vue")
	assert.match(grid, /<button v-else-if="isUpdateLink\(column\) && cellText\(column, row\)" type="button" class="ta-sheet-link"/)
	assert.match(grid, /@click="emit\('open', updateTarget\(row\)\)"/)
	assert.doesNotMatch(grid, /RouterLink|PLANNING_ROUTES|title=/)
	const page = sheetSource("sheet/TimeAndActionSheet.vue")
	assert.match(page, /<TimeAndActionUpdateDialog v-model:visible="update.visible" :lot="update.lot" :ta="update.ta" @changed="load" \/>/)
})

test("update pop-up reuses the Update panel, guards unsaved changes and reports saves on close", () => {
	const dialog = sheetSource("sheet/TimeAndActionUpdateDialog.vue")
	assert.match(dialog, /<TimeAndActionUpdatePanel v-if="visible" :lot="lot" :ta="ta" @dirty="dirty = \$event" @changed="changed = true" \/>/)
	assert.match(dialog, /if \(!value && dirty.value\) \{\n\t\tdiscardVisible.value = true/)
	assert.match(dialog, /if \(changed.value\) emit\("changed"\)/)
	const panel = sheetSource("TimeAndActionUpdatePanel.vue")
	assert.match(panel, /function saved\(\) \{\n\temit\("changed"\)/)
})

test("headers wrap instead of truncating and their right edge resizes into the saved layout", () => {
	const grid = sheetSource("sheet/SheetGrid.vue")
	assert.match(grid, /thead th \{[^}]*position: sticky;[^}]*white-space: normal;[^}]*word-break: normal; overflow-wrap: normal; hyphens: none;/)
	assert.match(sheetSource("sheet/useColumnResize.js"), /Math\.max\(column\.minWidth \?\? MIN_COLUMN_WIDTH, column\.width \+ moveEvent\.clientX - startX\)/)
	assert.match(sheetSource("sheet/useColumnResize.js"), /onResize\(column\.key, resizing\.value\.width\)/)
	assert.doesNotMatch(grid, /\.ta-sheet-head__group \{[^}]*text-overflow/)
	assert.match(grid, /class="ta-sheet-resize"[^>]*@pointerdown\.stop\.prevent="startResize\(\$event, column\)"/)
	assert.match(grid, /useColumnResize\(\(\) => props\.columns, \(key, width\) => emit\("resize", key, width\)\)/)
	assert.match(grid, /frozenOffsets\(sizedColumns\.value\)/)
	assert.match(sheetSource("sheet/CuttingSheetView.vue"), /@resize="resizeColumn"/)
})

test("Status filters the loaded rows by their live stage (multi-select, empty = all); T&A State keeps the document-state filter", () => {
	const page = sheetSource("sheet/TimeAndActionSheet.vue")
	const view = sheetSource("sheet/CuttingSheetView.vue")
	assert.match(view, /<MultiSelectField v-model="stages" :options="stageOptions"[^>]*label="Status" placeholder="All statuses"/)
	assert.match(page, /<span class="common-field__label erp-field-label">T&A State<\/span>\s*<Select v-model="filters\.status" :options="STATE_OPTIONS"/)
	assert.match(view, /const stageOptions = computed\(\(\) => columnValues\(\{ key: "stage" \}, liveRows\.value\)\.filter\(Boolean\)/)
	assert.match(view, /stages\.value\.length \? liveRows\.value\.filter\(\(row\) => stages\.value\.includes\(row\.stage\)\) : liveRows\.value/)
	assert.match(page, /\.ta-page-tabs \{ margin-bottom: var\(--erp-space-4\); \}/)
})

test("Finishing Allocation headers resize like the sheet: shared composable, saved per user, applied to every unit table", () => {
	const table = sheetSource("finishing-allocation/UnitAllocationTable.vue")
	assert.match(table, /<span v-if="column\.label" class="ta-sheet-resize"[^>]*@pointerdown\.stop\.prevent="startResize\(\$event, column\)"/)
	assert.match(table, /useColumnResize\(columns, \(key, width\) => emit\("resize", key, width\)\)/)
	assert.match(table, /frozenOffsets\(sizedColumns\.value\)/)
	const tab = sheetSource("finishing-allocation/FinishingAllocationTab.vue")
	assert.match(tab, /@resize="\(key, width\) => updateLayout\(setWidth\(layout, key, width\)\)"/)
	assert.match(tab, /useSheetLayout\(FINISHING_LAYOUT_KEY\)/)
	assert.match(tab, /label="Reset layout"[^>]*:disabled="!isCustomized" @click="reset"/)
})
