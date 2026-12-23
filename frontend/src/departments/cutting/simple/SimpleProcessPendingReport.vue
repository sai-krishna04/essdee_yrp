<template>
	<ReportShell
		title="Process Pending Report"
		:generated="generated"
		:loading="loading"
		:error="error"
		:has-results="Boolean(report && (report.processes?.length || report.rows?.length))"
		:generate-disabled="loading || (!filters.lot.length && !filters.supplier.length)"
		:empty-title="generated ? 'No ongoing or pending processes found for the selected filters.' : 'Select one or more Lots or Suppliers and generate to view ongoing and pending processes.'"
		@generate="generate"
		@reset="reset"
	>
		<template #filters>
			<LinkMultiSelectField
				v-model="filters.lot"
				class="process-pending-lot-filter"
				doctype="SD YRP Lot"
				label="Lot"
				placeholder="Select lots…"
			/>
			<LinkField
				v-model="filters.process"
				class="process-pending-link-filter"
				doctype="YRP Process"
				label="Process"
				placeholder="All processes…"
				:show-open-button="false"
				show-clear
			/>
			<LinkMultiSelectField
				v-model="filters.supplier"
				class="process-pending-link-filter"
				doctype="Supplier"
				label="Supplier"
				placeholder="All suppliers…"
				apply-supplier-preference
			/>
			<label class="common-field">
				<span class="erp-field-label">Stage</span>
				<Select v-model="filters.stage" :options="stageOptions" option-label="label" option-value="value" aria-label="Stage" fluid />
			</label>
			<label class="common-field">
				<span class="erp-field-label">Search</span>
				<InputText v-model="filters.search" placeholder="Search WO / status…" aria-label="Search rows" fluid />
			</label>
		</template>

		<template v-if="report" #metrics>
			<div class="report-metric">
				<i class="pi pi-box" />
				<div v-if="showLotColumn">
					<span>{{ displaySummary.lot_count }} {{ displaySummary.lot_count === 1 ? "Lot" : "Lots" }}</span>
					<strong>{{ formatNumber(displaySummary.total_order_qty) }} Pieces</strong>
				</div>
				<div v-else>
					<span>{{ report.lot.name }} · {{ report.lot.item || "Lot" }}</span>
					<strong>{{ formatNumber(report.lot.order_qty) }} {{ report.lot.uom }}</strong>
				</div>
			</div>
			<div class="report-metric">
				<i class="pi pi-spin pi-spinner" />
				<div>
					<span>Ongoing Processes</span>
					<strong>{{ displaySummary.ongoing_processes }} / {{ displaySummary.total_processes }}</strong>
				</div>
			</div>
			<div class="report-metric">
				<i class="pi pi-clock" />
				<div>
					<span>Pending Processes</span>
					<strong>{{ displaySummary.pending_processes }}</strong>
				</div>
			</div>
			<div class="report-metric">
				<i class="pi pi-check-circle" />
				<div>
					<span>Completed Processes</span>
					<strong>{{ displaySummary.completed_processes }}</strong>
				</div>
			</div>
		</template>

		<div v-if="report" class="process-pending-body">
			<section class="process-pending-section">
				<header class="process-pending-section__head">
					<div>
						<h3>Process Pipeline</h3>
						<small v-if="showLotColumn">Processes across {{ displaySummary.lot_count }} {{ displaySummary.lot_count === 1 ? "lot" : "lots" }} ({{ selectedLotNames.join(", ") }}) with supplier allocation and quantity progress.</small>
						<small v-else>All processes for {{ report.lot.name }} ({{ report.lot.item }}) with supplier allocation and quantity progress.</small>
					</div>
					<div class="process-pending-chips">
						<button
							v-for="opt in stageOptions"
							:key="opt.value"
							type="button"
							class="process-stage-chip"
							:class="{ 'process-stage-chip--active': filters.stage === opt.value }"
							@click="filters.stage = opt.value"
						>
							{{ opt.label }} ({{ stageCount(opt.value) }})
						</button>
					</div>
				</header>

				<div class="erp-table-wrap">
					<table class="erp-data-table process-pending-table">
						<thead>
							<tr>
								<th v-if="showLotColumn">Lot</th>
								<th>#</th>
								<th>Process</th>
								<th>Status</th>
								<th>Supplier(s)</th>
								<th class="erp-number">Target Qty</th>
								<th class="erp-number">WO Assigned</th>
								<th class="erp-number">Delivered</th>
								<th class="erp-number">Received</th>
								<th class="erp-number">Pending Qty</th>
								<th class="erp-number">WOs / DCs / GRNs</th>
							</tr>
						</thead>
						<tbody>
							<tr v-if="!filteredProcesses.length">
								<td :colspan="showLotColumn ? 11 : 10" class="process-pending-empty">No processes match the current filter.</td>
							</tr>
							<tr v-for="proc in filteredProcesses" :key="`${proc.lot || ''}-${proc.process_name}-${proc.sequence}`">
								<td v-if="showLotColumn">
									<router-link v-if="proc.lot" :to="lotLink(proc.lot)" class="process-wo-link">{{ proc.lot }}</router-link>
									<small v-if="proc.lot_item" class="process-muted-block">{{ proc.lot_item }}</small>
								</td>
								<td>{{ proc.sequence }}</td>
								<td><strong>{{ proc.process_name }}</strong></td>
								<td>
									<span class="process-badge" :class="`process-badge--${stageTone(proc.stage)}`">{{ proc.stage }}</span>
									<small v-if="proc.overdue_days > 0" class="process-overdue">{{ proc.overdue_days }}d overdue</small>
								</td>
								<td>{{ proc.supplier_display }}</td>
								<td class="erp-number">{{ formatNumber(proc.target_qty) }} <small>{{ proc.uom }}</small></td>
								<td class="erp-number">
									{{ formatNumber(proc.assigned_qty) }}
									<small v-if="proc.unassigned_qty > 0" class="process-unassigned">({{ formatNumber(proc.unassigned_qty) }} unassigned)</small>
								</td>
								<td class="erp-number">{{ formatNumber(proc.delivered_qty) }}</td>
								<td class="erp-number process-qty-done">{{ formatNumber(proc.received_qty) }}</td>
								<td class="erp-number" :class="{ 'process-qty-pending': proc.pending_qty > 0 }">{{ formatNumber(proc.pending_qty) }}</td>
								<td class="erp-number">{{ proc.work_order_count }} / {{ proc.dc_count }} / {{ proc.grn_count }}</td>
							</tr>
						</tbody>
					</table>
				</div>
			</section>

			<section class="process-pending-section">
				<header class="process-pending-section__head">
					<div>
						<h3>Supplier &amp; Work Order Details</h3>
						<small>Per-supplier Work Order breakdown and quantity progress.</small>
					</div>
				</header>

				<div class="erp-table-wrap">
					<table class="erp-data-table process-pending-table">
						<thead>
							<tr>
								<th v-if="showLotColumn">Lot</th>
								<th>Process</th>
								<th>Stage</th>
								<th>Supplier</th>
								<th>Work Order</th>
								<th>WO Status</th>
								<th>WO / Expected Date</th>
								<th class="erp-number">WO Qty</th>
								<th class="erp-number">Delivered</th>
								<th class="erp-number">Received</th>
								<th class="erp-number">Pending</th>
								<th>DCs / GRNs</th>
							</tr>
						</thead>
						<tbody>
							<tr v-if="!filteredRows.length">
								<td :colspan="showLotColumn ? 12 : 11" class="process-pending-empty">No Work Order or pending rows match the current filter.</td>
							</tr>
							<tr v-for="(row, index) in filteredRows" :key="`${row.lot || ''}-${row.process_name}-${row.work_order || row.supplier_name}-${index}`">
								<td v-if="showLotColumn">
									<router-link v-if="row.lot" :to="lotLink(row.lot)" class="process-wo-link">{{ row.lot }}</router-link>
									<small v-if="row.lot_item" class="process-muted-block">{{ row.lot_item }}</small>
								</td>
								<td><strong>{{ row.process_name }}</strong></td>
								<td>
									<span class="process-badge" :class="`process-badge--${stageTone(row.stage)}`">{{ row.stage }}</span>
								</td>
								<td>{{ row.supplier_name }}</td>
								<td>
									<router-link v-if="row.work_order" :to="workOrderLink(row.work_order)" class="process-wo-link">{{ row.work_order }}</router-link>
									<span v-else class="process-muted">—</span>
									<small v-if="row.is_rework" class="process-tag-note">Rework</small>
									<small v-if="row.is_process_cost_pending" class="process-overdue">Cost Pending</small>
								</td>
								<td>{{ row.status }}</td>
								<td>
									<template v-if="row.wo_date || row.expected_delivery_date">
										<div>{{ row.wo_date || "—" }}</div>
										<small v-if="row.expected_delivery_date" :class="{ 'process-overdue': row.overdue_days > 0 }">
											Due {{ row.expected_delivery_date }}<template v-if="row.overdue_days > 0"> ({{ row.overdue_days }}d late)</template>
										</small>
									</template>
									<span v-else class="process-muted">—</span>
								</td>
								<td class="erp-number">{{ formatNumber(row.ordered_qty) }} <small>{{ row.uom }}</small></td>
								<td class="erp-number">{{ formatNumber(row.delivered_qty) }}</td>
								<td class="erp-number process-qty-done">{{ formatNumber(row.received_qty) }}</td>
								<td class="erp-number" :class="{ 'process-qty-pending': row.pending_qty > 0 }">{{ formatNumber(row.pending_qty) }}</td>
								<td>
									<div v-if="row.work_order">
										<span>{{ row.dc_count }} DC · {{ row.grn_count }} GRN</span>
										<small v-if="row.last_grn_date || row.last_dc_date" class="process-muted-block">
											<template v-if="row.last_dc_date">DC {{ row.last_dc_date }}</template>
											<template v-if="row.last_dc_date && row.last_grn_date"> · </template>
											<template v-if="row.last_grn_date">GRN {{ row.last_grn_date }}</template>
										</small>
									</div>
									<span v-else class="process-muted">—</span>
								</td>
							</tr>
						</tbody>
					</table>
				</div>
			</section>
		</div>
	</ReportShell>
