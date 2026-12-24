<template>
	<section ref="gridRoot" tabindex="-1" class="entry-grid" :class="{ 'entry-grid--readonly': readonly, 'entry-grid--header-fill': hasAnyHeaderFill, 'entry-grid--grouped': columnGroups }" :aria-label="ariaLabel || title">
		<header v-if="hasToolbar" class="entry-grid__toolbar">
			<strong v-if="title">{{ title }}</strong>
			<span v-if="unitHint" class="entry-grid__unit">{{ unitHint }}</span>
			<template v-if="!readonly && tools.length">
				<span class="entry-grid__separator" aria-hidden="true" />
				<Button v-for="tool in tools" :key="tool" :label="TOOL_LABELS[tool]" :icon="TOOL_ICONS[tool]" text severity="secondary" size="small" @mousedown.prevent @click="runTool(tool)" />
			</template>
			<slot name="toolbar" />
			<span class="entry-grid__meta" role="status">{{ metaText }}</span>
		</header>
		<div ref="scroller" class="entry-grid__scroll">
			<table
				ref="table"
				class="entry-grid__table"
				role="grid"
				:aria-label="ariaLabel || title"
				:aria-rowcount="rows.length + headerRowCount"
				:aria-colcount="gridColumns.length + 1 + (isRemovable ? 1 : 0)"
				:aria-readonly="readonly || undefined"
				:style="tableStyle"
				@keydown="onKeydown"
				@copy="onCopy"
				@paste="onPaste"
				@entry-grid-finish-edit="finishCellEdit"
			>
				<colgroup>
					<col v-if="isRemovable" :style="{ width: `${SELECT_WIDTH}px` }">
					<col :style="{ width: `${rowHeaderWidth}px` }">
					<col v-for="(column, colIndex) in gridColumns" :key="column.key" :style="{ width: `${columnWidths[colIndex]}px` }">
					<col v-if="hasRowTotals" :style="{ width: `${TOTAL_WIDTH}px` }">
					<col v-if="hasTrailingColumn" :style="{ width: `${TRAILING_WIDTH}px` }">
				</colgroup>
				<thead>
					<tr v-if="columnGroups" role="row" aria-rowindex="1" class="entry-grid__group-row">
						<th aria-hidden="true" v-if="isRemovable" class="entry-grid__select" />
						<th aria-hidden="true" class="entry-grid__corner" />
						<th v-for="group in columnGroups" :key="group.key" scope="colgroup" :colspan="group.span" class="entry-grid__group-header">{{ group.label }}</th>
						<th aria-hidden="true" v-if="hasRowTotals" />
						<th aria-hidden="true" v-if="hasTrailingColumn" />
					</tr>
					<tr role="row" :aria-rowindex="headerRowCount">
						<th v-if="isRemovable" scope="col" class="entry-grid__select" @keydown.stop><input type="checkbox" class="entry-grid__checkbox" :checked="rowSelection.isAllSelected.value" :indeterminate="rowSelection.isPartlySelected.value" :disabled="!selectableKeys.length" :aria-label="`Select all ${title || ariaLabel || 'grid'} rows`" @change="rowSelection.toggleAll($event.target.checked)"></th>
						<th scope="col" class="entry-grid__corner" :class="{ 'entry-grid__index': isIndexHeader }" role="columnheader">{{ rowHeaderLabel }}</th>
						<template v-for="(column, colIndex) in gridColumns" :key="column.key">
							<th v-if="readonly || !column.fill" scope="col" role="columnheader" class="entry-grid__column-header" :class="alignClass(column)" :style="{ minWidth: `${columnMinWidth(column)}px` }">{{ column.heading || column.label }}<span v-if="columnResize.isResizable(colIndex)" class="report-col-resize child-grid-resize" aria-hidden="true" title="Drag to resize. Double-click to fit." @pointerdown="columnResize.start($event, colIndex)" @dblclick.prevent="columnResize.fit($event, colIndex)" /></th>
							<th v-else scope="col" role="columnheader" class="entry-grid__column-header entry-grid__fill-header" :class="[alignClass(column), { 'entry-grid__fill-header--compact': column.compact }]" :style="{ minWidth: `${headerMinWidth(column)}px` }">
								<span class="entry-grid__heading" :title="column.compact ? column.label : undefined"><span class="entry-grid__heading-text">{{ column.heading || column.label }}</span><Button v-if="column.compact" icon="pi pi-arrow-down" text size="small" class="entry-grid__compact-fill" :aria-label="`Fill ${column.label} column`" title="Fill this column" @keydown.stop @click="applyFill(colIndex)" /></span>
								<div class="entry-grid__fill" @keydown.stop @copy.stop @paste.stop>
									<LinkField v-if="isChoiceColumn(column)" :ref="(element) => setFillEditor(column.key, element)" class="entry-grid__link" :model-value="fillTexts[column.key] || ''" :doctype="column.doctype || ''" :filters="column.filters || {}" :search-handler="choiceSearch(column)" :dropdown="!column.compact" :show-open-button="false" :show-validation-message="false" placeholder="Select" :aria-label="`Fill ${column.label}`" :invalid="Boolean(fillErrors[column.key])" @update:model-value="setFillText(column.key, $event)" @validation="fillErrors[column.key] = $event.message" />
									<input v-else :value="fillTexts[column.key] || ''" class="entry-grid__box entry-grid__fill-input" :inputmode="column.type === 'number' ? 'decimal' : undefined" :placeholder="column.type === 'number' ? 'Value' : 'Text'" :aria-label="`Fill ${column.label}`" @input="setFillText(column.key, $event.target.value)" @keydown.enter.prevent="applyFill(colIndex)">
									<Button v-if="!column.compact" label="Fill" outlined :aria-label="`Fill ${column.label} column`" @click="applyFill(colIndex)" />
								</div>
								<small v-if="fillErrors[column.key]" class="entry-grid__fill-error" role="alert">{{ fillErrors[column.key] }}</small>
								<span v-if="columnResize.isResizable(colIndex)" class="report-col-resize child-grid-resize" aria-hidden="true" title="Drag to resize. Double-click to fit." @pointerdown="columnResize.start($event, colIndex)" @dblclick.prevent="columnResize.fit($event, colIndex)" />
							</th>
						</template>
						<th v-if="hasRowTotals" scope="col" class="entry-grid__number">{{ totalLabel }}</th>
						<th v-if="hasTrailingColumn" scope="col" class="entry-grid__trailing"><ChildGridSettings :title="title || ariaLabel || 'grid'" :columns="schemaColumns" :visible-columns="gridColumns" :save="gridSettings.save" :reset="gridSettings.reset" /></th>
					</tr>
				</thead>
				<tbody>
					<tr v-for="(row, rowIndex) in rows" :key="row.key" role="row" :aria-rowindex="rowIndex + 1 + headerRowCount">
						<td v-if="isRemovable" class="entry-grid__select" @keydown.stop><input type="checkbox" class="entry-grid__checkbox" data-row-select tabindex="-1" :checked="rowSelection.isSelected(row.key)" :disabled="row.removable === false" :aria-label="`Select ${row.label}`" @change="rowSelection.toggle(row.key, $event.target.checked)"></td>
						<th scope="row" role="rowheader" class="entry-grid__row-header" :class="{ 'entry-grid__index': isIndexHeader }"><div v-if="hasRowFill" class="entry-grid__row-fill" @keydown.stop><span>{{ row.label }}</span><Button v-if="!row.readonly" icon="pi pi-arrow-right" text size="small" :aria-label="`Fill ${row.label} row`" :title="rowFillTitle(row)" @click="applyRowFill(rowIndex)" /></div><DocumentLink v-else-if="row.link_doctype" :doctype="row.link_doctype" :name="row.link_name" :label="row.label" /><template v-else>{{ row.label }}</template></th>
						<td
							v-for="(column, colIndex) in gridColumns"
							:key="column.key"
							role="gridcell"
							:class="['entry-grid__cell', alignClass(column)]"
							:data-row="rowIndex"
							:data-col="colIndex"
							:tabindex="isActive(rowIndex, colIndex) ? 0 : -1"
							:aria-selected="isSelected(rowIndex, colIndex) || undefined"
							:aria-readonly="!isEditable(rowIndex, colIndex) || undefined"
							:aria-invalid="Boolean(cellError(rowIndex, colIndex)) || undefined"
							:title="cellError(rowIndex, colIndex) || undefined"
							@mousedown="onCellMousedown($event, rowIndex, colIndex)"
							@mouseenter="onCellMouseenter(rowIndex, colIndex)"
							@click="onCellClick($event, rowIndex, colIndex)"
							@dblclick="column.type !== 'check' && startEdit('edit')"
						>
							<template v-if="isEditing(rowIndex, colIndex)">
								<LinkField v-if="isChoiceColumn(column)" ref="editor" class="entry-grid__link" :model-value="rawValue(rowIndex, colIndex)" :doctype="column.doctype || ''" :filters="column.filters || {}" :search-handler="choiceSearch(column)" :show-open-button="false" :aria-label="cellLabel(row, column)" :invalid="Boolean(cellError(rowIndex, colIndex))" :aria-describedby="cellError(rowIndex, colIndex) ? `${gridId}-error` : undefined" :show-validation-message="false" cell-editor @validation="linkValidation" @select="commitLink($event.name)" @clear="commitLink('')" @finish="onChoiceTab" @cancel="stopEdit" />
								<input v-else ref="editor" v-model="editText" class="entry-grid__box entry-grid__input" :class="alignClass(column)" :inputmode="column.type === 'number' ? 'decimal' : undefined" :aria-label="cellLabel(row, column)" @keydown="onEditorKeydown" @blur="commitEdit()">
							</template>
							<div v-else class="entry-grid__box" :class="boxClasses(rowIndex, colIndex)" :title="cellError(rowIndex, colIndex) || derivedTitle(rowIndex, colIndex)"><DocumentLink v-if="cellTarget(rowIndex, colIndex)" v-bind="cellTarget(rowIndex, colIndex)" :label="cellText(rowIndex, colIndex)" /><template v-else>{{ cellText(rowIndex, colIndex) }}</template></div>
						</td>
						<td v-if="hasRowTotals" class="entry-grid__total entry-grid__number">{{ formatTotal(rowTotal(modelValue, row, gridColumns)) }}</td>
						<td v-if="hasTrailingColumn" />
					</tr>
				</tbody>
				<tfoot v-if="hasColumnTotals">
					<tr role="row">
						<td v-if="isRemovable" class="entry-grid__select" />
						<th scope="row" class="entry-grid__row-header">{{ totalLabel }}</th>
						<td v-for="column in gridColumns" :key="column.key" class="entry-grid__footer-total" :class="alignClass(column)">{{ column.type === "number" ? formatTotal(totals_[column.key]) : "" }}</td>
						<td v-if="hasRowTotals" class="entry-grid__footer-total entry-grid__number">{{ formatTotal(grandTotal) }}</td>
						<td v-if="hasTrailingColumn" />
					</tr>
				</tfoot>
			</table>
		</div>
		<footer v-if="rowSelection.selected.value.length" class="entry-grid__footer">
			<span>{{ rowSelection.selected.value.length }} selected</span>
			<Button label="Delete" icon="pi pi-trash" severity="danger" size="small" @click="deleteSelectedRows" />
		</footer>
		<p :id="`${gridId}-error`" class="entry-grid__error" role="status" aria-live="polite">{{ activeError }}</p>
	</section>
