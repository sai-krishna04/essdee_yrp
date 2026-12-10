<template>
	<div class="simple-wo-chip">
		<i class="pi pi-briefcase" aria-hidden="true" />
		<RouterLink :to="{ name: 'cutting-work-order', params: { workOrderId: workOrder.name } }"><strong>{{ workOrder.name }}</strong></RouterLink>
		<small>{{ workOrder.supplier_name || workOrder.supplier }}</small>
		<DocumentStatusBadge :label="workOrder.open_status || 'Open'" />
	</div>
</template>

<script setup>
/** One cutting Work Order of the lot, opening the cutting Work Order page. */
import DocumentStatusBadge from "../../../components/documents/DocumentStatusBadge.vue"

defineProps({ workOrder: { type: Object, required: true } })
</script>
