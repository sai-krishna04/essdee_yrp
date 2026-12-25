<template>
	<DepartmentPage title="Work Order" back-to="/cutting" back-label="Cutting" :show-title="false" flat full-width inline-navigation>
		<section class="simple-page erp-workspace" aria-label="Cutting work orders">
			<header class="simple-head">
				<div class="simple-head__leading">
					<InlinePageNavigation title-target="simple-work-orders-title" />
					<div>
						<p class="simple-head__eyebrow">Cutting</p>
						<h1 id="simple-work-orders-title">Work Order</h1>
						<p>Simple Cutting units<template v-if="unitNames"> ({{ unitNames }})</template>.</p>
					</div>
				</div>
				<Button label="New Work Order" icon="pi pi-plus" size="small" @click="newWorkOrder" />
			</header>
			<div class="simple-filters" role="search" aria-label="Filter work orders">
				<label class="simple-search">
					<i class="pi pi-search" aria-hidden="true" />
					<InputText v-model="filters.search" placeholder="Search work order, lot, item or supplier" aria-label="Search work order, lot, item or supplier" />
				</label>
				<Select v-if="processOptions.length" v-model="filters.process" :options="processOptions" placeholder="All processes" show-clear class="simple-filter-control" aria-label="Filter by process" />
				<Select v-if="supplierOptions.length" v-model="filters.supplier" :options="supplierOptions" option-label="label" option-value="value" placeholder="All suppliers" filter show-clear class="simple-filter-control" aria-label="Filter by supplier" />
				<Select v-if="statusOptions.length" v-model="filters.status" :options="statusOptions" placeholder="All statuses" show-clear class="simple-filter-control" aria-label="Filter by status" />
				<DateField v-model="filters.fromDate" class="simple-filter-date" label="From date" aria-label="WO from date" show-clear />
				<DateField v-model="filters.toDate" class="simple-filter-date" label="To date" aria-label="WO to date" show-clear />
				<div class="simple-filter-meta">
					<span v-if="!loading">{{ filteredWorkOrders.length }} of {{ workOrders.length }} work orders</span>
					<Button v-if="hasActiveFilters" label="Clear" icon="pi pi-filter-slash" severity="secondary" text size="small" @click="clearFilters" />
				</div>
			</div>
			<ListPageSkeleton v-if="loading && !workOrders.length" />
			<WorkspaceLoadError v-else-if="error" :message="error" :loading="loading" @retry="load" />
			<div v-else-if="!workOrders.length" class="erp-empty-state"><i class="pi pi-briefcase" aria-hidden="true" /><strong>No work orders</strong><span>No cutting Work Order is open for a Simple Cutting unit.</span></div>
			<div v-else-if="!filteredWorkOrders.length" class="erp-empty-state"><i class="pi pi-filter-slash" aria-hidden="true" /><strong>No matching work orders</strong><span>Adjust or clear the filters to see available work orders.</span></div>
			<div v-else class="erp-table-wrap">
				<table class="erp-data-table simple-table">
					<thead>
						<tr><th>Work Order</th><th>Process</th><th>WO Date</th><th>Lot</th><th>Item</th><th>Supplier</th><th class="erp-number">Quantity</th><th>Status</th></tr>
					</thead>
					<tbody>
						<tr v-for="row in filteredWorkOrders" :key="row.name" class="simple-row--link" @click="open(row.name)">
							<td><RouterLink :to="workOrderRoute(row.name)" @click.stop.prevent="open(row.name)">{{ row.name }}</RouterLink></td>
							<td>{{ row.process_name || "—" }}</td>
							<td>{{ formatDisplayDate(row.posting_date) }}</td>
							<td>{{ row.lot || "—" }}</td>
							<td>{{ row.item || "—" }}</td>
							<td>{{ row.supplier_name || row.supplier || "—" }}</td>
							<td class="erp-number">{{ formatNumber(row.total_quantity) }}</td>
							<td><DocumentStatusBadge :label="workOrderDisplayStatus(row)" /></td>
						</tr>
					</tbody>
				</table>
			</div>
		</section>
	</DepartmentPage>
</template>

<script setup>
import Button from "primevue/button"
import InputText from "primevue/inputtext"
import Select from "primevue/select"
import { computed, onMounted, reactive, ref } from "vue"
import { useRoute, useRouter } from "vue-router"

import { getSimpleWorkOrders } from "../../../api/simpleCutting.js"
import DepartmentPage from "../../../components/DepartmentPage.vue"
import DateField from "../../../components/common/DateField.vue"
import InlinePageNavigation from "../../../components/navigation/InlinePageNavigation.vue"
import ListPageSkeleton from "../../../components/common/ListPageSkeleton.vue"
import WorkspaceLoadError from "../../../components/common/WorkspaceLoadError.vue"
import DocumentStatusBadge from "../../../components/documents/DocumentStatusBadge.vue"
import { formatDisplayDate } from "../../../utils/dateFormat.js"
import { stageNewDocumentDefaults } from "../../../utils/newDocumentDefaults.js"
import { filterSimpleWorkOrders, formatNumber, newWorkOrderDefaults, openFromList, workOrderDisplayStatus } from "./simpleCutting.js"
import "./simple.css"

const route = useRoute()
const router = useRouter()
const workOrders = ref([])
const units = ref([])
const filters = reactive({ search: "", process: "", supplier: "", status: "", fromDate: "", toDate: "" })
const loading = ref(true)
const error = ref("")

const unitNames = computed(() => units.value.map((unit) => unit.supplier_name || unit.name).join(", "))
const processOptions = computed(() => [...new Set(workOrders.value.map((row) => row.process_name).filter(Boolean))].sort())
const statusOptions = computed(() => [...new Set(workOrders.value.map((row) => workOrderDisplayStatus(row)).filter(Boolean))].sort())
const supplierOptions = computed(() => {
	const map = new Map()
	for (const row of workOrders.value) {
		if (row.supplier && !map.has(row.supplier)) map.set(row.supplier, row.supplier_name || row.supplier)
	}
	return [...map.entries()].map(([value, label]) => ({ value, label })).sort((a, b) => a.label.localeCompare(b.label))
})
const filteredWorkOrders = computed(() => filterSimpleWorkOrders(workOrders.value, filters))
const hasActiveFilters = computed(() => Object.values(filters).some(Boolean))

function clearFilters() {
	Object.assign(filters, { search: "", process: "", supplier: "", status: "", fromDate: "", toDate: "" })
}

const workOrderRoute = (workOrderId) => ({ name: "cutting-work-order", params: { workOrderId } })
const open = (name) => {
	const names = filteredWorkOrders.value.map((row) => row.name)
	return openFromList(router, route, {
		doctype: "YRP Work Order",
		filters: [["name", "in", names.length ? names : [name]]],
		orderBy: "creation desc, name desc",
		names: names.includes(name) ? names : [name, ...names],
		name,
		routeName: "cutting-work-order",
		paramName: "workOrderId",
	})
}

function newWorkOrder() {
	stageNewDocumentDefaults("YRP Work Order", newWorkOrderDefaults(units.value), route.fullPath)
	router.push({ name: "cutting-work-order-new" })
}

async function load() {
	loading.value = true
	error.value = ""
	try {
		const result = await getSimpleWorkOrders()
		workOrders.value = result?.work_orders || []
		units.value = result?.suppliers || []
	} catch (reason) {
		error.value = reason?.message || "Unable to load work orders."
	} finally {
		loading.value = false
	}
}

onMounted(load)
</script>
