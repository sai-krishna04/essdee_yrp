<template>
	<ReportShell
		title="Process Pending Report"
		:generated="generated"
		:loading="loading"
		:error="error"
		:has-results="Boolean(report && (report.processes?.length || report.rows?.length))"
		:generate-disabled="loading || !filters.lot"
		empty-title="Select a Lot and generate to view ongoing and pending processes."
		@generate="generate"
		@reset="reset"
	>
		<template #filters>
			<LinkField
				v-model="filters.lot"
				class="process-pending-lot-filter"
				doctype="SD YRP Lot"
				label="Lot *"
				placeholder="Select lot…"
				:show-open-button="false"
				show-clear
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
			<LinkField
				v-model="filters.supplier"
				class="process-pending-link-filter"
				doctype="Supplier"
				label="Supplier"
				placeholder="All suppliers…"
				:show-open-button="false"
				show-clear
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
				<div>
					<span>{{ report.lot.name }} · {{ report.lot.item || "Lot" }}</span>
					<strong>{{ formatNumber(report.lot.order_qty) }} {{ report.lot.uom }}</strong>
				</div>
			</div>
			<div class="report-metric">
				<i class="pi pi-spin pi-spinner" />
				<div>
					<span>Ongoing Processes</span>
					<strong>{{ report.summary.ongoing_processes }} / {{ report.summary.total_processes }}</strong>
				</div>
			</div>
			<div class="report-metric">
				<i class="pi pi-clock" />
				<div>
					<span>Pending Processes</span>
					<strong>{{ report.summary.pending_processes }}</strong>
				</div>
			</div>
			<div class="report-metric">
				<i class="pi pi-check-circle" />
				<div>
					<span>Completed · Overall Progress</span>
					<strong>{{ report.summary.completed_processes }} ({{ report.summary.overall_progress_pct }}%)</strong>
				</div>
			</div>
		</template>

		<div v-if="report" class="process-pending-body">
			<section class="process-pending-section">
				<header class="process-pending-section__head">
					<div>
						<h3>Process Pipeline</h3>
						<small>All processes for {{ report.lot.name }} ({{ report.lot.item }}) with supplier allocation and quantity progress.</small>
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
								<th>#</th>
								<th>Process</th>
								<th>Status</th>
								<th>Supplier(s)</th>
								<th class="erp-number">Target Qty</th>
								<th class="erp-number">WO Assigned</th>
								<th class="erp-number">Delivered</th>
								<th class="erp-number">Received</th>
								<th class="erp-number">Pending Qty</th>
								<th style="min-width: 170px">Progress</th>
								<th class="erp-number">WOs / DCs / GRNs</th>
							</tr>
						</thead>
						<tbody>
							<tr v-if="!filteredProcesses.length">
								<td colspan="11" class="process-pending-empty">No processes match the current filter.</td>
							</tr>
							<tr v-for="proc in filteredProcesses" :key="proc.process_name">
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
								<td>
									<div class="process-progress">
										<div class="process-progress__bar">
											<div class="process-progress__fill" :class="`process-progress__fill--${stageTone(proc.stage)}`" :style="{ width: `${Math.min(proc.progress_pct, 100)}%` }" />
										</div>
										<span>{{ proc.progress_pct }}%</span>
									</div>
								</td>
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
						<small>Per-supplier Work Order breakdown including remaining unassigned and not-started process quantities.</small>
					</div>
				</header>

				<div class="erp-table-wrap">
					<table class="erp-data-table process-pending-table">
						<thead>
							<tr>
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
								<th style="min-width: 150px">Progress</th>
								<th>DCs / GRNs</th>
							</tr>
						</thead>
						<tbody>
							<tr v-if="!filteredRows.length">
								<td colspan="12" class="process-pending-empty">No Work Order or pending rows match the current filter.</td>
							</tr>
							<tr v-for="(row, index) in filteredRows" :key="`${row.process_name}-${row.work_order || row.supplier_name}-${index}`">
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
									<div class="process-progress">
										<div class="process-progress__bar">
											<div class="process-progress__fill" :class="`process-progress__fill--${stageTone(row.stage)}`" :style="{ width: `${Math.min(row.progress_pct, 100)}%` }" />
										</div>
										<span>{{ row.progress_pct }}%</span>
									</div>
								</td>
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

const filters = reactive({ lot: "", process: "", supplier: "", stage: "All", search: "" })
const report = ref(null)
const loading = ref(false)
const error = ref("")
const generated = ref(false)
let requestSeq = 0

function stageTone(stage) {
	if (stage === "Completed") return "success"
	if (stage === "Ongoing") return "info"
	if (stage === "Draft") return "neutral"
	return "warn"
}

function matchesProcessAndSupplier(row, isProcessRow = false) {
	if (filters.process && row.process_name !== filters.process) return false
	if (filters.supplier) {
		if (isProcessRow) {
			const ids = row.supplier_ids || []
			const names = row.suppliers || []
			if (!ids.includes(filters.supplier) && !names.includes(filters.supplier)) return false
		} else if (row.supplier !== filters.supplier && row.supplier_name !== filters.supplier) {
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
		const text = [row.process_name, row.stage, row.supplier_display, ...(row.work_orders || []).map((w) => w.work_order)].join(" ").toLowerCase()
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
		const text = [row.process_name, row.stage, row.supplier_name, row.work_order, row.status].join(" ").toLowerCase()
		return text.includes(needle)
	})
})

function workOrderLink(name) {
	return webDocumentRoute("YRP Work Order", name, `/web${route.path}`)
}

async function generate() {
	if (!filters.lot) {
		error.value = "Select a Lot first."
		return
	}
	const seq = ++requestSeq
	loading.value = true
	error.value = ""
	try {
		const data = await getLotProcessPendingReport(filters.lot)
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
	filters.lot = ""
	filters.process = ""
	filters.supplier = ""
	filters.stage = "All"
	filters.search = ""
	report.value = null
	error.value = ""
	generated.value = false
}

watch(() => filters.lot, (lot, previous) => {
	if (lot && lot !== previous) generate()
	if (!lot) {
		report.value = null
		generated.value = false
		error.value = ""
	}
})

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

.process-progress {
	display: flex;
	align-items: center;
	gap: 8px;
}

.process-progress__bar {
	flex: 1;
	height: 8px;
	background: var(--erp-surface-muted);
	border-radius: 999px;
	overflow: hidden;
}

.process-progress__fill {
	height: 100%;
	border-radius: 999px;
	transition: width 0.2s ease;
}

.process-progress__fill--info {
	background: var(--erp-accent);
}

.process-progress__fill--warn {
	background: var(--erp-warning, #d97706);
}

.process-progress__fill--success {
	background: var(--erp-success, #16a34a);
}

.process-progress__fill--neutral {
	background: var(--erp-text-muted);
}

.process-progress span {
	min-width: 42px;
	text-align: right;
	font-size: var(--erp-font-size-caption);
	font-weight: 700;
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