</template>

<script setup>
import InputText from "primevue/inputtext"
import Select from "primevue/select"
import { computed, reactive, ref, watch } from "vue"
import { useRoute } from "vue-router"

import { getLotProcessPendingReport } from "../../../api/simpleCutting.js"
import LinkField from "../../../components/common/LinkField.vue"
import LinkMultiSelectField from "../../../components/common/LinkMultiSelectField.vue"
import ReportShell from "../../../components/reports/ReportShell.vue"
import { useReportQueryPrefill } from "../../../composables/useReportQueryPrefill.js"
import { webDocumentRoute } from "../../../router/webDocumentRoutes.js"
import { formatNumber } from "./simpleCutting.js"

const route = useRoute()
const stageOptions = [
	{ label: "All", value: "All" },
	{ label: "Ongoing", value: "Ongoing" },
	{ label: "Pending", value: "Pending" },
	{ label: "Completed", value: "Completed" },
]

const filters = reactive({ lot: [], process: "", supplier: [], stage: "All", search: "" })
const report = ref(null)
const loading = ref(false)
const error = ref("")
const generated = ref(false)
let requestSeq = 0

const showLotColumn = computed(() => (report.value?.lots?.length || 0) > 1 || (!filters.lot.length && Boolean(filters.supplier.length)))
const visibleProcesses = computed(() => (report.value?.processes || []).filter((row) => matchesProcessAndSupplier(row, true)))
const selectedLotNames = computed(() => {
	const visibleSet = new Set(visibleProcesses.value.map((row) => row.lot).filter(Boolean))
	const lots = (report.value?.lots || []).map((entry) => entry.lot?.name).filter(Boolean)
	if (!filters.process && !filters.supplier.length) return lots
	return lots.filter((name) => visibleSet.has(name))
})
const displaySummary = computed(() => {
	const procs = visibleProcesses.value
	const lotSet = new Set(selectedLotNames.value)
	const lotEntries = (report.value?.lots || []).filter((entry) => !lotSet.size || lotSet.has(entry.lot?.name))
	const totalOrderQty = lotEntries.reduce((sum, entry) => sum + Number(entry.lot?.order_qty || 0), 0)
	const overallProgress = procs.length
		? Math.round((procs.reduce((sum, row) => sum + Number(row.progress_pct || 0), 0) / procs.length) * 10) / 10
		: 0
	return {
		lot_count: selectedLotNames.value.length || lotEntries.length,
		total_order_qty: totalOrderQty,
		total_processes: procs.length,
		ongoing_processes: procs.filter((row) => row.stage === "Ongoing").length,
		pending_processes: procs.filter((row) => row.stage === "Pending").length,
		completed_processes: procs.filter((row) => row.stage === "Completed").length,
		overall_progress_pct: overallProgress,
	}
})

