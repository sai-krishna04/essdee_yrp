<template>
	<Dialog :visible="visible" modal class="erp-dialog--xl" :dismissable-mask="false" @update:visible="emit('update:visible', $event)">
		<template #header><div class="simple-dialog-title"><strong>Close Cutting</strong><code>{{ workOrder }}</code></div></template>
		<div class="simple-dialog-form">
			<div v-if="!rows.length" class="erp-empty-state"><i class="pi pi-inbox" aria-hidden="true" /><strong>No fabric deliverables</strong><span>This Work Order has no fabric to account for.</span></div>
			<div v-else class="erp-table-wrap">
				<table class="erp-data-table simple-table">
					<thead>
						<tr>
							<th>Fabric</th>
							<th class="erp-number">Delivered</th>
							<th class="erp-number">Used in entries</th>
							<th class="erp-number">Balance at unit</th>
							<th class="erp-number">Remaining stock</th>
							<th v-if="hasSecondaryRows" class="erp-number">Remaining Secondary</th>
							<th class="erp-number">Fabric used</th>
							<th class="erp-number">Written off now</th>
							<th class="erp-number">Kept in unit</th>
						</tr>
					</thead>
					<tbody>
						<tr v-for="row in rows" :key="row.deliverable_row">
							<td>{{ row.item_variant }}</td>
							<td class="erp-number">
								{{ formatNumber(row.delivered, 2) }}
								<small v-if="row.secondary_delivered_display" class="simple-close__secondary">{{ row.secondary_delivered_display }}</small>
							</td>
							<td class="erp-number">{{ formatNumber(row.used_in_entries, 2) }}</td>
							<td class="erp-number">
								{{ formatNumber(row.balance_at_unit, 2) }}
								<small v-if="row.secondary_balance_display" class="simple-close__secondary">{{ row.secondary_balance_display }}</small>
							</td>
							<td class="erp-number"><InputNumber v-model="row.remaining" :min="0" :max-fraction-digits="3" :invalid="closeRowResult(row).invalid" input-class="simple-number-input" :aria-label="`${row.item_variant} remaining stock`" /></td>
							<td v-if="hasSecondaryRows" class="erp-number simple-close__sec-cell">
								<SecondaryQtyInputs
									v-if="hasManagedSecondaryUom(row)"
									:cell="row"
									:item-rule="row.secondary_uoms"
									:label="`Remaining secondary quantity for ${row.item_variant}`"
									@update="setSecondaryEntries(row, $event)"
								/>
								<span v-else class="simple-muted">—</span>
							</td>
							<td class="erp-number">{{ formatNumber(closeRowResult(row).used, 2) }}</td>
							<td class="erp-number">
								{{ formatNumber(closeRowResult(row).writtenOff, 2) }}
								<small v-if="closeRowResult(row).secondaryWrittenOffDisplay" class="simple-close__secondary">{{ closeRowResult(row).secondaryWrittenOffDisplay }}</small>
							</td>
							<td class="erp-number">
								{{ formatNumber(closeRowResult(row).keptInUnit, 2) }}
								<small v-if="closeRowResult(row).secondaryKeptDisplay" class="simple-close__secondary">{{ closeRowResult(row).secondaryKeptDisplay }}</small>
							</td>
						</tr>
					</tbody>
				</table>
			</div>
			<Message v-if="rows.length" :severity="hasRemaining ? 'info' : 'secondary'" :closable="false">
				{{ hasRemaining
					? "Remaining stock entered: No Stock Reduce will be checked on the Work Order. Only the Written off now qty is deducted and added to GRN valuation; Remaining stock stays in the cutting unit."
					: "Remaining stock is 0: Full balance at unit will be written off and its value split across the received GRN items (standard Work Order close)." }}
			</Message>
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
import { computed, ref, watch } from "vue"

import { closeSimpleCutting } from "../../../api/simpleCutting.js"
import SecondaryQtyInputs from "../../../components/stock/SecondaryQtyInputs.vue"
import { setSecondaryEntries } from "../../../engine/stock/secondaryQuantities.js"
import { closeHasRemaining, closePayload, closeRowResult, closeRows, formatNumber, hasManagedSecondaryUom } from "./simpleCutting.js"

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
const hasRemaining = computed(() => closeHasRemaining(rows.value))
const hasSecondaryRows = computed(() => rows.value.some((row) => hasManagedSecondaryUom(row)))

watch(() => props.visible, (visible) => {
	if (!visible) return
	rows.value = closeRows(props.deliverables)
	error.value = ""
}, { immediate: true })

async function close() {
	const invalid = rows.value.find((row) => closeRowResult(row).invalid)
	error.value = invalid
		? Number(invalid.remaining || 0) < 0
			? `Remaining stock for ${invalid.item_variant} cannot be negative.`
			: `Remaining stock or secondary quantity for ${invalid.item_variant} exceeds Balance at unit.`
		: ""
	if (error.value || saving.value) return
	saving.value = true
	try {
		const result = await closeSimpleCutting(props.workOrder, closePayload(rows.value))
		const summary = `${props.workOrder} closed`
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
.simple-close__sec-cell { min-width: 145px; }
.simple-close__sec-cell :deep(.p-inputnumber) { width: 80px; }
.simple-close__secondary { display: block; color: var(--erp-text-muted); font-size: var(--erp-font-size-min); white-space: nowrap; }
.simple-muted { color: var(--erp-text-muted); }
</style>
