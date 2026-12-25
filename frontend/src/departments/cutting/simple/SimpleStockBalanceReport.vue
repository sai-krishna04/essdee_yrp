<template>
	<ReportShell
		:actions="[{ label: 'Pick Columns', icon: 'pi pi-table', disabled: !generated || !allColumns.length, command: () => { pickerVisible = true } }, { label: 'Download', icon: 'pi pi-download', visible: isBackgroundResult, command: download }]"
		:export-source="deskExportSource('stock-balance', activeFilters, columns, [], inlineFilter.matchingIndices.value)"
		title="Stock Balance"
		:generated="generated"
		:loading="loading"
		:error="filterError || layoutError"
		:has-results="rows.length > 0"
		:generate-disabled="isBusy || !dimensionsLoaded || resolvingSupplier"
		:status-only="statusOnly"
		@generate="generate"
		@reset="reset"
	>
		<template #filters>
			<DateField v-model="filters.fromDate" label="From date" required />
			<DateField v-model="filters.toDate" label="To date" required />
			<LinkField
				v-model="filters.supplier"
				class="stock-link-filter"
				doctype="Supplier"
				label="Supplier Location"
				placeholder="Select supplier location…"
				apply-supplier-preference
				:show-open-button="false"
				show-clear
			/>
			<ReportMoreFilters :active-count="optionalFilterCount">
				<MultiSelectField
					v-for="picker in itemPickers" :key="picker.fieldname" :data-item-filter="picker.fieldname"
					v-model="filters[picker.fieldname]" :label="picker.label" :options="itemOptions(picker)"
					:placeholder="`Search ${picker.label}…`" filter-match-mode="stock-balance-server"
					:reset-filter-on-hide="true" @before-show="searchItems(picker)" @filter="searchItems(picker, $event.value)"
				/>
				<LinkField v-model="filters.warehouse" class="stock-link-filter" doctype="Warehouse" label="Warehouse" placeholder="Search warehouse…" :show-open-button="false" show-clear />
				<MultiSelectField
					v-for="dimension in dimensions" :key="dimension.fieldname" :data-dimension="dimension.fieldname"
					:model-value="filters.dimensions[dimension.fieldname] || []" :label="dimension.label"
					:options="dimensionOptions(dimension)" :placeholder="`Search ${dimension.label}…`"
					filter-match-mode="stock-balance-server" :reset-filter-on-hide="true"
					@update:model-value="filters.dimensions[dimension.fieldname] = $event"
					@before-show="searchDimension(dimension)" @filter="searchDimension(dimension, $event.value)"
				/>
				<div class="stock-checks">
					<label><input v-model="filters.removeZero" type="checkbox" /> Remove zero balance</label>
					<label><input v-model="filters.showAttributes" type="checkbox" /> Variant attributes</label>
					<label><input v-model="filters.showAgeing" type="checkbox" /> Stock ageing</label>
					<label><input v-model="filters.showInwardSplit" type="checkbox" /> Inward date split</label>
				</div>
			</ReportMoreFilters>
		</template>

		<template #actions>
			<Button
				v-if="generated && availableLots.length"
				type="button"
				:label="selectedLots.length ? `Reduce Stock (${selectedLots.length})` : 'Reduce Stock'"
				icon="pi pi-minus-circle"
				severity="danger"
				outlined
				class="erp-action-button"
				:disabled="!canReduceStock"
				:title="reduceDisabledReason"
				@click="reduceDialogVisible = true"
			/>
		</template>

		<template #status>
			<ReportRunStatus :state="state" :job="job" :generated-at="generatedAt" :tracking-started-at="trackingStartedAt" :show-generated="isBackgroundResult || reused" :has-linked-columns="hasLinkedColumns" :error="reportError" @rebuild="rebuild" />
		</template>

		<template #metrics>
			<div class="report-metric"><i class="pi pi-list" /><div><span>Stock rows</span><strong>{{ number(dataRows.length) }}</strong></div></div>
			<div class="report-metric"><i class="pi pi-box" /><div><span>Balance quantity</span><strong>{{ number(totals.balanceQty, 3) }}</strong></div></div>
			<div class="report-metric"><i class="pi pi-arrow-down-left" /><div><span>In quantity</span><strong>{{ number(totals.inQty, 3) }}</strong></div></div>
			<div class="report-metric"><i class="pi pi-arrow-up-right" /><div><span>Out quantity</span><strong>{{ number(totals.outQty, 3) }}</strong></div></div>
		</template>

		<div v-if="availableLots.length" class="lot-reduce-bar">
			<div class="lot-reduce-bar__picker">
				<MultiSelectField
					v-model="selectedLots"
					label="Select Lots"
					:options="lotOptions"
					placeholder="Select lots to reduce stock…"
				/>
			</div>
			<div class="lot-reduce-bar__controls">
				<Button type="button" label="Select All Lots" size="small" severity="secondary" text :disabled="allLotsSelected" @click="selectAllLots" />
				<Button type="button" label="Clear" size="small" severity="secondary" text :disabled="!selectedLots.length" @click="selectedLots = []" />
				<span class="lot-reduce-bar__count">{{ selectedLots.length }} of {{ availableLots.length }} lots selected</span>
				<Button
					type="button"
					label="Reduce Stock"
					icon="pi pi-minus-circle"
					severity="danger"
					size="small"
					:disabled="!canReduceStock"
					:title="reduceDisabledReason"
					@click="reduceDialogVisible = true"
				/>
			</div>
		</div>

		<div class="erp-table-wrap report-table-frame stock-table-wrap" role="region" aria-label="Stock Balance results" tabindex="0">
			<table class="erp-data-table report-table stock-table" data-column-layout="results" data-column-order>
				<colgroup>
					<col v-if="availableLots.length" style="width: 44px" />
					<col v-for="column in columns" :key="column.key" :style="{ width: `${column.width}px` }" />
				</colgroup>
				<thead>
					<tr>
						<th v-if="availableLots.length" class="lot-select-col" data-export-ignore>
							<input
								type="checkbox"
								:checked="allLotsSelected"
								:indeterminate="someLotsSelected"
								aria-label="Select all lots"
								@change="toggleAllLots"
							/>
						</th>
						<th v-for="column in columns" :key="column.key" :class="[cellAlign(column), cellTypeClass(column)]">{{ column.label || column.fieldname }}</th>
					</tr>
					<ReportFilterRow :columns="filterRowColumns" :filter="inlineFilter" />
				</thead>
				<tbody>
					<tr
						v-for="(row, rowIndex) in renderedRows"
						:key="rowIndex"
						:class="{ 'report-total-row': row.is_total_row, 'lot-row--selected': !row.is_total_row && row.lot && selectedLotSet.has(row.lot) }"
					>
						<td v-if="availableLots.length" class="lot-select-col" data-export-ignore>
							<input
								v-if="!row.is_total_row && row.lot"
								type="checkbox"
								:checked="selectedLotSet.has(row.lot)"
								:aria-label="`Select lot ${row.lot}`"
								@change="toggleLot(row.lot)"
							/>
						</td>
						<td v-for="(column, columnIndex) in columns" :key="column.key" :class="[cellClass(column, row), { 'report-cell--last-column': columnIndex === columns.length - 1 }]">
							<span :class="column.fieldname === 'inward_split' ? 'multiline-cell' : ''">{{ displayCell(row, column) }}</span>
						</td>
					</tr>
					<tr v-if="unrenderedCount" ref="moreRowsSentinel" class="stock-more">
						<td class="report-cell--last-column" :colspan="columns.length + (availableLots.length ? 1 : 0)">
							<div class="stock-more__inner">
								<span>Showing {{ renderedRows.length.toLocaleString() }} of {{ inlineFilter.filteredRows.value.length.toLocaleString() }} rows</span>
								<Button label="Show more rows" size="small" severity="secondary" text @click="renderMoreRows" />
							</div>
						</td>
					</tr>
				</tbody>
			</table>
		</div>
	</ReportShell>

	<ReportColumnPicker
		v-model:visible="pickerVisible"
		:columns="allColumns"
		:link-sources="linkSources"
		:fields-by-source="fieldsBySource"
		:load-field-options="loadFieldOptions"
		:apply-layout="applyLayout"
		:save-layout="saveLayout"
		:reset-layout="resetLayout"
		:error="layoutError"
	/>

	<SimpleReduceStockDialog
		v-model:visible="reduceDialogVisible"
		:supplier="filters.supplier"
		:warehouse="resolvedWarehouse"
		:lots="selectedLots"
		@saved="stockReduced"
	/>
