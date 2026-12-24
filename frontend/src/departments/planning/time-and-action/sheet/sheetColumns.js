import { formatDisplayDate } from "../../../../utils/dateFormat.js"
import { CUTTING_COLUMNS } from "../cutting-allocation/cuttingAllocation.js"
import { dayCount, getRunningDelay } from "../timeAndAction.js"

const LEAD_COLUMNS = [
	{ key: "lot", label: "Lot", width: 132, kind: "lot" },
	{ key: "ppo", label: "PPO", width: 132, kind: "lot" },
	{ key: "item", label: "Style", width: 242 },
	{ key: "season", label: "Season", width: 121 },
	{ key: "master_description", label: "Action Master", width: 253, defaultHidden: true },
	{ key: "product_type", label: "Category", width: 132, defaultHidden: true },
	{ key: "fabric", label: "Fabric", width: 143, defaultHidden: true },
	{ key: "emblishment", label: "Embellishment", width: 143, defaultHidden: true },
	{ key: "sizes", label: "Sizes", width: 154, defaultHidden: true },
	{ key: "production_order", label: "Production Order", width: 154, defaultHidden: true },
	{ key: "assigned_person_name", label: "Assigned To", width: 165, defaultHidden: true },
	{ key: "qty", label: "Planned Qty", width: 110, kind: "number" },
	{ key: "start_date", label: "Start Date", width: 119, kind: "date", defaultHidden: true },
]
const TAIL_COLUMNS = [
	{ key: "end_date", label: "Expected Delivery", width: 132, kind: "date" },
	{ key: "delay", label: "Running Delay", width: 165, kind: "running" },
	{ key: "stage", label: "Status", width: 150 },
	{ key: "status", label: "T&A Status", width: 121, defaultHidden: true },
	{ key: "name", label: "T&A", width: 143, kind: "time-and-action" },
]
const STEP_PARTS = [
	{ field: "planned", label: "Planned", width: 114, kind: "step-date" },
	{ field: "rescheduled", label: "Rescheduled", width: 119, kind: "step-date", defaultHidden: true },
	{ field: "actual", label: "Actual", width: 114, kind: "step-date" },
	{ field: "diff", label: "Diff", width: 84, kind: "step-diff" },
]

/** Lot quantity column shown just before the step group of an action, by normalised action name. */
const QUANTITY_BEFORE_ACTION = {
	"ironning and packing": { key: "finishing_grn_qty", label: "Finishing GRN Qty", width: 120, kind: "number" },
	dispatch: { key: "dispatched_qty", label: "Dispatched Qty", width: 120, kind: "number" },
}

const normaliseAction = (action) => action.split(/\s+/).filter(Boolean).join(" ").toLowerCase()

const SERIAL_KEY = "cutting_priority"

/** Sheet columns: Serial No (the cutting priority) locked (always first and frozen), the Lot facts, the cutting allocation, then Planned / Rescheduled / Actual / Diff per action in `steps` order (Finishing GRN Qty before Ironing and Packing, Dispatched Qty before Dispatch), then Status (the delivery plan stage) and T&A Status.
 * A `pendingQty` tab shows the not yet dispatched qty as Pending Qty. */
export function getSheetColumns(steps, tab = {}) {
	const stepColumns = steps.flatMap(({ action }, index) => {
		const quantity = QUANTITY_BEFORE_ACTION[normaliseAction(action)]
		const parts = STEP_PARTS.map((part) => ({ ...part, key: `${action}::${part.field}`, group: action, band: index % 2 }))
		return quantity ? [quantity, ...parts] : parts
	})
	const lead = tab.pendingQty ? LEAD_COLUMNS.map((column) => (column.key === "qty" ? { ...column, label: "Pending Qty", source: "pending_qty" } : column)) : LEAD_COLUMNS
	const serial = CUTTING_COLUMNS.filter((column) => column.key === SERIAL_KEY).map((column) => ({ ...column, locked: true }))
	const cutting = CUTTING_COLUMNS.filter((column) => column.key !== SERIAL_KEY)
	return [...serial, ...lead, ...cutting, ...stepColumns, ...TAIL_COLUMNS]
}