</template>

<script setup>
import Button from "primevue/button"
import { computed, inject, nextTick, onBeforeUnmount, ref, useId, watch } from "vue"

import LinkField from "./LinkField.vue"
import ChildGridSettings from "./childGrid/ChildGridSettings.vue"
import { enterTarget, isConfigurable, isRowBlank, labelWidth, layoutWidths, minColumnWidth } from "./childGrid/childGridColumns.js"
import { isCaretAtEdge } from "./childGrid/entryTable.js"
import { useRowSelection } from "./childGrid/rowSelection.js"
import { useColumnResize } from "./childGrid/useColumnResize.js"
import { useContainerWidth, useGridColumns } from "./childGrid/useGridColumns.js"
import DocumentLink from "./DocumentLink.vue"
import { linkFieldTarget } from "../../utils/linkTarget.js"
import {
	ENTRY_GRID_INVALID_KEY,
	applyBlock,
	cellValue,
	clearRange,
	coerceCell,
	columnMinWidth,
	columnTotals,
	displayCell,
	fillColumn,
	fillDown,
	fillRight,
	fillRow,
	firstGroupEnd,
	isCellEditable,
	isChoiceColumn,
	isPrintableKey,
	moveCell,
	normalizeRange,
	parsePastedBlock,
	pasteReportText,
	rangeMatrix,
	rangeSize,
	rowHeaderColumnWidth,
	rowTotal,
	sameForAll,
	searchOptions,
	setCells,
	toTsv,
} from "./entryGrid.js"

