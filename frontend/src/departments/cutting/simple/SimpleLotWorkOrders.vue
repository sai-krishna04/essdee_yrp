<template>
	<section class="simple-entries">
		<div class="simple-section-head"><h2>Work Orders</h2><span>Every Work Order of this lot</span></div>
		<div v-if="workOrders.length" class="simple-filters" role="search" aria-label="Filter lot work orders">
			<label class="simple-search">
				<i class="pi pi-search" aria-hidden="true" />
				<InputText v-model="filters.search" placeholder="Search work order, process or supplier" aria-label="Search lot work orders" />
			</label>
			<Select v-if="processOptions.length" v-model="filters.process" :options="processOptions" placeholder="All processes" show-clear class="simple-filter-control" aria-label="Filter by process" />
			<Select v-if="supplierOptions.length" v-model="filters.supplier" :options="supplierOptions" placeholder="All suppliers" filter show-clear class="simple-filter-control" aria-label="Filter by supplier" />
			<Select v-if="statusOptions.length" v-model="filters.status" :options="statusOptions" placeholder="All statuses" show-clear class="simple-filter-control" aria-label="Filter by status" />
			<div class="simple-filter-meta">
				<span>{{ filteredWorkOrders.length }} of {{ workOrders.length }}</span>
				<Button v-if="hasActiveFilters" label="Clear" icon="pi pi-filter-slash" severity="secondary" text size="small" @click="clearFilters" />
			</div>
		</div>
		<div v-if="!workOrders.length" class="erp-empty-state"><i class="pi pi-briefcase" aria-hidden="true" /><strong>No Work Orders yet</strong><span>Use Create Work Order to send the cut pieces on.</span></div>
		<div v-else-if="!filteredWorkOrders.length" class="erp-empty-state"><i class="pi pi-filter-slash" aria-hidden="true" /><strong>No matching Work Orders</strong><span>Adjust or clear the filters to see this lot's Work Orders.</span></div>
		<div v-else class="erp-table-wrap">
			<table class="erp-data-table simple-table">
				<thead>
					<tr><th>Work Order</th><th>Process</th><th>To Supplier</th><th>WO Date</th><th>Expected Delivery</th><th class="erp-number">Pieces</th><th>Status</th><th>Action</th></tr>
				</thead>
				<tbody>
					<tr v-for="row in filteredWorkOrders" :key="row.name" class="simple-row--link" @click="open(row.name)">
						<td><RouterLink :to="workOrderRoute(row.name)" @click.stop.prevent="open(row.name)">{{ row.name }}</RouterLink></td>
						<td>{{ row.process_name }}</td>
						<td>{{ row.supplier || "—" }}</td>
						<td>{{ formatDisplayDate(row.wo_date) }}</td>
						<td>{{ formatDisplayDate(row.expected_delivery_date) }}</td>
						<td class="erp-number">{{ formatNumber(row.planned_quantity) }}</td>
						<td><DocumentStatusBadge :label="workOrderDisplayStatus(row)" /></td>
						<td @click.stop>
							<Button
								v-if="hasRowAction(row)"
								label="Action"
								icon="pi pi-chevron-down"
								icon-pos="right"
								size="small"
								severity="secondary"
								outlined
								:aria-label="`Actions for ${row.name}`"
								@click="toggleActionMenu($event, row)"
							/>
							<span v-else class="simple-muted">—</span>
						</td>
					</tr>
				</tbody>
			</table>
		</div>

		<Menu ref="actionMenu" :model="actionMenuItems" popup />
		<SimpleWorkOrderDcDialog v-model:visible="dcVisible" :work-order="selectedWorkOrder" @created="dcCreated" />
		<SimpleWorkOrderGrnDialog v-model:visible="grnVisible" :work-order="selectedWorkOrder" @created="grnCreated" />
	</section>
</template>

<script setup>
/** Every Work Order of the lot; a row opens its Work Order and offers Action -> Create DC / Create GRN popups. */
import Button from "primevue/button"
import InputText from "primevue/inputtext"
import Menu from "primevue/menu"
import Select from "primevue/select"
import { computed, reactive, ref } from "vue"
import { useRoute, useRouter } from "vue-router"

import DocumentStatusBadge from "../../../components/documents/DocumentStatusBadge.vue"
import { formatDisplayDate } from "../../../utils/dateFormat.js"
import SimpleWorkOrderDcDialog from "./SimpleWorkOrderDcDialog.vue"
import SimpleWorkOrderGrnDialog from "./SimpleWorkOrderGrnDialog.vue"
import { filterSimpleWorkOrders, formatNumber, openFromList, workOrderDisplayStatus, workOrderRowActions } from "./simpleCutting.js"

const props = defineProps({ lot: { type: String, required: true }, workOrders: { type: Array, default: () => [] } })
const emit = defineEmits(["changed"])

const router = useRouter()
const route = useRoute()
const actionMenu = ref(null)
const activeRow = ref(null)
const selectedWorkOrder = ref("")
const dcVisible = ref(false)
const grnVisible = ref(false)
const filters = reactive({ search: "", process: "", supplier: "", status: "" })

const processOptions = computed(() => [...new Set(props.workOrders.map((row) => row.process_name).filter(Boolean))].sort())
const supplierOptions = computed(() => [...new Set(props.workOrders.map((row) => row.supplier).filter(Boolean))].sort())
const statusOptions = computed(() => [...new Set(props.workOrders.map((row) => workOrderDisplayStatus(row)).filter(Boolean))].sort())
const filteredWorkOrders = computed(() => filterSimpleWorkOrders(props.workOrders, filters))
const hasActiveFilters = computed(() => Object.values(filters).some(Boolean))

function clearFilters() {
	Object.assign(filters, { search: "", process: "", supplier: "", status: "" })
}

const workOrderRoute = (name) => ({ name: "cutting-work-order", params: { workOrderId: name } })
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
		backPath: router.resolve({ name: "cutting-simple-lot", params: { lot: props.lot }, query: { tab: "work-orders" } }).fullPath,
	})
}

function hasRowAction(row) {
	const actions = workOrderRowActions(row)
	return actions.canCreateDc || actions.canCreateGrn
}

const actionMenuItems = computed(() => {
	const row = activeRow.value
	if (!row) return []
	const actions = workOrderRowActions(row)
	const items = []
	if (actions.canCreateDc) {
		items.push({ label: "Create DC", icon: "pi pi-truck", command: () => { selectedWorkOrder.value = row.name; dcVisible.value = true } })
	}
	if (actions.canCreateGrn) {
		items.push({ label: "Create GRN", icon: "pi pi-inbox", command: () => { selectedWorkOrder.value = row.name; grnVisible.value = true } })
	}
	return items
})

function toggleActionMenu(event, row) {
	activeRow.value = row
	actionMenu.value?.toggle(event)
}

function dcCreated(result) {
	if (result?.delivery_challan) {
		return router.push({
			name: "cutting-delivery-challan",
			params: { deliveryChallanId: result.delivery_challan },
		})
	}
	emit("changed")
}

function grnCreated(result) {
	if (result?.goods_received_note) {
		return router.push({
			name: "cutting-goods-received-note",
			params: { goodsReceivedNoteId: result.goods_received_note },
		})
	}
	emit("changed")
}
</script>

<style scoped>
.simple-muted { color: var(--erp-text-muted); }
</style>