/** Update pop-up target of a row: its T&A, filtered to its Lot when the T&A is against a Lot. */
export function updateTarget(row) {
	return { lot: row.against === "SD YRP Lot" ? row.lot : "", ta: row.name }
}

const stepOf = (column, row) => row.steps?.[column.group] || null

export function cellValue(column, row) {
	return column.group ? stepOf(column, row)?.[column.field] ?? null : row[column.source || column.key] ?? null
}

const NUMBER_KINDS = new Set(["number", "duration", "step-diff", "running"])
const DATE_KINDS = new Set(["date", "step-date"])

/** Sort and filter accessor of sheetFilters.js; a Diff counts only once the action has an actual date, a `blankZero` 0 is blank. */
export const sheetAccessor = {
	type: (column) => (NUMBER_KINDS.has(column.kind) ? "number" : DATE_KINDS.has(column.kind) ? "date" : "text"),
	value: (column, row) => {
		if (column.kind === "step-diff" && !stepOf(column, row)?.actual) return null
		const value = cellValue(column, row)
		return column.blankZero && !Number(value) ? null : value
	},
	text: (column, row) => cellText(column, row),
}

/** Display text of a cell; dates DD-MM-YYYY, a Diff only once the action has an actual date. */
export function cellText(column, row) {
	const value = cellValue(column, row)
	if (column.kind === "step-diff") {
		if (!stepOf(column, row)?.actual) return ""
		const days = Number(value) || 0
		return days > 0 ? `+${days}` : String(days)
	}
	if (column.kind === "running") return getRunningDelay(value).text
	if (column.kind === "duration") return Number(value) ? Number(value).toFixed(2) : ""
	if (value === null || value === "" || (column.blankZero && !Number(value))) return ""
	if (column.kind === "date" || column.kind === "step-date") return formatDisplayDate(value, "")
	if (column.kind === "number") return Number(value).toLocaleString("en-IN")
	return String(value)
}

/** Highlight: `late` (actual after the rescheduled date, negative Diff), `overdue` (no actual, date passed), `done`, `early`. */
export function cellTone(column, row, today) {
	if (column.kind === "running") return Number(row.delay) < 0 ? "late" : ""
	const step = stepOf(column, row)
	if (!step) return ""
	if (column.kind === "step-diff") {
		if (!step.actual) return ""
		return step.diff < 0 ? "late" : step.diff > 0 ? "early" : ""
	}
	if (column.field === "actual" && step.actual) return step.actual > step.rescheduled ? "late" : "done"
	if (column.field !== "actual" && !step.actual && step.rescheduled && step.rescheduled < today) return "overdue"
	return ""
}

function diffText(step) {
	if (!step.actual) return "Pending"
	const days = Number(step.diff) || 0
	if (!days) return "On time"
	return `${Math.abs(days)} working ${Math.abs(days) === 1 ? "day" : "days"} ${days < 0 ? "late" : "early"}`
}

/** Hover card content for one action of a row, or null when the T&A has no such action. */
export function stepCard(row, action) {
	const step = row.steps?.[action]
	if (!step) return null
	const lines = [
		{ label: "Planned", value: formatDisplayDate(step.planned) },
		{ label: "Rescheduled", value: formatDisplayDate(step.rescheduled) },
		{ label: "Actual", value: formatDisplayDate(step.actual, "Not done") },
		{ label: "Diff", value: diffText(step) },
		{ label: "Lead time", value: dayCount(Number(step.lead_time) || 0) },
	]
	if (step.reason) lines.push({ label: "Reason", value: step.reason })
	return { title: `${row.lot || row.ppo} · ${action}`, lines }
}