const TOOL_LABELS = { fillRight: "Fill right", fillDown: "Fill down", sameForAll: "Same for all colours", paste: "Paste", clear: "Clear" }
const TOOL_ICONS = { fillRight: "pi pi-arrow-right", fillDown: "pi pi-arrow-down", sameForAll: "pi pi-clone", paste: "pi pi-clipboard", clear: "pi pi-eraser" }
const ARROWS = { ArrowUp: "up", ArrowDown: "down", ArrowLeft: "left", ArrowRight: "right" }
const INDEX_HEADER = "#"
const FILL_MIN_WIDTH = 220
const TOTAL_WIDTH = 110
const TRAILING_WIDTH = 44
const SELECT_WIDTH = 32
const ROW_FILL_WIDTH = 32

const props = defineProps({
	rows: { type: Array, default: () => [] },
	columns: { type: Array, default: () => [] },
	modelValue: { type: Object, default: () => ({}) },
	readonly: { type: Boolean, default: false },
	title: { type: String, default: "" },
	unitHint: { type: String, default: "" },
	meta: { type: String, default: "" },
	ariaLabel: { type: String, default: "" },
	rowHeaderLabel: { type: String, default: "" },
	errors: { type: Object, default: () => ({}) },
	derived: { type: Object, default: () => ({}) },
	totals: { type: String, default: "", validator: (value) => ["", "row", "column", "both"].includes(value) },
	totalLabel: { type: String, default: "Total" },
	toolbar: { type: Array, default: () => ["fillRight", "fillDown", "paste", "clear"] },
	removableRows: { type: Boolean, default: false },
	fillShortcuts: { type: Boolean, default: true },
	// Row-header button that copies the row's first column group across the row.
	rowFill: { type: Boolean, default: false },
	validationField: { type: String, default: "" },
	addRow: { type: Function, default: null },
	settingsDoctype: { type: String, default: "" },
	settingsChildDoctype: { type: String, default: "" },
	// Data matrices (sizes, colours, panels): every column stays visible; settings only reorder and resize.
	lockColumns: { type: Boolean, default: false },
})
const emit = defineEmits(["update:modelValue", "change", "paste-report", "remove-row"])

const gridId = `entry-grid-${useId()}`
const gridRoot = ref(null)
const table = ref(null)
const scroller = ref(null)
const editor = ref(null)
const fillEditors = {}
const fillTexts = ref({})
const fillErrors = ref({})
const active = ref({ row: 0, col: 0 })
const anchor = ref({ row: 0, col: 0 })
const editing = ref("")
const editText = ref("")
const report = ref("")
const invalidCells = ref({})
let dragging = false
let dragged = false

