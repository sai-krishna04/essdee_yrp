<template>
	<ReportShell
		title="Cutter Salary Report"
		:generated="generated"
		:loading="loading"
		:error="error"
		:has-results="Boolean(report && report.employees?.length)"
		:generate-disabled="loading || !filters.fromDate || !filters.toDate"
		empty-title="No cutting entries found in the selected date range."
		@generate="generate"
		@reset="reset"
	>
		<template #filters>
			<DateField v-model="filters.fromDate" label="From Date" required />
			<DateField v-model="filters.toDate" label="To Date" required />
			<LinkField
				v-model="filters.supplier"
				class="salary-link-filter"
				doctype="Supplier"
				label="Cutting Unit"
				placeholder="All units…"
				apply-supplier-preference
				:show-open-button="false"
				show-clear
			/>
			<MultiSelectField
				v-model="filters.employee"
				class="salary-select-filter"
				label="Employee"
				:options="employeeOptions"
				placeholder="All employees…"
			/>
			<label class="common-field salary-select-filter">
				<span class="erp-field-label">Cutter</span>
				<Select
					v-model="filters.cutter"
					:options="cutterOptions"
					option-label="label"
					option-value="value"
					placeholder="All cutters…"
					filter
					show-clear
					aria-label="Cutter"
					fluid
				/>
			</label>
			<LinkField
				v-model="filters.lot"
				class="salary-link-filter"
				doctype="SD YRP Lot"
				label="Lot"
				placeholder="All lots…"
				:show-open-button="false"
				show-clear
			/>
		</template>

		<template #actions>
			<Button
				v-if="generated && report?.employees?.length"
				type="button"
				label="Download Excel"
				icon="pi pi-file-excel"
				severity="success"
				outlined
				class="erp-action-button"
				@click="downloadExcel"
			/>
		</template>

		<template v-if="report" #metrics>
			<div class="report-metric">
				<i class="pi pi-users" />
				<div>
					<span>Employees / Cutters</span>
					<strong>{{ report.summary.employee_count }}</strong>
				</div>
			</div>
			<div class="report-metric">
				<i class="pi pi-list" />
				<div>
					<span>Cutting Entries</span>
					<strong>{{ report.summary.entry_count }}</strong>
				</div>
			</div>
			<div class="report-metric">
				<i class="pi pi-box" />
				<div>
					<span>Total Cut Qty</span>
					<strong>{{ formatNumber(report.summary.total_cut_qty) }} pcs</strong>
				</div>
			</div>
			<div class="report-metric">
				<i class="pi pi-wallet" />
				<div>
					<span>Total Salary</span>
					<strong>{{ formatCurrency(report.summary.total_salary) }}</strong>
				</div>
			</div>
		</template>

		<div v-if="report && report.employees?.length" class="salary-report-body">
			<section class="salary-section">
				<header class="salary-section__head">
					<div>
						<h3>Employee Salary Summary</h3>
						<small>Period: {{ report.period.from_date }} to {{ report.period.to_date }}</small>
					</div>
					<Button
						type="button"
						label="Download Excel"
						icon="pi pi-download"
						severity="success"
						size="small"
						@click="downloadExcel"
					/>
				</header>

				<div class="erp-table-wrap">
					<table class="erp-data-table salary-table">
						<thead>
							<tr>
								<th>#</th>
								<th>Cutter Name</th>
								<th>Employee</th>
								<th>Branch</th>
								<th>Department</th>
								<th>Designation</th>
								<th class="erp-number">Items Cut</th>
								<th class="erp-number">Cut Qty (Pcs)</th>
								<th class="erp-number">Total Salary</th>
							</tr>
						</thead>
						<tbody>
							<tr v-for="(emp, index) in report.employees" :key="emp.key">
								<td>{{ index + 1 }}</td>
								<td><span class="salary-cutter-badge">{{ emp.cutter_display || emp.employee_name }}</span></td>
								<td>
									<span>{{ emp.employee_name }}</span>
									<small v-if="emp.employee" class="salary-sub">{{ emp.employee }}</small>
									<small v-else class="salary-sub">No Employee linked</small>
								</td>
								<td>{{ emp.branch || "—" }}</td>
								<td>{{ emp.department || "—" }}</td>
								<td>{{ emp.designation || "—" }}</td>
								<td class="erp-number">{{ emp.item_count ?? emp.items?.length ?? 0 }}</td>
								<td class="erp-number">{{ formatNumber(emp.total_cut_qty) }}</td>
								<td class="erp-number salary-amount">{{ formatCurrency(emp.total_salary) }}</td>
							</tr>
						</tbody>
						<tfoot>
							<tr class="report-total-row">
								<th colspan="7">Grand Total</th>
								<th class="erp-number">{{ formatNumber(report.summary.total_cut_qty) }}</th>
								<th class="erp-number salary-amount">{{ formatCurrency(report.summary.total_salary) }}</th>
							</tr>
						</tfoot>
					</table>
				</div>
			</section>

			<section v-for="emp in report.employees" :key="`detail-${emp.key}`" class="salary-employee-card">
				<header class="salary-employee-card__head">
					<div class="salary-employee-card__identity">
						<h3>
							<span class="salary-cutter-badge salary-cutter-badge--lg">{{ emp.cutter_display || emp.employee_name }}</span>
							<code v-if="emp.employee">{{ emp.employee }}</code>
						</h3>
						<small>
							Employee: <strong>{{ emp.employee_name }}</strong>
							<template v-if="emp.branch"> · Branch: {{ emp.branch }}</template>
							<template v-if="emp.department"> · Dept: {{ emp.department }}</template>
							<template v-if="emp.designation"> · {{ emp.designation }}</template>
						</small>
					</div>
					<div class="salary-employee-card__totals">
						<span><strong>{{ formatNumber(emp.total_cut_qty) }}</strong> pcs</span>
						<span class="salary-pill">{{ formatCurrency(emp.total_salary) }}</span>
					</div>
				</header>

				<div class="erp-table-wrap">
					<table class="erp-data-table salary-table">
						<thead>
							<tr class="salary-cutter-banner-row">
								<th colspan="7">
									<div class="salary-cutter-banner">
										<span class="salary-cutter-banner__label">Cutter</span>
										<strong class="salary-cutter-banner__name">{{ emp.cutter_display || emp.employee_name }}</strong>
									</div>
								</th>
							</tr>
							<tr>
								<th>#</th>
								<th>Item</th>
								<th>Lots</th>
								<th class="erp-number">Entries</th>
								<th class="erp-number">Cut Qty (Pcs)</th>
								<th class="erp-number">Rate</th>
								<th class="erp-number">Total Amount</th>
							</tr>
						</thead>
						<tbody>
							<tr v-for="(itemRow, idx) in emp.items || []" :key="`${itemRow.item}-${itemRow.rate}-${idx}`">
								<td>{{ idx + 1 }}</td>
								<td><strong>{{ itemRow.item }}</strong></td>
								<td>{{ itemRow.lots_display || "—" }}</td>
								<td class="erp-number">{{ itemRow.entry_count }}</td>
								<td class="erp-number">{{ formatNumber(itemRow.cut_qty) }}</td>
								<td class="erp-number">{{ formatCurrency(itemRow.rate) }}</td>
								<td class="erp-number salary-amount">{{ formatCurrency(itemRow.total_amount) }}</td>
							</tr>
						</tbody>
						<tfoot>
							<tr class="report-total-row">
								<th colspan="3">Total · <span class="salary-cutter-badge">{{ emp.cutter_display || emp.employee_name }}</span></th>
								<th class="erp-number">{{ emp.entry_count }}</th>
								<th class="erp-number">{{ formatNumber(emp.total_cut_qty) }}</th>
								<th class="erp-number">—</th>
								<th class="erp-number salary-amount">{{ formatCurrency(emp.total_salary) }}</th>
							</tr>
						</tfoot>
					</table>
				</div>

				<details v-if="emp.entries?.length" class="salary-entries-details">
					<summary>View individual cutting entries ({{ emp.entries.length }})</summary>
					<div class="erp-table-wrap">
						<table class="erp-data-table salary-table">
							<thead>
								<tr>
									<th>#</th>
									<th>Date</th>
									<th>Lot</th>
									<th>Item</th>
									<th>Cutting Unit</th>
									<th>Work Order</th>
									<th>LaySheet</th>
									<th>GRN</th>
									<th class="erp-number">Cut Qty (Pcs)</th>
									<th class="erp-number">Rate</th>
									<th class="erp-number">Total Amount</th>
								</tr>
							</thead>
							<tbody>
								<tr v-for="(entry, idx) in emp.entries" :key="`${entry.laysheet}-${idx}`">
									<td>{{ idx + 1 }}</td>
									<td>{{ entry.entry_date }}</td>
									<td><strong>{{ entry.lot || "—" }}</strong></td>
									<td>{{ entry.item || "—" }}</td>
									<td>{{ entry.supplier_name || entry.supplier || "—" }}</td>
									<td>
										<router-link v-if="entry.work_order" :to="docLink('YRP Work Order', entry.work_order)" class="salary-link">{{ entry.work_order }}</router-link>
										<span v-else>—</span>
									</td>
									<td>{{ entry.laysheet }}</td>
									<td>
										<router-link v-if="entry.grn" :to="docLink('YRP Goods Received Note', entry.grn)" class="salary-link">{{ entry.grn }}</router-link>
										<span v-else>—</span>
									</td>
									<td class="erp-number">{{ formatNumber(entry.cut_qty) }}</td>
									<td class="erp-number">{{ formatCurrency(entry.rate) }}</td>
									<td class="erp-number salary-amount">{{ formatCurrency(entry.salary) }}</td>
								</tr>
							</tbody>
						</table>
					</div>
				</details>
			</section>
		</div>
	</ReportShell>
