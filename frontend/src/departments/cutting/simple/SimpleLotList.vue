<template>
	<DepartmentPage title="Lot" back-to="/cutting" back-label="Cutting" :show-title="false" flat full-width inline-navigation>
		<section class="simple-page erp-workspace" aria-label="Simple cutting lots">
			<header class="simple-head">
				<div class="simple-head__leading">
					<InlinePageNavigation title-target="simple-lots-title" />
					<div>
						<p class="simple-head__eyebrow">Cutting</p>
						<h1 id="simple-lots-title">Lot</h1>
						<p>Lots with a submitted cutting Work Order at a Simple Cutting unit.</p>
					</div>
				</div>
				<Button label="Add Lot" icon="pi pi-plus" size="small" @click="addLotVisible = true" />
			</header>
			<div class="simple-filters" role="search" aria-label="Filter lots">
				<label class="simple-search">
					<i class="pi pi-search" aria-hidden="true" />
					<InputText v-model="filters.search" placeholder="Search lot, item or WO" aria-label="Search lot, item or WO" />
				</label>
				<Select v-model="filters.status" :options="statusOptions" placeholder="All statuses" show-clear class="simple-filter-control" aria-label="Filter by status" />
				<Select v-if="unitOptions.length" v-model="filters.unit" :options="unitOptions" option-label="label" option-value="value" placeholder="All units" show-clear class="simple-filter-control" aria-label="Filter by cutting unit" />
				<Select v-if="itemOptions.length" v-model="filters.item" :options="itemOptions" placeholder="All items" filter show-clear class="simple-filter-control" aria-label="Filter by item" />
				<DateField v-model="filters.fromDate" class="simple-filter-date" label="From date" aria-label="Last entry from date" show-clear />
				<DateField v-model="filters.toDate" class="simple-filter-date" label="To date" aria-label="Last entry to date" show-clear />
				<div class="simple-filter-meta">
					<span v-if="!loading">{{ filteredLots.length }} of {{ lots.length }} lots</span>
					<Button v-if="hasActiveFilters" label="Clear" icon="pi pi-filter-slash" severity="secondary" text size="small" @click="clearFilters" />
				</div>
			</div>
			<ListPageSkeleton v-if="loading && !lots.length" />
			<WorkspaceLoadError v-else-if="error" :message="error" :loading="loading" @retry="load" />
			<div v-else-if="!lots.length" class="erp-empty-state"><i class="pi pi-box" aria-hidden="true" /><strong>No lots</strong><span>No lot has a cutting Work Order at a Simple Cutting unit.</span></div>
			<div v-else-if="!filteredLots.length" class="erp-empty-state"><i class="pi pi-filter-slash" aria-hidden="true" /><strong>No matching lots</strong><span>Adjust or clear the filters to see available lots.</span></div>
			<div v-else class="erp-table-wrap">
				<table class="erp-data-table simple-table">
					<thead>
						<tr><th>Lot</th><th>Item</th><th>Cutting WO</th><th class="erp-number">Ordered pcs</th><th class="erp-number">Cut pcs</th><th>Last entry</th><th>Status</th></tr>
					</thead>
					<tbody>
						<tr v-for="row in filteredLots" :key="row.lot" class="simple-row--link" @click="open(row.lot)">
							<td><RouterLink :to="lotRoute(row.lot)" @click.stop.prevent="open(row.lot)">{{ row.lot }}</RouterLink></td>
							<td>{{ row.item }}</td>
							<td>{{ (row.work_orders || []).join(", ") || "—" }}</td>
							<td class="erp-number">{{ formatNumber(row.order_qty) }}</td>
							<td class="erp-number">{{ formatNumber(row.cut_qty) }}</td>
							<td>{{ formatDisplayDate(row.last_entry_date) }}</td>
							<td><DocumentStatusBadge :label="row.status" :tone="lotStatusTone(row.status)" /></td>
						</tr>
					</tbody>
				</table>
			</div>
		</section>
		<SimpleAddLotDialog v-model:visible="addLotVisible" :units="units" @created="open" />
	</DepartmentPage>
</template>

<script setup>
import Button from "primevue/button"
import InputText from "primevue/inputtext"
import Select from "primevue/select"
import { computed, onMounted, reactive, ref } from "vue"
import { useRoute, useRouter } from "vue-router"

import { getSimpleLots } from "../../../api/simpleCutting.js"
import DepartmentPage from "../../../components/DepartmentPage.vue"
import DateField from "../../../components/common/DateField.vue"
import InlinePageNavigation from "../../../components/navigation/InlinePageNavigation.vue"
import ListPageSkeleton from "../../../components/common/ListPageSkeleton.vue"
import WorkspaceLoadError from "../../../components/common/WorkspaceLoadError.vue"
import DocumentStatusBadge from "../../../components/documents/DocumentStatusBadge.vue"
import { formatDisplayDate } from "../../../utils/dateFormat.js"
import SimpleAddLotDialog from "./SimpleAddLotDialog.vue"
import { filterSimpleLots, formatNumber, lotStatusTone, openFromList } from "./simpleCutting.js"
import "./simple.css"

const router = useRouter()
const route = useRoute()
const lots = ref([])
const units = ref([])
const addLotVisible = ref(false)
const filters = reactive({ search: "", status: "", unit: "", item: "", fromDate: "", toDate: "" })
const loading = ref(true)
const error = ref("")

const statusOptions = computed(() => [...new Set(lots.value.map((row) => row.status).filter(Boolean))].sort())
const itemOptions = computed(() => [...new Set(lots.value.map((row) => row.item).filter(Boolean))].sort())
const unitOptions = computed(() => units.value.map((unit) => ({ label: unit.supplier_name || unit.name, value: unit.name })))
const filteredLots = computed(() => filterSimpleLots(lots.value, filters))
const hasActiveFilters = computed(() => Object.values(filters).some(Boolean))

function clearFilters() {
	Object.assign(filters, { search: "", status: "", unit: "", item: "", fromDate: "", toDate: "" })
}

const lotRoute = (lot) => ({ name: "cutting-simple-lot", params: { lot } })
const open = (lot) => {
	const names = filteredLots.value.map((row) => row.lot)
	return openFromList(router, route, {
		doctype: "SD YRP Lot",
		filters: [["name", "in", names.length ? names : [lot]]],
		orderBy: "creation desc, name desc",
		names: names.includes(lot) ? names : [lot, ...names],
		name: lot,
		routeName: "cutting-simple-lot",
		paramName: "lot",
	})
}

async function load() {
	loading.value = true
	error.value = ""
	try {
		const result = await getSimpleLots()
		lots.value = result?.lots || []
		units.value = result?.suppliers || []
	} catch (reason) {
		error.value = reason?.message || "Unable to load lots."
	} finally {
		loading.value = false
	}
}

onMounted(load)
</script>