function stageTone(stage) {
	if (stage === "Completed") return "success"
	if (stage === "Ongoing") return "info"
	if (stage === "Draft") return "neutral"
	return "warn"
}

function matchesProcessAndSupplier(row, isProcessRow = false) {
	if (filters.process && row.process_name !== filters.process) return false
	if (filters.supplier?.length) {
		const selected = new Set(filters.supplier)
		if (isProcessRow) {
			const ids = row.supplier_ids || []
			const names = row.suppliers || []
			if (!ids.some((id) => selected.has(id)) && !names.some((name) => selected.has(name))) return false
		} else if (!selected.has(row.supplier) && !selected.has(row.supplier_name)) {
			return false
		}
	}
	return true
}

function stageCount(stage) {
	const list = (report.value?.processes || []).filter((row) => matchesProcessAndSupplier(row, true))
	if (stage === "All") return list.length
	return list.filter((row) => row.stage === stage).length
}

const filteredProcesses = computed(() => {
	const list = report.value?.processes || []
	const needle = String(filters.search || "").trim().toLowerCase()
	return list.filter((row) => {
		if (!matchesProcessAndSupplier(row, true)) return false
		if (filters.stage !== "All" && row.stage !== filters.stage) return false
		if (!needle) return true
		const text = [row.lot, row.lot_item, row.process_name, row.stage, row.supplier_display, ...(row.work_orders || []).map((w) => w.work_order)].join(" ").toLowerCase()
		return text.includes(needle)
	})
})