const activeError = computed(() => cellError(active.value.row, active.value.col))
const tools = computed(() => props.toolbar)
const hasToolbar = computed(() => Boolean(props.title || props.meta || report.value || tools.value.length))
const range = computed(() => normalizeRange(anchor.value, active.value))
const selectedCount = computed(() => { const size = rangeSize(range.value); return size.rows * size.cols })
const metaText = computed(() => selectedCount.value > 1 ? `${selectedCount.value} cells selected` : report.value || props.meta)
const hasRowTotals = computed(() => ["column", "both"].includes(props.totals))
const hasColumnTotals = computed(() => ["row", "both"].includes(props.totals))
const totals_ = computed(() => columnTotals(props.modelValue, props.rows, gridColumns.value))
const grandTotal = computed(() => Object.values(totals_.value).reduce((sum, value) => sum + value, 0))
const hasAnyHeaderFill = computed(() => gridColumns.value.some(hasHeaderFill))
// Consecutive columns sharing a `group` get one spanning header above their own headings.
const columnGroups = computed(() => gridColumns.value.some((column) => column.group) ? gridColumns.value.reduce((groups, column) => {
	const last = groups.at(-1)
	if (column.group && last?.label === column.group) last.span += 1
	else groups.push({ key: column.key, label: column.group || "", span: 1 })
	return groups
}, []) : null)
const headerRowCount = computed(() => columnGroups.value ? 2 : 1)
const schemaColumns = computed(() => props.columns.map((column) => ({
	...column,
	width: column.width || Math.max(columnMinWidth(column), labelWidth(column.label)),
	...(props.lockColumns ? { reqd: 1 } : {}),
})))
const gridSettings = useGridColumns(schemaColumns, { parentDoctype: () => props.settingsDoctype, childDoctype: () => props.settingsChildDoctype })
const gridColumns = gridSettings.visibleColumns
const canAddRows = computed(() => !props.readonly && typeof props.addRow === "function")
const isIndexHeader = computed(() => props.rowHeaderLabel === INDEX_HEADER)
const hasRowFill = computed(() => props.rowFill && !props.readonly)
const rowHeaderWidth = computed(() => rowHeaderColumnWidth(props.rows, isIndexHeader.value) + (hasRowFill.value ? ROW_FILL_WIDTH : 0))
const isRemovable = computed(() => props.removableRows && !props.readonly)
const hasTrailingColumn = computed(() => gridSettings.canConfigure.value && schemaColumns.value.some(isConfigurable))
const selectableKeys = computed(() => isRemovable.value ? props.rows.filter((row) => row.removable !== false).map((row) => row.key) : [])
const rowSelection = useRowSelection(selectableKeys)
const scrollerWidth = useContainerWidth(scroller)
const reservedWidth = computed(() => (isRemovable.value ? SELECT_WIDTH : 0) + rowHeaderWidth.value + (hasRowTotals.value ? TOTAL_WIDTH : 0) + (hasTrailingColumn.value ? TRAILING_WIDTH : 0))
const layoutColumnWidths = computed(() => {
	if (!gridSettings.canConfigure.value) return gridColumns.value.map(headerMinWidth)
	const widths = layoutWidths(gridColumns.value, Math.max(scrollerWidth.value - 2, 0), reservedWidth.value)
	return widths.map((width, index) => hasHeaderFill(gridColumns.value[index]) ? Math.max(width, fillMinWidth(gridColumns.value[index])) : width)
})
const columnResize = useColumnResize({
	columns: gridColumns,
	widths: layoutColumnWidths,
	minimums: computed(() => gridColumns.value.map((column) => hasHeaderFill(column) ? fillMinWidth(column) : minColumnWidth(column))),
	save: gridSettings.save,
	enabled: gridSettings.canConfigure,
})
const columnWidths = computed(() => columnResize.liveWidths.value || layoutColumnWidths.value)
const tableStyle = computed(() => {
	const width = reservedWidth.value + columnWidths.value.reduce((sum, columnWidth) => sum + columnWidth, 0)
	return { width: hasTrailingColumn.value ? `${width}px` : `max(100%, ${width}px)`, "--entry-grid-select-width": isRemovable.value ? `${SELECT_WIDTH}px` : "0px" }
})

watch(() => [props.rows.length, gridColumns.value.length], clampActive)

const invalidRegistry = inject(ENTRY_GRID_INVALID_KEY, null)
const liveInvalidCells = computed(() => {
	const rowKeys = new Set(props.rows.map((row) => row.key))
	const colKeys = new Set(gridColumns.value.map((column) => column.key))
	return Object.values(invalidCells.value).filter((cell) => rowKeys.has(cell.rowKey) && colKeys.has(cell.colKey))
})
if (invalidRegistry) watch(liveInvalidCells, (cells) => invalidRegistry.report(gridId, cells.length, {
	field: props.validationField, cells, focusCell,
}), { immediate: true })

function clampActive() {
	const row = Math.min(active.value.row, Math.max(props.rows.length - 1, 0))
	const col = Math.min(active.value.col, Math.max(gridColumns.value.length - 1, 0))
	active.value = { row, col }
	anchor.value = { row, col }
}
function cellKey(row, col) { return `${props.rows[row]?.key}\u001f${gridColumns.value[col]?.key}` }
function isEditable(row, col) { return !props.readonly && isCellEditable(props.rows, gridColumns.value, row, col) }
function isActive(row, col) { return active.value.row === row && active.value.col === col }
function isEditing(row, col) { return Boolean(editing.value) && isActive(row, col) }
function isSelected(row, col) {
	const { top, bottom, left, right } = range.value
	return selectedCount.value > 1 && row >= top && row <= bottom && col >= left && col <= right
}
function alignClass(column) { return column.align === "right" || (column.type === "number" && column.align !== "left") ? "entry-grid__number" : "" }
function normalizedOptions(column) { return (Array.isArray(column.options) ? column.options : []).map((option) => typeof option === "object" ? option : { value: option, label: option }) }
function choiceSearch(column) {
	if (column.type === "link" && column.searchHandler) return column.searchHandler
	if (column.type === "link" && (!Array.isArray(column.options) || !column.options.length)) return null
	const options = normalizedOptions(column).map((option) => ({ name: option.value, label: option.label }))
	return (query) => searchOptions(options, query)
}
function editorElement(reference) { return Array.isArray(reference) ? reference[0] : reference }
function cellLabel(row, column) { return `${row.label} ${column.label}` }
function cellTarget(row, col) {
	const record = { ...props.rows[row], ...props.modelValue[props.rows[row].key] }
	const column = gridColumns.value[col]
	if (!["Link", "Dynamic Link"].includes(column.fieldtype)) return null
	const value = rawValue(row, col)
	return linkFieldTarget({ ...column, value, link_name: column.linkName ? column.linkName(value, record) : column.link_name }, record)
}
function rawValue(row, col) { return cellValue(props.modelValue, props.rows[row].key, gridColumns.value[col].key) }
function cellError(row, col) {
	return invalidCells.value[cellKey(row, col)]?.message || props.errors?.[props.rows[row]?.key]?.[gridColumns.value[col]?.key] || ""
}
function derivedTitle(row, col) {
	const value = props.derived?.[props.rows[row].key]?.[gridColumns.value[col].key]
	return typeof value === "string" ? value : ""
}
function cellText(row, col) {
	const invalid = invalidCells.value[cellKey(row, col)]
	return invalid ? invalid.value : displayCell(gridColumns.value[col], rawValue(row, col))
}
function boxClasses(row, col) {
	return {
		"is-active": isActive(row, col),
		"is-selected": isSelected(row, col),
		"is-error": Boolean(cellError(row, col)),
		"is-derived": Boolean(props.derived?.[props.rows[row].key]?.[gridColumns.value[col].key]),
		"is-readonly": !isEditable(row, col),
	}
}
function formatTotal(value) { return Number(value || 0).toLocaleString("en-IN", { maximumFractionDigits: 4 }) }