</template>

<script setup>
import Button from "primevue/button"
import Select from "primevue/select"
import { onMounted, reactive, ref } from "vue"
import { useRoute } from "vue-router"

import { cutterSalaryExcelUrl, getCutterSalaryFilterOptions, getCutterSalaryReport } from "../../../api/simpleCutting.js"
import DateField from "../../../components/common/DateField.vue"
import LinkField from "../../../components/common/LinkField.vue"
import MultiSelectField from "../../../components/common/MultiSelectField.vue"
import ReportShell from "../../../components/reports/ReportShell.vue"
import { oneMonthAgoIso, todayIso } from "../../../components/reports/reportUtils.js"
import { webDocumentRoute } from "../../../router/webDocumentRoutes.js"
import { formatNumber } from "./simpleCutting.js"

const route = useRoute()

function defaultFilters() {
	return {
		fromDate: oneMonthAgoIso(),
		toDate: todayIso(),
		supplier: "",
		employee: [],
		cutter: "",
		lot: "",
	}
}

const filters = reactive(defaultFilters())
const cutterOptions = ref([])
const employeeOptions = ref([])
const report = ref(null)
const loading = ref(false)
const error = ref("")
const generated = ref(false)
let requestSeq = 0

function formatCurrency(value) {
	return `₹${Number(value || 0).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

function docLink(doctype, name) {
	return webDocumentRoute(doctype, name, `/web${route.path}`)
}

async function loadFilterOptions() {
	try {
		const options = await getCutterSalaryFilterOptions()
		cutterOptions.value = options?.cutters || []
		employeeOptions.value = options?.employees || []
	} catch {
		cutterOptions.value = []
		employeeOptions.value = []
	}
}

async function generate() {
	if (!filters.fromDate || !filters.toDate) {
		error.value = "From Date and To Date are required."
		return
	}
	if (filters.fromDate > filters.toDate) {
		error.value = "From Date cannot be after To Date."
		return
	}
	const seq = ++requestSeq
	loading.value = true
	error.value = ""
	try {
		const data = await getCutterSalaryReport({
			from_date: filters.fromDate,
			to_date: filters.toDate,
			supplier: filters.supplier || undefined,
			cutter: filters.cutter || undefined,
			employee: filters.employee?.length ? filters.employee : undefined,
			lot: filters.lot || undefined,
		})
		if (seq !== requestSeq) return
		report.value = data
		generated.value = true
	} catch (reason) {
		if (seq !== requestSeq) return
		report.value = null
		generated.value = false
		error.value = reason?.message || "Unable to generate Cutter Salary Report."
	} finally {
		if (seq === requestSeq) loading.value = false
	}
}

function reset() {
	requestSeq += 1
	Object.assign(filters, defaultFilters())
	report.value = null
	error.value = ""
	generated.value = false
}

function downloadExcel() {
	const url = cutterSalaryExcelUrl({
		from_date: filters.fromDate,
		to_date: filters.toDate,
		supplier: filters.supplier || undefined,
		cutter: filters.cutter || undefined,
		employee: filters.employee?.length ? filters.employee : undefined,
		lot: filters.lot || undefined,
	})
	window.open(url, "_blank", "noopener")
}

onMounted(loadFilterOptions)
</script>

<style scoped>
.salary-link-filter,
.salary-select-filter {
	min-width: 200px;
}

.salary-report-body {
	display: grid;
	gap: var(--erp-space-4);
}

.salary-section,
.salary-employee-card {
	display: grid;
	gap: 10px;
}

.salary-employee-card {
	padding: 14px;
	background: var(--erp-surface);
	border: 1px solid var(--erp-border);
	border-radius: var(--erp-panel-radius);
}

.salary-section__head,
.salary-employee-card__head {
	display: flex;
	flex-wrap: wrap;
	align-items: center;
	justify-content: space-between;
	gap: 10px 16px;
}

.salary-section__head h3,
.salary-employee-card__identity h3 {
	margin: 0;
	font-size: 16px;
	display: flex;
	align-items: center;
	gap: 8px;
}

.salary-employee-card__identity code {
	font-size: var(--erp-font-size-caption);
	padding: 2px 7px;
	border-radius: var(--erp-pill-radius);
	background: var(--erp-surface-muted);
	color: var(--erp-text-secondary);
}

.salary-section__head small,
.salary-employee-card__identity small {
	color: var(--erp-text-muted);
	font-size: var(--erp-font-size-caption);
}

.salary-employee-card__totals {
	display: flex;
	align-items: center;
	gap: 10px;
}

.salary-pill {
	padding: 4px 10px;
	border-radius: var(--erp-pill-radius);
	background: var(--erp-success-soft);
	color: var(--erp-success-text);
	font-weight: 700;
}

.salary-table th.erp-number,
.salary-table td.erp-number {
	text-align: right;
	white-space: nowrap;
}

.salary-amount {
	color: var(--erp-success-text);
	font-weight: 700;
}

.salary-sub {
	display: block;
	color: var(--erp-text-muted);
	font-size: var(--erp-font-size-min);
}

.salary-link {
	color: var(--erp-accent-ink);
	font-weight: 600;
	text-decoration: none;
}

.salary-link:hover {
	text-decoration: underline;
}

.salary-entries-details {
	margin-top: 4px;
}

.salary-entries-details > summary {
	cursor: pointer;
	color: var(--erp-text-muted);
	font-size: var(--erp-font-size-caption);
	font-weight: 600;
	margin-bottom: 8px;
}

.salary-cutter-badge {
	display: inline-flex;
	align-items: center;
	padding: 2px 9px;
	border-radius: var(--erp-pill-radius);
	background: #fef08a;
	color: #713f12;
	border: 1px solid #facc15;
	font-weight: 700;
}

.salary-cutter-badge--lg {
	padding: 4px 12px;
	font-size: 15px;
}

.salary-cutter-banner-row th {
	background: #fef9c3 !important;
	border-bottom: 2px solid #eab308 !important;
	padding: 8px 12px !important;
}

.salary-cutter-banner {
	display: flex;
	align-items: center;
	gap: 8px;
}

.salary-cutter-banner__label {
	font-size: var(--erp-font-size-min);
	text-transform: uppercase;
	letter-spacing: 0.05em;
	color: #854d0e;
	font-weight: 700;
}

.salary-cutter-banner__name {
	color: #422006;
	font-size: 15px;
	font-weight: 800;
}
</style>