const filteredRows = computed(() => {
	const list = report.value?.rows || []
	const needle = String(filters.search || "").trim().toLowerCase()
	return list.filter((row) => {
		if (!matchesProcessAndSupplier(row, false)) return false
		if (filters.stage !== "All" && row.stage !== filters.stage && row.process_stage !== filters.stage) return false
		if (!needle) return true
		const text = [row.lot, row.lot_item, row.process_name, row.stage, row.supplier_name, row.work_order, row.status].join(" ").toLowerCase()
		return text.includes(needle)
	})
})

function lotLink(name) {
	return webDocumentRoute("SD YRP Lot", name, `/web${route.path}`)
}

function workOrderLink(name) {
	return webDocumentRoute("YRP Work Order", name, `/web${route.path}`)
}

async function generate() {
	if (!filters.lot.length && !filters.supplier.length) {
		error.value = "Select at least one Lot or Supplier first."
		return
	}
	const seq = ++requestSeq
	loading.value = true
	error.value = ""
	try {
		const data = await getLotProcessPendingReport({
			lots: filters.lot,
			suppliers: filters.supplier,
			process: filters.process,
		})
		if (seq !== requestSeq) return
		report.value = data
		generated.value = true
	} catch (reason) {
		if (seq !== requestSeq) return
		report.value = null
		generated.value = false
		error.value = reason?.message || "Unable to load Process Pending Report."
	} finally {
		if (seq === requestSeq) loading.value = false
	}
}