</template>

<script setup>
import { FilterService } from "@primevue/core/api"
import Button from "primevue/button"
import { computed, nextTick, onMounted, reactive, ref, watch } from "vue"

import { callMethod, searchLink } from "../../../api/frappe.js"
import { getSupplierWarehouse } from "../../../api/simpleCutting.js"
import { cellTypeClass } from "../../../composables/reportColumns.js"
import { useIncrementalRows } from "../../../composables/useIncrementalRows.js"
import { useInlineFilters } from "../../../composables/useInlineFilters.js"
import { useOrderedColumns } from "../../../composables/useReportColumnLayout.js"
import { useReportColumns } from "../../../composables/useReportColumns.js"
import { useReportQueryPrefill } from "../../../composables/useReportQueryPrefill.js"
import { useWebReport } from "../../../composables/useWebReport.js"
import { formatDatesInText } from "../../../utils/dateFormat.js"
import DateField from "../../../components/common/DateField.vue"
import LinkField from "../../../components/common/LinkField.vue"
import MultiSelectField from "../../../components/common/MultiSelectField.vue"
import ReportColumnPicker from "../../../components/reports/ReportColumnPicker.vue"
import ReportFilterRow from "../../../components/reports/ReportFilterRow.vue"
import ReportMoreFilters from "../../../components/reports/ReportMoreFilters.vue"
import ReportRunStatus from "../../../components/reports/ReportRunStatus.vue"
import ReportShell from "../../../components/reports/ReportShell.vue"
import { deskExportSource } from "../../../components/reports/reportExport.js"
import { stockBalanceFormFilters } from "../../../components/reports/reportFilterState.js"
import { number, oneMonthAgoIso, stockCellValue, todayIso } from "../../../components/reports/reportUtils.js"
import SimpleReduceStockDialog from "./SimpleReduceStockDialog.vue"
import { extractReportLots, resolveReportWarehouse, toggleLotSelection } from "./simpleCutting.js"

