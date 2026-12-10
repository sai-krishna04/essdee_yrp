<template>
	<Dialog :visible="visible" modal class="erp-dialog--xl" :dismissable-mask="false" @update:visible="emit('update:visible', $event)">
		<template #header><div class="simple-dialog-title"><strong>Close Cutting</strong><code>{{ workOrder }}</code></div></template>
		<div class="simple-dialog-form">
			<div v-if="!rows.length" class="erp-empty-state"><i class="pi pi-inbox" aria-hidden="true" /><strong>No fabric deliverables</strong><span>This Work Order has no fabric to account for.</span></div>
			<div v-else class="erp-table-wrap">
				<table class="erp-data-table simple-table">
					<thead><tr><th>Fabric</th><th class="erp-number">Delivered</th><th class="erp-number">Used in entries</th><th class="erp-number">Balance at unit</th><th class="erp-number">Fabric used</th><th class="erp-number">Written off now</th><th class="erp-number">Back to pending</th></tr></thead>
					<tbody>
						<tr v-for="row in rows" :key="row.deliverable_row">
							<td>{{ row.item_variant }}</td>
							<td class="erp-number">{{ formatNumber(row.delivered, 2) }}</td>
							<td class="erp-number">{{ formatNumber(row.used_in_entries, 2) }}</td>
							<td class="erp-number">{{ formatNumber(row.balance_at_unit, 2) }}</td>
							<td class="erp-number"><InputNumber v-model="row.used" :min="0" :max-fraction-digits="3" :invalid="closeRowResult(row).invalid" input-class="simple-number-input" :aria-label="`${row.item_variant} fabric used`" /></td>
							<td class="erp-number">{{ formatNumber(closeRowResult(row).writtenOff, 2) }}</td>
							<td class="erp-number">{{ formatNumber(closeRowResult(row).backToPending, 2) }}</td>
						</tr>
					</tbody>
				</table>
			</div>
			<Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
		</div>
		<template #footer>
			<Button label="Cancel" severity="secondary" text :disabled="saving" @click="emit('update:visible', false)" />
			<Button label="Close Cutting" icon="pi pi-check-square" :loading="saving" @click="close" />
		</template>
	</Dialog>
</template>

<script setup>
import Button from "primevue/button"
import Dialog from "primevue/dialog"
import InputNumber from "primevue/inputnumber"
import Message from "primevue/message"
import { useToast } from "primevue/usetoast"
import { ref, watch } from "vue"

import { closeSimpleCutting } from "../../../api/simpleCutting.js"
import { closeRowResult, closeRows, formatNumber } from "./simpleCutting.js"

const props = defineProps({
	visible: { type: Boolean, default: false },
	workOrder: { type: String, default: "" },
	/** `close[workOrder]` rows of the lot payload. */
	deliverables: { type: Array, default: () => [] },
})
const emit = defineEmits(["update:visible", "saved"])

const toast = useToast()
const rows = ref([])
const error = ref("")
const saving = ref(false)

watch(() => props.visible, (visible) => {
	if (!visible) return
	rows.value = closeRows(props.deliverables)
	error.value = ""
}, { immediate: true })

async function close() {
	const invalid = rows.value.find((row) => closeRowResult(row).invalid)
	error.value = invalid ? `Fabric used for ${invalid.item_variant} cannot be below Used in entries.` : ""
	if (error.value || saving.value) return
	saving.value = true
	try {
		const result = await closeSimpleCutting(props.workOrder, rows.value.map((row) => ({ deliverable_row: row.deliverable_row, used: Number(row.used || 0) })))
		const summary = result?.status === "Close Request" ? `Close Request raised for ${props.workOrder}` : `${props.workOrder} closed`
		toast.add({ severity: "success", summary, life: 5000 })
		emit("saved", result?.lot)
		emit("update:visible", false)
	} catch (reason) {
		error.value = reason?.message || "Unable to close cutting."
	} finally {
		saving.value = false
	}
}
</script>

<style scoped>
.simple-table :deep(.p-inputnumber) { width: 110px; }
</style>