function focusActive() {
	nextTick(() => {
		const cell = table.value?.querySelector(`td[data-row="${active.value.row}"][data-col="${active.value.col}"]`)
		cell?.focus({ preventScroll: true })
		cell?.scrollIntoView?.({ block: "nearest", inline: "nearest" })
	})
}
function select(position, extend = false) {
	active.value = position
	if (!extend) anchor.value = position
	focusActive()
}
function focusCell(rowKey, colKey) {
	const row = rowKey == null ? 0 : props.rows.findIndex((candidate) => candidate.key === rowKey)
	const col = colKey == null || colKey === '' ? 0 : gridColumns.value.findIndex((candidate) => candidate.key === colKey)
	if (row < 0 || col < 0 || !props.rows.length || !gridColumns.value.length) return false
	select({ row, col })
	return true
}

function emitChanges(model, changes) {
	if (!changes.length) return
	for (const change of changes) delete invalidCells.value[`${change.rowKey}\u001f${change.colKey}`]
	emit("update:modelValue", model)
	emit("change", changes)
}
function markInvalid(cells) {
	invalidCells.value = { ...invalidCells.value, ...Object.fromEntries(cells.map((cell) => [`${cell.rowKey}\u001f${cell.colKey}`, cell])) }
}

function startEdit(mode, initial = null) {
	const { row, col } = active.value
	if (editing.value || !isEditable(row, col)) return
	const column = gridColumns.value[col]
	if (column.type === "check") { toggleCheck(); return }
	editing.value = mode
	const current = rawValue(row, col)
	editText.value = initial ?? (current === null ? "" : String(current))
	nextTick(() => focusEditor(column, mode, initial))
}
function focusEditor(column, mode, query) {
	const element = editorElement(editor.value)
	if (isChoiceColumn(column)) { element?.open(query ?? ""); return }
	element?.focus?.()
	if (mode === "edit") element?.select?.()
}
function stopEdit() {
	editing.value = ""
	focusActive()
}
function finishCellEdit() {
	if (!editing.value) return
	const { row, col } = active.value
	if (!isChoiceColumn(gridColumns.value[col])) { commitEdit(); return }
	const element = editorElement(editor.value)
	const value = element?.finishEdit()
	delete invalidCells.value[cellKey(row, col)]
	if (value != null) {
		editText.value = value
		commitEdit(null, { picked: true, focus: false })
	} else editing.value = ""
}
function commitEdit(direction = null, { picked = false, focus = true } = {}) {
	if (!editing.value) return
	const { row, col } = active.value
	const column = gridColumns.value[col]
	if (isChoiceColumn(column) && !picked) { stopEdit(); return }
	saveCellEdit(row, col)
	editing.value = ""
	if (direction) move(direction)
	else if (focus) focusActive()
}
function saveCellEdit(row, col) {
	const column = gridColumns.value[col]
	const { value, error } = coerceCell(column, editText.value)
	const cell = { rowKey: props.rows[row].key, colKey: column.key }
	if (error) markInvalid([{ ...cell, value: editText.value, message: error }])
	else if (value !== rawValue(row, col) || invalidCells.value[cellKey(row, col)]) emitChanges(setCells(props.modelValue, [{ ...cell, value }]), [{ ...cell, value }])
}
function linkValidation({ message, query }) {
	const { row, col } = active.value
	if (!editing.value || !props.rows[row] || !gridColumns.value[col]) return
	if (message) markInvalid([{ rowKey: props.rows[row].key, colKey: gridColumns.value[col].key, value: query, message }])
	else delete invalidCells.value[cellKey(row, col)]
}
function commitLink(value) {
	editText.value = value ?? ""
	commitEdit(null, { picked: true })
}

function hasHeaderFill(column) { return !props.readonly && Boolean(column.fill) }
function fillMinWidth(column) { return column.compact ? columnMinWidth(column) : FILL_MIN_WIDTH }
function headerMinWidth(column) { return hasHeaderFill(column) ? Math.max(columnMinWidth(column), fillMinWidth(column)) : columnMinWidth(column) }
function setFillEditor(key, element) {
	if (element) fillEditors[key] = element
	else delete fillEditors[key]
}
function setFillText(key, value) {
	fillTexts.value[key] = value
	fillErrors.value[key] = ""
}
function applyFill(col) {
	const column = gridColumns.value[col]
	if (!column || !hasHeaderFill(column)) return
	const raw = fillValue(column)
	if (raw === undefined) return
	const { value, error } = String(raw ?? "").trim() ? coerceCell(column, raw) : { error: `Enter a ${column.label} to fill.` }
	fillErrors.value[column.key] = error || ""
	if (error) return
	const result = fillColumn(props.modelValue, props.rows, gridColumns.value, col, value)
	emitChanges(result.model, result.changes)
	report.value = `Filled ${result.changes.length} rows`
}
function rowFillTitle(row) {
	const sources = gridColumns.value.slice(0, firstGroupEnd(gridColumns.value) + 1).map((column) => column.label)
	return `Copy ${sources.join(", ")} across ${row.label}`
}
function applyRowFill(row) {
	if (!hasRowFill.value || props.rows[row]?.readonly) return
	const result = fillRow(props.modelValue, props.rows, gridColumns.value, row)
	emitChanges(result.model, result.changes)
	report.value = result.changes.length ? `Filled ${result.changes.length} cells` : `Enter ${props.rows[row].label} values in the first columns to fill the row.`
}
function fillValue(column) {
	const text = fillTexts.value[column.key] ?? ""
	if (!isChoiceColumn(column)) return text
	const fillEditor = fillEditors[column.key]
	if (!fillEditor) return text
	const value = fillEditor.finishEdit({ validate: true })
	return value === undefined ? undefined : value ?? text
}
function toggleCheck() {
	const { row, col } = active.value
	if (!isEditable(row, col)) return
	const cell = { rowKey: props.rows[row].key, colKey: gridColumns.value[col].key, value: Number(rawValue(row, col)) ? 0 : 1 }
	emitChanges(setCells(props.modelValue, [cell]), [cell])
}