FilterService.register("stock-balance-server", () => true)
const itemPickers = [{ fieldname: "parentItem", label: "Item", variant: 0 }, { fieldname: "item", label: "Item Variant", variant: 1 }]
const itemSuggestions = reactive({})
const itemSearches = {}
const filters = reactive(defaultFilters())
const dimensions = ref([])
const dimensionsLoaded = ref(false)
const dimensionSuggestions = reactive({})
const dimensionSearches = {}
let restoringFilters = false
let supplierLookupSequence = 0
const resolvingSupplier = ref(false)
const filterError = ref("")
const pickerVisible = ref(false)
const selectedLots = ref([])
const reduceDialogVisible = ref(false)

const {
	state, sourceColumns, sourceRows, job, generatedAt, reused, error: reportError, activeFilters,
	trackingStartedAt, loading, isBusy, generated, isBackgroundResult, statusOnly,
	generate: generateReport, filtersChanged, clear, download,
} = useWebReport({ reportKey: "stock-balance" })
const {
	columns: allColumns, displayColumns: pickedColumns, rows, linkSources, fieldsBySource,
	hasLinkedColumns, layoutError, loadLayout, loadFieldOptions, applyLayout,
	saveLayout, resetLayout, cellAlign, cellValue,
} = useReportColumns({ reportKey: "stock-balance", sourceColumns, sourceRows })

