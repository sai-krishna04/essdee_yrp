<template>
	<DepartmentPage title="Work Order" back-to="/cutting" back-label="Cutting" :show-title="false" flat full-width inline-navigation>
		<section class="simple-page erp-workspace" aria-label="Cutting work orders">
			<header class="simple-head">
				<div>
					<p class="simple-head__eyebrow">Cutting</p>
					<h1>Work Order</h1>
					<p>Simple Cutting units<template v-if="unitNames"> ({{ unitNames }})</template>.</p>
				</div>
				<Button label="New Work Order" icon="pi pi-plus" size="small" @click="newWorkOrder" />
			</header>
			<label class="simple-search">
				<i class="pi pi-search" aria-hidden="true" />
				<InputText v-model="search" placeholder="Search work order, lot or item" aria-label="Search work order, lot or item" />
			</label>
			<ListPageSkeleton v-if="loading && !workOrders.length" />
			<WorkspaceLoadError v-else-if="error" :message="error" :loading="loading" @retry="load" />
			<div v-else-if="!workOrders.length" class="erp-empty-state"><i class="pi pi-briefcase" aria-hidden="true" /><strong>No work orders</strong><span>No cutting Work Order is open for a Simple Cutting unit.</span></div>
			<div v-else class="erp-table-wrap">
				<table class="erp-data-table simple-table">
					<thead>
						<tr><th>Work Order</th><th>WO Date</th><th>Lot</th><th>Item</th><th>Supplier</th><th class="erp-number">Quantity</th><th>Status</th></tr>
					</thead>
					<tbody>
						<tr v-for="row in workOrders" :key="row.name" class="simple-row--link" @click="open(row.name)">
							<td><RouterLink :to="workOrderRoute(row.name)" @click.stop>{{ row.name }}</RouterLink></td>
							<td>{{ formatDisplayDate(row.posting_date) }}</td>
							<td>{{ row.lot || "—" }}</td>
							<td>{{ row.item || "—" }}</td>
							<td>{{ row.supplier_name || row.supplier || "—" }}</td>
							<td class="erp-number">{{ formatNumber(row.total_quantity) }}</td>
							<td><DocumentStatusBadge :label="Number(row.docstatus) === 0 ? 'Draft' : row.open_status || 'Open'" /></td>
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
import { computed, onMounted, ref, watch } from "vue"
import { useRoute, useRouter } from "vue-router"

import { getSimpleWorkOrders } from "../../../api/simpleCutting.js"
import DepartmentPage from "../../../components/DepartmentPage.vue"
import ListPageSkeleton from "../../../components/common/ListPageSkeleton.vue"
import WorkspaceLoadError from "../../../components/common/WorkspaceLoadError.vue"
import DocumentStatusBadge from "../../../components/documents/DocumentStatusBadge.vue"
import { formatDisplayDate } from "../../../utils/dateFormat.js"
import { stageNewDocumentDefaults } from "../../../utils/newDocumentDefaults.js"
import { formatNumber, newWorkOrderDefaults } from "./simpleCutting.js"
import "./simple.css"

const route = useRoute()
const router = useRouter()
const workOrders = ref([])
const units = ref([])
const search = ref("")
const loading = ref(true)
const error = ref("")
let searchTimer = null

const unitNames = computed(() => units.value.map((unit) => unit.supplier_name || unit.name).join(", "))
const workOrderRoute = (workOrderId) => ({ name: "cutting-work-order", params: { workOrderId } })
const open = (name) => router.push(workOrderRoute(name))

function newWorkOrder() {
	stageNewDocumentDefaults("YRP Work Order", newWorkOrderDefaults(units.value), route.fullPath)
	router.push({ name: "cutting-work-order-new" })
}

async function load() {
	loading.value = true
	error.value = ""
	try {
		const result = await getSimpleWorkOrders(search.value.trim())
		workOrders.value = result?.work_orders || []
		units.value = result?.suppliers || []
	} catch (reason) {
		error.value = reason?.message || "Unable to load work orders."
	} finally {
		loading.value = false
	}
}

watch(search, () => {
	clearTimeout(searchTimer)
	searchTimer = setTimeout(load, 250)
})
onMounted(load)
</script>
