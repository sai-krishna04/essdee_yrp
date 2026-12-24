import { moveColumnLabel, orderColumns } from "../../../../components/reports/columnLayout.js"
import { emptyView, filterCount, parseView } from "./sheetFilters.js"

export const MIN_COLUMN_WIDTH = 60
const LABEL_CHAR_PX = 9.2
const GROUP_CHAR_PX = 8.6
const CELL_PADDING_PX = 20
const MENU_BUTTON_PX = 22

const longestWord = (text) => Math.max(0, ...String(text || "").split(/\s+/).map((word) => word.length))

/** Narrowest width that keeps a header's longest word on one line at 1.1× text (headers wrap only between words), never below MIN_COLUMN_WIDTH. */
export function headerMinWidth(column) {
	const label = longestWord(column.label) * LABEL_CHAR_PX + CELL_PADDING_PX + MENU_BUTTON_PX
	const group = longestWord(column.group) * GROUP_CHAR_PX + CELL_PADDING_PX
	return Math.max(MIN_COLUMN_WIDTH, Math.ceil(Math.max(label, group)))
}

/** A viewer's sheet layout: column key `order`, `visibility` overrides by key, `frozen` keys, resized `widths` in px by key, the `filters` and `sorts` of sheetFilters.js, and `showCompleted`. */
export function emptySheetLayout() {
	return { order: [], visibility: {}, frozen: [], widths: {}, ...emptyView(), showCompleted: false }
}

const isPlainObject = (value) => Boolean(value) && typeof value === "object" && !Array.isArray(value)

export function parseSheetLayout(saved) {
	if (!isPlainObject(saved)) return emptySheetLayout()
	return {
		order: Array.isArray(saved.order) ? saved.order.map(String) : [],
		visibility: isPlainObject(saved.visibility) ? saved.visibility : {},
		frozen: Array.isArray(saved.frozen) ? saved.frozen.map(String) : [],
		widths: isPlainObject(saved.widths)
			? Object.fromEntries(Object.entries(saved.widths).filter(([, width]) => Number.isFinite(width) && width >= MIN_COLUMN_WIDTH))
			: {},
		...parseView(saved),
		showCompleted: saved.showCompleted === true,
	}
}

export function isLayoutCustomized(layout) {
	return Boolean(layout.order.length || Object.keys(layout.visibility).length || layout.frozen.length || Object.keys(layout.widths).length)
}

/** Column layout reset that keeps the filters, sorts and Show completed. */
export const resetColumns = (layout) => ({ ...emptySheetLayout(), filters: layout.filters, sorts: layout.sorts, showCompleted: layout.showCompleted })

export const hasSavedSheetState = (layout) => isLayoutCustomized(layout) || Boolean(filterCount(layout.filters) || layout.sorts.length || layout.showCompleted)

/** A `locked` column is always shown, frozen and first, in its definition order. */
export const isColumnVisible = (column, layout) => Boolean(column.locked) || (layout.visibility[column.key] ?? !column.defaultHidden)

export const isColumnFrozen = (column, layout) => Boolean(column.locked) || layout.frozen.includes(column.key)

/** Every column in the saved order, hidden ones included; locked columns first. */
export function orderedColumns(columns, layout) {
	const ordered = orderColumns(columns, layout.order, { labelOf: (column) => column.key })
	return [...columns.filter((column) => column.locked), ...ordered.filter((column) => !column.locked)]
}

/** Visible columns to render at their resized widths, never below their `minWidth` (headerMinWidth): frozen ones first, each flagged `frozen`, the last of them `lastFrozen`. */
export function arrangeColumns(columns, layout) {
	const visible = orderedColumns(columns, layout)
		.filter((column) => isColumnVisible(column, layout))
		.map((column) => {
			const minWidth = headerMinWidth(column)
			return { ...column, minWidth, width: Math.max(minWidth, layout.widths[column.key] ?? column.width) }
		})
	const pinned = visible.filter((column) => isColumnFrozen(column, layout))
	const rest = visible.filter((column) => !isColumnFrozen(column, layout))
	return [
		...pinned.map((column, index) => ({ ...column, frozen: true, lastFrozen: index === pinned.length - 1 })),
		...rest.map((column) => ({ ...column, frozen: false, lastFrozen: false })),
	]
}

/** Sticky `left` in px of each frozen column by key. */
export function frozenOffsets(arranged) {
	const offsets = {}
	let left = 0
	for (const column of arranged) {
		if (!column.frozen) break
		offsets[column.key] = left
		left += column.width
	}
	return offsets
}

/** Layout with column `key` dropped just before column `targetKey`. */
export function moveColumn(columns, layout, key, targetKey) {
	const order = orderedColumns(columns, layout).map((column) => column.key)
	const target = order.indexOf(targetKey)
	if (key === targetKey || target < 0 || columns.find((column) => column.key === key)?.locked) return layout
	return { ...layout, order: moveColumnLabel(order, key, target) }
}

export function setVisible(layout, key, visible) {
	return { ...layout, visibility: { ...layout.visibility, [key]: visible } }
}

export function setFrozen(layout, key, frozen) {
	const rest = layout.frozen.filter((entry) => entry !== key)
	return { ...layout, frozen: frozen ? [...rest, key] : rest }
}

export function setWidth(layout, key, width) {
	return { ...layout, widths: { ...layout.widths, [key]: Math.max(MIN_COLUMN_WIDTH, Math.round(width)) } }
}