const displayCell = (row, column) => column.fieldname === "inward_split" ? formatDatesInText(cellValue(row, column)) : stockCellValue(cellValue(row, column), column)
const columns = useOrderedColumns("results", pickedColumns, { report: "Stock Balance" })
const inlineFilter = useInlineFilters(rows, columns, { cellValue, cellText: displayCell })
const dataRows = computed(() => inlineFilter.filteredRows.value.filter((row) => !row.is_total_row))
const { renderedRows, unrenderedCount, sentinel: moreRowsSentinel, renderMoreRows } = useIncrementalRows(inlineFilter.filteredRows, { resetOn: [sourceRows, inlineFilter.keywords] })

const availableLots = computed(() => extractReportLots(dataRows.value))
const lotOptions = computed(() => availableLots.value.map((lot) => ({ label: lot, value: lot })))
const selectedLotSet = computed(() => new Set(selectedLots.value))
const allLotsSelected = computed(() => availableLots.value.length > 0 && availableLots.value.every((lot) => selectedLotSet.value.has(lot)))
const someLotsSelected = computed(() => selectedLots.value.length > 0 && !allLotsSelected.value)
const resolvedWarehouse = computed(() => resolveReportWarehouse(activeFilters.value?.warehouse || filters.warehouse, dataRows.value))
const canReduceStock = computed(() => Boolean(generated.value && resolvedWarehouse.value && selectedLots.value.length > 0 && !loading.value))
const reduceDisabledReason = computed(() => {
	if (!resolvedWarehouse.value) return "Select a Supplier Location or Warehouse to reduce stock."
	if (!selectedLots.value.length) return "Select at least one lot first."
	return ""
})
const filterRowColumns = computed(() => availableLots.value.length ? [{ key: "__lot_select__", fieldname: "", filterable: false }, ...columns.value] : columns.value)

const totals = computed(() => dataRows.value.reduce((result, row) => {
	result.balanceQty += Number(row.bal_qty || 0); result.inQty += Number(row.in_qty || 0); result.outQty += Number(row.out_qty || 0); return result
}, { balanceQty: 0, inQty: 0, outQty: 0 }))
const optionalFilterCount = computed(() => [filters.item.length, filters.parentItem.length, filters.warehouse].filter(Boolean).length
	+ dimensions.value.filter((dimension) => filters.dimensions[dimension.fieldname]?.length).length
	+ Number(filters.showAttributes) + Number(filters.showAgeing) + Number(filters.showInwardSplit))

function defaultFilters() {
	return { fromDate: oneMonthAgoIso(), toDate: todayIso(), supplier: "", item: [], parentItem: [], warehouse: "", dimensions: {}, removeZero: true, showAttributes: false, showAgeing: false, showInwardSplit: false }
}
function cellClass(column, row) {
	return [cellAlign(column), cellTypeClass(column), column.fieldname === "in_qty" && Number(row.in_qty) > 0 ? "stock-in" : "", column.fieldname === "out_qty" && Number(row.out_qty) > 0 ? "stock-out" : ""]
}
function requestFilters() {
	return {
		from_date: filters.fromDate, to_date: filters.toDate, item: filters.item, parent_item: filters.parentItem,
		warehouse: filters.warehouse,
		...Object.fromEntries(dimensions.value.map((dimension) => [dimension.fieldname, filters.dimensions[dimension.fieldname] || []])),
		remove_zero_balance_item: filters.removeZero ? 1 : 0, show_variant_attributes: filters.showAttributes ? 1 : 0,
		show_stock_ageing_data: filters.showAgeing ? 1 : 0, show_inward_date_split: filters.showInwardSplit ? 1 : 0,
	}
}
async function generate() {
	if (!dimensionsLoaded.value || resolvingSupplier.value) return
	if (!filters.fromDate || !filters.toDate) { filterError.value = "From date and To date are required."; return }
	if (filters.fromDate > filters.toDate) { filterError.value = "From date cannot be after To date."; return }
	filterError.value = ""
	selectedLots.value = []
	await generateReport(requestFilters())
}
function rebuild() { if (dimensionsLoaded.value) return generateReport(requestFilters(), { refresh: true }) }
function reset() { Object.assign(filters, defaultFilters()); selectedLots.value = []; filterError.value = ""; clear() }
function restoreFilters(request) {
	if (!request) return
	restoringFilters = true
	Object.assign(filters, stockBalanceFormFilters(request, dimensions.value))
	nextTick(() => { restoringFilters = false })
}