function move(direction, extend = false) {
	const bounds = { rows: props.rows.length, cols: gridColumns.value.length }
	select(moveCell(active.value, direction, bounds, isEditable), extend)
}
function tabTarget(backwards) {
	const bounds = { rows: props.rows.length, cols: gridColumns.value.length }
	const next = moveCell(active.value, backwards ? "previous" : "next", bounds, isEditable)
	const index = (cell) => cell.row * bounds.cols + cell.col
	const wrapped = backwards ? index(next) >= index(active.value) : index(next) <= index(active.value)
	return wrapped ? null : next
}

function onEditorKeydown(event) {
	if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); stopEdit(); return }
	if (event.key === "Enter") {
		event.preventDefault(); event.stopPropagation()
		if (event.shiftKey) { commitEdit("up"); return }
		commitEdit()
		enterNext()
		return
	}
	if (event.key === "Tab") {
		const target = tabTarget(event.shiftKey)
		event.stopPropagation()
		if (!target) { commitEdit(); return }
		event.preventDefault()
		commitEdit()
		select(target)
		return
	}
	if (editing.value === "replace" && ARROWS[event.key] && !event.altKey && isCaretAtEdge(event.target, event.key)) {
		event.preventDefault(); event.stopPropagation(); commitEdit(ARROWS[event.key])
	}
}

function onChoiceTab(event) {
	const target = tabTarget(event.shiftKey)
	finishCellEdit()
	if (target) { event.preventDefault(); select(target) }
}

function onKeydown(event) {
	if (event.target?.closest?.("a")) return
	if (editing.value) { cancelEditKey(event); return }
	if (!canHandleGridKey(event)) return
	if (handleShortcut(event) || handleNavigation(event)) return
	handleEditKey(event)
}
function canHandleGridKey(event) { return !event.altKey && !event.defaultPrevented && props.rows.length && gridColumns.value.length }
function cancelEditKey(event) {
	if (event.key === "Escape") { event.preventDefault(); stopEdit() }
}
function handleNavigation(event) {
	if (!ARROWS[event.key] && !["Tab", "Enter"].includes(event.key)) return false
	if (ARROWS[event.key]) { event.preventDefault(); move(ARROWS[event.key], event.shiftKey); return true }
	if (event.key === "Tab") { onTab(event); return true }
	event.preventDefault()
	if (event.shiftKey) move("up")
	else enterNext()
	return true
}
async function enterNext() {
	await nextTick()
	const { row } = active.value
	const bounds = { rows: props.rows.length, cols: gridColumns.value.length }
	const rowBlank = isRowBlank(props.modelValue?.[props.rows[row]?.key], gridColumns.value)
	const next = enterTarget(active.value, bounds, isEditable, { canAdd: canAddRows.value, rowBlank })
	if (next.action === "move") select(next.cell)
	if (next.action === "add") await addRowAndFocus()
}
async function addRowAndFocus() {
	const count = props.rows.length
	await props.addRow()
	await nextTick()
	if (props.rows.length <= count) return
	const row = props.rows.length - 1
	const col = gridColumns.value.findIndex((_, index) => isEditable(row, index))
	select({ row, col: Math.max(col, 0) })
}
function handleEditKey(event) {
	if (props.readonly) return
	if (event.key === "F2") { event.preventDefault(); startEdit("edit"); return }
	if (event.key === " " && gridColumns.value[active.value.col]?.type === "check") { event.preventDefault(); toggleCheck(); return }
	if (["Delete", "Backspace"].includes(event.key)) { event.preventDefault(); runTool("clear"); return }
	if (isPrintableKey(event)) { event.preventDefault(); startEdit("replace", event.key) }
}
function onTab(event) {
	const target = tabTarget(event.shiftKey)
	if (!target) return
	event.preventDefault()
	select(target)
}
function handleShortcut(event) {
	if (!(event.ctrlKey || event.metaKey) || props.readonly || !props.fillShortcuts) return false
	const key = event.key.toLowerCase()
	if (key === "d") { event.preventDefault(); runTool("fillDown"); return true }
	if (key === "r") { event.preventDefault(); runTool("fillRight"); return true }
	return false
}

function deleteSelectedRows() {
	return rowSelection.removeSelected((key) => emit("remove-row", key), () => isRemovable.value)
}

