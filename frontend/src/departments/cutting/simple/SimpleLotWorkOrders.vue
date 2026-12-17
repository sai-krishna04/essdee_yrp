<template>
	<section class="simple-entries">
		<div class="simple-section-head"><h2>Work Orders</h2><span>Every Work Order of this lot</span></div>
		<div v-if="!workOrders.length" class="erp-empty-state"><i class="pi pi-briefcase" aria-hidden="true" /><strong>No Work Orders yet</strong><span>Use Create Work Order to send the cut pieces on.</span></div>
		<div v-else class="erp-table-wrap">
			<table class="erp-data-table simple-table">
				<thead>
					<tr><th>Work Order</th><th>Process</th><th>To Supplier</th><th>WO Date</th><th>Expected Delivery</th><th class="erp-number">Pieces</th><th>Status</th></tr>
				</thead>
				<tbody>
					<tr v-for="row in workOrders" :key="row.name" class="simple-row--link" @click="open(row.name)">
						<td><RouterLink :to="workOrderRoute(row.name)" @click.stop.prevent="open(row.name)">{{ row.name }}</RouterLink></td>
						<td>{{ row.process_name }}</td>
						<td>{{ row.supplier || "—" }}</td>
						<td>{{ formatDisplayDate(row.wo_date) }}</td>
						<td>{{ formatDisplayDate(row.expected_delivery_date) }}</td>
						<td class="erp-number">{{ formatNumber(row.planned_quantity) }}</td>
						<td><DocumentStatusBadge :label="Number(row.docstatus) === 0 ? 'Draft' : row.open_status || 'Open'" /></td>
					</tr>
				</tbody>
			</table>
		</div>
	</section>
</template>

<script setup>
/** Every Work Order of the lot; a row opens its Work Order. */
import { useRoute, useRouter } from "vue-router"

import DocumentStatusBadge from "../../../components/documents/DocumentStatusBadge.vue"
import { formatDisplayDate } from "../../../utils/dateFormat.js"
import { formatNumber, openFromList } from "./simpleCutting.js"

const props = defineProps({ lot: { type: String, required: true }, workOrders: { type: Array, default: () => [] } })

const router = useRouter()
const route = useRoute()
const workOrderRoute = (name) => ({ name: "cutting-work-order", params: { workOrderId: name } })
const open = (name) => openFromList(router, route, {
	doctype: "YRP Work Order",
	filters: [["lot", "=", props.lot], ["docstatus", "<", 2]],
	orderBy: "creation desc, name desc",
	names: props.workOrders.map((row) => row.name),
	name,
	routeName: "cutting-work-order",
	paramName: "workOrderId",
	backPath: router.resolve({ name: "cutting-simple-lot", params: { lot: props.lot }, query: { tab: "work-orders" } }).fullPath,
})
</script>