function toggleLot(lot) {
	selectedLots.value = toggleLotSelection(selectedLots.value, lot)
}
function selectAllLots() {
	selectedLots.value = [...availableLots.value]
}
function toggleAllLots() {
	selectedLots.value = allLotsSelected.value ? [] : [...availableLots.value]
}
async function stockReduced() {
	selectedLots.value = []
	await rebuild()
}

function itemOptions(picker) {
	const options = new Map((itemSuggestions[picker.fieldname] || []).map((row) => [row.value, { label: row.value, value: row.value, ...(row.description ? { description: row.description } : {}) }]))
	for (const value of filters[picker.fieldname]) if (!options.has(value)) options.set(value, { label: value, value })
	return [...options.values()]
}
async function searchItems(picker, txt = "") {
	const key = picker.fieldname
	const sequence = itemSearches[key] = (itemSearches[key] || 0) + 1
	try {
		const rows = await callMethod("yrp.yrp_stock.report.yrp_stock_balance.yrp_stock_balance.get_item_filter_options", { txt, variant: picker.variant })
		if (sequence === itemSearches[key]) itemSuggestions[key] = rows || []
	} catch (error) { filterError.value = error.message || "Could not load item options." }
}

function dimensionOptions(dimension) {
	const options = new Map((dimensionSuggestions[dimension.fieldname] || []).map((row) => [row.name, { label: row.label || row.name, value: row.name, ...(row.description ? { description: row.description } : {}) }]))
	for (const value of filters.dimensions[dimension.fieldname] || []) {
		if (!options.has(value)) options.set(value, { label: value, value })
	}
	return [...options.values()]
}
async function searchDimension(dimension, text = "") {
	const fieldname = dimension.fieldname
	const sequence = dimensionSearches[fieldname] = (dimensionSearches[fieldname] || 0) + 1
	try {
		const rows = await searchLink(dimension.dimension_doctype, text, {}, 20, true)
		if (sequence === dimensionSearches[fieldname]) dimensionSuggestions[fieldname] = rows
	} catch (error) { filterError.value = error.message || "Could not load dimension options." }
}
async function loadDimensions() {
	try {
		dimensions.value = await callMethod("yrp.yrp_stock.report.yrp_stock_balance.yrp_stock_balance.get_filter_dimensions") || []
		restoreFilters(activeFilters.value)
		dimensionsLoaded.value = true
		applyLinkedLot()
	} catch (error) { filterError.value = error.message || "Could not load stock dimensions." }
}

watch(() => filters.supplier, async (supplier, previous) => {
	if (supplier === previous) return
	const sequence = ++supplierLookupSequence
	if (!supplier) {
		filters.warehouse = ""
		return
	}
	resolvingSupplier.value = true
	filterError.value = ""
	try {
		const result = await getSupplierWarehouse(supplier)
		if (sequence === supplierLookupSequence) filters.warehouse = result?.warehouse || ""
	} catch (reason) {
		if (sequence === supplierLookupSequence) {
			filters.warehouse = ""
			filterError.value = reason?.message || "Could not find warehouse for this supplier location."
		}
	} finally {
		if (sequence === supplierLookupSequence) resolvingSupplier.value = false
	}
})