function runTool(tool) {
	if (props.readonly || !props.rows.length) return
	if (tool === "paste") { pasteFromClipboard(); return }
	const handlers = { fillRight, fillDown, sameForAll, clear: clearRange }
	const result = handlers[tool](props.modelValue, props.rows, gridColumns.value, range.value)
	emitChanges(result.model, result.changes)
	focusActive()
}
async function pasteFromClipboard() {
	if (!navigator.clipboard?.readText) { report.value = "Press Ctrl+V to paste"; return }
	try { pasteText(await navigator.clipboard.readText()) } catch { report.value = "Press Ctrl+V to paste" }
}
function pasteText(text) {
	const block = parsePastedBlock(text)
	if (!block.length) return
	const result = applyBlock(props.modelValue, props.rows, gridColumns.value, { row: range.value.top, col: range.value.left }, block)
	const summary = { rows: block.length, cols: Math.max(...block.map((line) => line.length)), applied: result.applied, skipped: result.skipped, readonly: result.readonly, invalid: result.invalid }
	markInvalid(result.invalid)
	emitChanges(result.model, result.changes)
	report.value = pasteReportText(summary)
	emit("paste-report", summary)
	focusActive()
}
function onPaste(event) {
	if (editing.value || props.readonly) return
	event.preventDefault()
	pasteText(event.clipboardData?.getData("text/plain") || "")
}
function onCopy(event) {
	if (editing.value) return
	event.preventDefault()
	event.clipboardData?.setData("text/plain", toTsv(rangeMatrix(props.modelValue, props.rows, gridColumns.value, range.value)))
}

function onCellMousedown(event, row, col) {
	if (event.target?.closest?.("a")) return
	if (isEditing(row, col)) return
	if (editing.value) commitEdit()
	if (event.button !== 0) return
	event.preventDefault()
	dragging = true
	dragged = false
	select({ row, col }, event.shiftKey)
	window.addEventListener("mouseup", stopDragging, { once: true })
}
function onCellMouseenter(row, col) {
	if (!dragging || isActive(row, col)) return
	dragged = true
	active.value = { row, col }
}
function stopDragging() { dragging = false }
function onCellClick(event, row, col) {
	if (event.target?.closest?.("a")) return
	if (!isPlainClick(event) || dragged) return
	if (isEditing(row, col) || !isEditable(row, col)) return
	if (gridColumns.value[col].type === "check") {
		if (event.detail > 1) return
		select({ row, col })
		toggleCheck()
		return
	}
	if (!isChoiceColumn(gridColumns.value[col])) return
	select({ row, col })
	startEdit("edit")
}
function isPlainClick(event) { return event.button === 0 && !event.shiftKey && !event.ctrlKey && !event.metaKey }

onBeforeUnmount(() => {
	window.removeEventListener("mouseup", stopDragging)
	invalidRegistry?.report(gridId, 0)
})
defineExpose({ focusCell })
</script>

