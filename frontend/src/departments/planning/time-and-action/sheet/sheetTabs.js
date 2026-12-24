import { hideCompleted } from "./sheetFilters.js"
import { parseSheetLayout } from "./sheetLayout.js"

const SHEET_LAYOUT_KEY = "WebTimeAndActionSheet"
const ALLOCATION_TABS = ["finishing-allocation", "leave-allocation"]

/** The Excel's "Winter machine" and "Winter Manual" sheets. */
export const CUTTING_SHEET_TABS = [
	{ value: "machine", label: "Machine", cuttingType: "Machine", pendingQty: true },
	{ value: "manual", label: "Manual", cuttingType: "Manual", pendingQty: true },
]

/** The page tab of a `?tab=` value; anything else, including the old `sheet`, opens Machine. */
export function tabFromQuery(value) {
	if (ALLOCATION_TABS.includes(value) || CUTTING_SHEET_TABS.some((tab) => tab.value === value)) return value
	return CUTTING_SHEET_TABS[0].value
}

export const findSheetTab = (value) => CUTTING_SHEET_TABS.find((tab) => tab.value === value) || null

const isFullyDispatched = (row) => Number(row.dispatched_qty) > 0 && Number(row.pending_qty) <= 0

/** A cutting sheet's completed T&A (behind Show completed): its last action is done or it is fully dispatched. */
export const isCuttingRowCompleted = (row) => Boolean(row.is_completed) || isFullyDispatched(row)

/** Every T&A of the tab; Machine also lists T&As with no Cutting Type yet, so a new T&A is never hidden; its type is set there. */
export const rowsOfTab = (rows, tab) => rows.filter((row) => (row.cutting_type || CUTTING_SHEET_TABS[0].cuttingType) === tab.cuttingType)

/** Tab badges: the rows a sheet lists with Show completed off, the "X" of its "X of Y T&As". */
export const cuttingTabCounts = (rows) => Object.fromEntries(CUTTING_SHEET_TABS.map((tab) => [tab.value, hideCompleted(rowsOfTab(rows, tab), false, isCuttingRowCompleted).length]))

export const sheetLayoutKey = (tab) => `${SHEET_LAYOUT_KEY}:${tab.cuttingType}`

/** Starting layout of a sheet that has none saved: the old single sheet's, without its Cutting Type filter (the tab is that filter now). */
export function layoutFromLegacy(saved) {
	const layout = parseSheetLayout(saved)
	const { cutting_type: _cuttingType, ...filters } = layout.filters
	return { ...layout, filters }
}