watch(availableLots, (lots) => {
	const valid = new Set(lots)
	const kept = selectedLots.value.filter((lot) => valid.has(lot))
	if (kept.length !== selectedLots.value.length) selectedLots.value = kept
})

watch(filters, () => {
	if (dimensionsLoaded.value && !restoringFilters) filtersChanged(requestFilters())
}, { deep: true })
watch(activeFilters, restoreFilters, { flush: "sync" })
onMounted(loadLayout)
onMounted(loadDimensions)

const linkedLot = reactive({ lot: [] })
function applyLinkedLot() {
	if (!linkedLot.lot.length || !dimensions.value.some((dimension) => dimension.fieldname === "lot")) return
	filters.dimensions = { ...filters.dimensions, lot: [...linkedLot.lot] }
	generate()
}
useReportQueryPrefill(linkedLot, ["lot"], () => { if (dimensionsLoaded.value) applyLinkedLot() })
</script>

<style scoped>
.stock-checks {
	display: flex;
	grid-column: 1 / -1;
	flex-wrap: wrap;
	align-items: center;
	gap: var(--erp-space-2) var(--erp-space-5);
	min-height: var(--erp-control-height);
}

.stock-checks label {
	display: inline-flex;
	align-items: center;
	gap: 7px;
	color: var(--erp-text-secondary);
	font-size: var(--erp-font-size-caption);
	cursor: pointer;
}

.stock-checks input {
	width: 16px;
	height: 16px;
	margin: 0;
	accent-color: var(--erp-accent);
}

.lot-reduce-bar {
	display: flex;
	flex-wrap: wrap;
	align-items: flex-end;
	justify-content: space-between;
	gap: 12px 16px;
	padding: 10px 12px;
	background: var(--erp-surface-soft);
	border: 1px solid var(--erp-border);
	border-radius: var(--erp-panel-radius);
}

.lot-reduce-bar__picker {
	flex: 1 1 280px;
	min-width: 220px;
	max-width: 480px;
}

.lot-reduce-bar__controls {
	display: flex;
	flex-wrap: wrap;
	align-items: center;
	gap: 8px;
}

.lot-reduce-bar__count {
	color: var(--erp-text-muted);
	font-size: var(--erp-font-size-caption);
	font-weight: 600;
}

.lot-select-col {
	width: 44px;
	text-align: center;
}

.lot-select-col input {
	width: 16px;
	height: 16px;
	margin: 0;
	accent-color: var(--erp-accent);
	cursor: pointer;
}

.lot-row--selected td {
	background: color-mix(in srgb, var(--erp-accent) 8%, var(--erp-surface));
}

.stock-table {
	min-width: 1280px;
}

.stock-table td span:not(.multiline-cell) {
	display: block;
	overflow: hidden;
	text-overflow: ellipsis;
	white-space: nowrap;
}

.stock-table:not(.is-column-sized) td span:not(.multiline-cell) {
	max-width: 300px;
}

.stock-in {
	color: var(--erp-accent) !important;
	font-weight: 800;
}

.stock-out {
	color: var(--erp-danger) !important;
	font-weight: 800;
}

.multiline-cell {
	white-space: pre-line;
}

.stock-more__inner {
	position: sticky;
	left: 0;
	display: inline-flex;
	align-items: center;
	gap: var(--erp-space-3);
	color: var(--erp-text-muted);
	font-size: var(--erp-font-size-caption);
}

@media (max-width: 900px) {
	.stock-checks {
		display: grid;
		grid-template-columns: repeat(2, minmax(0, 1fr));
		gap: 0 var(--erp-space-2);
	}

	.stock-checks label {
		min-height: 44px;
	}
}

@media (max-width: 520px) {
	.stock-checks {
		grid-template-columns: minmax(0, 1fr);
	}
}
</style>