function reset() {
	requestSeq += 1
	filters.lot = []
	filters.process = ""
	filters.supplier = []
	filters.stage = "All"
	filters.search = ""
	report.value = null
	error.value = ""
	generated.value = false
}

watch(() => [filters.lot, filters.supplier], ([lots, suppliers]) => {
	if (!lots?.length && !suppliers?.length) {
		report.value = null
		generated.value = false
		error.value = ""
	}
}, { deep: true })

useReportQueryPrefill(filters, ["lot", "process", "supplier"], generate)
</script>

<style scoped>
.process-pending-lot-filter,
.process-pending-link-filter {
	min-width: 210px;
}

.process-pending-body {
	display: grid;
	gap: var(--erp-space-4);
}

.process-pending-section {
	display: grid;
	gap: 10px;
}

.process-pending-section__head {
	display: flex;
	flex-wrap: wrap;
	align-items: flex-end;
	justify-content: space-between;
	gap: 10px 16px;
}

.process-pending-section__head h3 {
	margin: 0;
	font-size: 16px;
}

.process-pending-section__head small {
	color: var(--erp-text-muted);
	font-size: var(--erp-font-size-caption);
}

.process-pending-chips {
	display: flex;
	flex-wrap: wrap;
	gap: 6px;
}

.process-stage-chip {
	padding: 4px 10px;
	border: 1px solid var(--erp-border);
	border-radius: var(--erp-pill-radius);
	background: var(--erp-surface);
	color: var(--erp-text-secondary);
	font-size: var(--erp-font-size-caption);
	font-weight: 600;
	cursor: pointer;
}

.process-stage-chip--active {
	border-color: var(--erp-accent);
	background: var(--erp-accent-soft);
	color: var(--erp-accent-ink);
}

.process-pending-table th.erp-number,
.process-pending-table td.erp-number {
	text-align: right;
	white-space: nowrap;
}

.process-pending-empty {
	text-align: center;
	color: var(--erp-text-muted);
	padding: 18px;
}

.process-badge {
	display: inline-flex;
	align-items: center;
	padding: 2px 8px;
	border-radius: var(--erp-pill-radius);
	font-size: var(--erp-font-size-min);
	font-weight: 700;
}

.process-badge--info {
	background: color-mix(in srgb, var(--erp-accent) 14%, var(--erp-surface));
	color: var(--erp-accent-ink);
}

.process-badge--warn {
	background: color-mix(in srgb, var(--erp-warning, #d97706) 15%, var(--erp-surface));
	color: var(--erp-warning-text, #92400e);
}

.process-badge--success {
	background: var(--erp-success-soft);
	color: var(--erp-success-text);
}

.process-badge--neutral {
	background: var(--erp-surface-muted);
	color: var(--erp-text-muted);
}

.process-qty-done {
	color: var(--erp-success-text);
	font-weight: 700;
}

.process-qty-pending {
	color: var(--erp-danger);
	font-weight: 700;
}

.process-unassigned,
.process-muted,
.process-muted-block {
	color: var(--erp-text-muted);
	font-size: var(--erp-font-size-min);
}

.process-unassigned,
.process-muted-block,
.process-overdue,
.process-tag-note {
	display: block;
}

.process-overdue {
	color: var(--erp-danger);
	font-size: var(--erp-font-size-min);
	font-weight: 600;
}

.process-tag-note {
	color: var(--erp-text-muted);
	font-size: var(--erp-font-size-min);
}

.process-wo-link {
	color: var(--erp-accent-ink);
	font-weight: 600;
	text-decoration: none;
}

.process-wo-link:hover {
	text-decoration: underline;
}
</style>