<style scoped>
.entry-grid { position: relative; min-width: 0; overflow: hidden; border: 1px solid var(--erp-border); border-radius: var(--erp-control-radius); background: var(--erp-surface); }
.entry-grid + .entry-grid { margin-top: var(--erp-space-3); }
.entry-grid__toolbar { display: flex; min-height: 42px; flex-wrap: wrap; align-items: center; gap: 6px; padding: 6px 10px; border-bottom: 1px solid var(--erp-border); background: var(--erp-surface-soft); font-size: var(--erp-font-size-caption); }
.entry-grid__toolbar > strong { color: var(--erp-text); font-size: var(--erp-font-size-caption); }
.entry-grid__unit, .entry-grid__meta { color: var(--erp-text-muted); }
.entry-grid__meta { margin-left: auto; }
.entry-grid__separator { width: 1px; height: 18px; background: var(--erp-border); }
.entry-grid__scroll { overflow-x: auto; }
.entry-grid__table { table-layout: fixed; border-collapse: collapse; font-size: var(--erp-font-size-table); font-variant-numeric: tabular-nums; }
.entry-grid__error { margin: 0; padding: 0 12px; color: var(--erp-danger); font-size: var(--erp-font-size-caption); }
.entry-grid__error:not(:empty) { padding-block: 8px; }
.entry-grid__table:focus { outline: none; }
.entry-grid__table thead th { height: 34px; padding: 6px 10px; color: var(--erp-text-muted); font-size: var(--erp-font-size-min); font-weight: 600; letter-spacing: .04em; text-align: left; text-transform: uppercase; white-space: nowrap; border: 1px solid var(--erp-border); background: var(--erp-surface-muted); }
.entry-grid__table thead th.entry-grid__number { text-align: right; }
.entry-grid__table thead th.entry-grid__column-header { position: relative; }
.entry-grid__corner, .entry-grid__row-header { position: sticky; left: var(--entry-grid-select-width, 0px); z-index: var(--erp-layer-content); }
.entry-grid__table .entry-grid__select { position: sticky; left: 0; z-index: var(--erp-layer-content); padding: 0; text-align: center; border: 1px solid var(--erp-border); background: color-mix(in srgb, var(--erp-surface-soft) 72%, var(--erp-surface)); }
.entry-grid__checkbox { width: 15px; height: 15px; margin: 0; vertical-align: middle; accent-color: var(--erp-accent); cursor: pointer; }
.entry-grid__checkbox:disabled { cursor: not-allowed; opacity: .45; }
.entry-grid__footer { display: flex; align-items: center; justify-content: flex-end; gap: 10px; padding: 6px 10px; color: var(--erp-text-muted); font-size: var(--erp-font-size-caption); border-top: 1px solid var(--erp-border); background: var(--erp-surface-soft); }
.entry-grid__row-header { padding: 0 10px; overflow: hidden; color: var(--erp-text); font-weight: 600; text-align: left; white-space: nowrap; text-overflow: ellipsis; border: 1px solid var(--erp-border); background: color-mix(in srgb, var(--erp-surface-soft) 72%, var(--erp-surface)); }
.entry-grid__table td { padding: 3px; overflow: hidden; border: 1px solid var(--erp-border); }
.entry-grid__table thead th:not(.entry-grid__fill-header) { overflow: hidden; text-overflow: ellipsis; }
.entry-grid__table th.entry-grid__index { padding-inline: 8px; text-align: right; }
.entry-grid__table thead th.entry-grid__trailing { padding: 0 2px; text-align: center; }
.entry-grid__trailing :deep(.child-grid-settings__trigger) { width: 28px; height: 26px; }
.entry-grid__cell:focus { outline: none; }
.entry-grid__box { display: flex; width: 100%; min-width: 0; height: var(--erp-control-height-compact); align-items: center; padding: 0 7px; overflow: hidden; color: var(--erp-text); white-space: nowrap; text-overflow: ellipsis; border: 1px solid var(--erp-border-strong); border-radius: 5px; background: var(--erp-surface); font: inherit; }
.entry-grid__number .entry-grid__box { justify-content: flex-end; text-align: right; }
.entry-grid__input { outline: none; border-color: var(--erp-accent); box-shadow: var(--erp-focus-ring); }
.entry-grid__box.is-selected { border-color: var(--erp-accent-border); background: var(--erp-accent-soft); }
.entry-grid__box.is-derived { color: var(--erp-text-muted); border-style: dashed; background: var(--erp-surface-soft); }
.entry-grid__box.is-readonly { padding-inline: 0; color: var(--erp-text-secondary); border-color: transparent; background: transparent; }
.entry-grid__box.is-error { border-color: var(--erp-danger); background: var(--erp-danger-soft); }
.entry-grid__cell:focus .entry-grid__box.is-active { border-color: var(--erp-accent); box-shadow: var(--erp-focus-ring); }
.entry-grid__cell:focus .entry-grid__box.is-active.is-readonly { padding-inline: 7px; }
.entry-grid__total, .entry-grid__footer-total { padding: 0 10px !important; color: var(--erp-text); font-weight: 700; white-space: nowrap; background: var(--erp-surface-soft); }
.entry-grid__number { text-align: right; }
.entry-grid tfoot td, .entry-grid tfoot th { height: 34px; border-top: 1px solid var(--erp-border-strong); background: var(--erp-surface-muted); }
.entry-grid--header-fill .entry-grid__table thead th { color: var(--erp-text); font-size: var(--erp-font-size-label); letter-spacing: .02em; vertical-align: top; }
.entry-grid__table thead th.entry-grid__fill-header { padding-block: 8px; }
.entry-grid__heading { display: block; }
.entry-grid__table thead th.entry-grid__group-header { height: auto; padding: 6px 8px; text-align: center; white-space: normal; overflow-wrap: anywhere; }
.entry-grid--grouped .entry-grid__group-row th:not(.entry-grid__group-header) { border-bottom-style: none; }
.entry-grid--grouped .entry-grid__group-row + tr th:not(.entry-grid__column-header) { border-top-style: none; }
.entry-grid__fill-header--compact.entry-grid__fill-header { padding-inline: 4px; }
.entry-grid__fill-header--compact .entry-grid__heading { display: flex; align-items: center; gap: 2px; min-width: 0; }
.entry-grid__heading-text { flex: 1 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; }
.entry-grid__compact-fill.p-button, .entry-grid__row-fill > .p-button { flex: none; width: 24px; height: 24px; padding: 0; }
.entry-grid__fill-header--compact .entry-grid__fill > .entry-grid__fill-input { padding: 0 7px; }
.entry-grid__row-fill { display: flex; align-items: center; justify-content: space-between; gap: 4px; min-width: 0; }
.entry-grid__row-fill > span { min-width: 0; overflow: hidden; text-overflow: ellipsis; }
.entry-grid__fill { display: flex; align-items: center; gap: 4px; margin-top: 6px; color: var(--erp-text); font-size: var(--erp-font-size-table); font-weight: 400; text-align: left; text-transform: none; letter-spacing: normal; }
.entry-grid__fill > .entry-grid__fill-input, .entry-grid__fill > .entry-grid__link { flex: 1 1 auto; }
.entry-grid__fill-input:focus { outline: none; border-color: var(--erp-accent); box-shadow: var(--erp-focus-ring); }
.entry-grid__fill > .entry-grid__fill-input { height: var(--erp-control-height); padding: 0 10px; }
.entry-grid__fill > .p-button { flex: none; height: var(--erp-control-height); }
.entry-grid__fill > .entry-grid__link :deep(.p-autocomplete), .entry-grid__fill > .entry-grid__link :deep(.p-autocomplete-input), .entry-grid__fill > .entry-grid__link :deep(.p-autocomplete-dropdown) { height: var(--erp-control-height); }
.entry-grid__fill-error { display: block; max-width: 260px; margin-top: 4px; color: var(--erp-danger); font-size: var(--erp-font-size-caption); font-weight: 400; white-space: normal; text-transform: none; letter-spacing: normal; }
.entry-grid__link { width: 100%; min-width: 0; gap: 0; }
.entry-grid__link :deep(.link-field__control) { gap: 0; }
.entry-grid__link :deep(.p-autocomplete), .entry-grid__link :deep(.p-autocomplete-input), .entry-grid__link :deep(.p-autocomplete-dropdown) { height: var(--erp-control-height-compact); }
.entry-grid__link :deep(.p-autocomplete-input) { padding: 0 7px; font: inherit; }
.entry-grid--readonly .entry-grid__box { padding-inline: 0; color: var(--erp-text-secondary); border-color: transparent; background: transparent; }
@media (max-width: 620px) {
	.entry-grid__scroll { mask-image: linear-gradient(to right, var(--erp-text) 0, var(--erp-text) calc(100% - 18px), transparent 100%); }
}
</style>
