<template>
	<Dialog :visible="visible" modal class="erp-dialog--lg" :dismissable-mask="false" @update:visible="emit('update:visible', $event)">
		<template #header><div class="simple-dialog-title"><strong>Make Lot Transfer</strong><code>{{ lot.lot }}</code></div></template>
		<div class="simple-dialog-form">
			<div class="simple-field-grid">
				<label class="simple-field"><span>From Lot</span><input class="p-inputtext" :value="lot.lot" readonly aria-label="From Lot"></label>
				<div class="simple-field">
					<span class="required">To Lot</span>
					<LinkField v-model="toLot" doctype="SD YRP Lot" :filters="{ name: ['!=', lot.lot] }" :show-open-button="false" aria-label="To Lot" />
				</div>
			</div>
			<div v-if="!rows.length" class="erp-empty-state"><i class="pi pi-inbox" aria-hidden="true" /><strong>No fabric balance</strong><span>This lot holds no fabric stock to transfer.</span></div>
			<div v-else class="erp-table-wrap">
				<table class="erp-data-table simple-table">
					<thead>
						<tr>
							<th>Item</th>
							<th>Warehouse</th>
							<th>Received Type</th>
							<th class="erp-number">Balance</th>
							<th class="erp-number">Qty</th>
							<th>UOM</th>
							<th v-if="hasSecondary" class="erp-number">Secondary Balance</th>
							<th v-if="hasSecondary" class="erp-number">{{ secondaryHeading }}</th>
						</tr>
					</thead>
					<tbody>
						<tr v-for="(row, index) in rows" :key="index">
							<td>{{ row.item }}</td>
							<td>{{ row.warehouse }}</td>
							<td>{{ row.received_type }}</td>
							<td class="erp-number">{{ formatNumber(row.balance, 2) }}</td>
							<td class="erp-number"><InputNumber v-model="row.qty" :min="0" :max-fraction-digits="3" input-class="simple-number-input" :aria-label="`${row.item} qty`" /></td>
							<td>{{ row.uom }}</td>
							<td v-if="hasSecondary" class="erp-number">{{ row.secondary_balance_display || "—" }}</td>
							<td v-if="hasSecondary" class="erp-number simple-transfer__secondary">
								<SecondaryQtyInputs
									v-if="hasManagedSecondaryUom(row)"
									:cell="row"
									:item-rule="row.secondary_uoms"
									:require-mandatory="Number(row.qty) > 0"
									:label="`Secondary quantity for ${row.item}`"
									@update="setSecondaryEntries(row, $event)"
								/>
								<span v-else>—</span>
							</td>
						</tr>
					</tbody>
				</table>
			</div>
			<Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
		</div>
		<template #footer>
			<Button label="Cancel" severity="secondary" text :disabled="saving" @click="emit('update:visible', false)" />
			<Button label="Create" icon="pi pi-check" :loading="saving" :disabled="!rows.length" @click="create" />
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

import { makeLotTransfer } from "../../../api/simpleCutting.js"
import LinkField from "../../../components/common/LinkField.vue"
import SecondaryQtyInputs from "../../../components/stock/SecondaryQtyInputs.vue"
import { hasRequiredSecondaryQuantity, secondaryQtyLabel, setSecondaryEntries } from "../../../engine/stock/secondaryQuantities.js"
import { formatNumber, hasManagedSecondaryUom, lotTransferPayload, lotTransferRows } from "./simpleCutting.js"

const props = defineProps({
	visible: { type: Boolean, default: false },
	lot: { type: Object, required: true },
})
const emit = defineEmits(["update:visible", "saved"])

const toast = useToast()
const toLot = ref("")
const rows = ref([])
const error = ref("")
const saving = ref(false)
const hasSecondary = computed(() => rows.value.some(hasManagedSecondaryUom))
const secondaryHeading = computed(() => secondaryQtyLabel(rows.value.flatMap((row) => (hasManagedSecondaryUom(row) ? row.secondary_uoms.mandatory : []))))

watch(() => props.visible, (visible) => {
	if (!visible) return
	toLot.value = ""
	rows.value = lotTransferRows(props.lot.transfer_rows)
	error.value = ""
}, { immediate: true })

async function create() {
	const payload = lotTransferPayload(rows.value, props.lot.transfer_rows)
	const missingSecondary = rows.value.find(
		(row) => Number(row.qty) > 0 && hasManagedSecondaryUom(row) && !hasRequiredSecondaryQuantity(row, row.secondary_uoms),
	)
	error.value = !toLot.value
		? "To Lot is required."
		: !payload.length
			? "Enter a qty on at least one row."
			: missingSecondary
				? `Enter Secondary Qty (${missingSecondary.secondary_uoms.mandatory.join(" / ")}) for ${missingSecondary.item}.`
				: ""
	if (error.value || saving.value) return
	saving.value = true
	try {
		const result = await makeLotTransfer(props.lot.lot, toLot.value, payload)
		toast.add({ severity: "success", summary: `${result?.name || "Lot Transfer"} submitted`, detail: `Moved to ${toLot.value}. Lot balance updated.`, life: 4000 })
		emit("saved", result?.lot)
		emit("update:visible", false)
	} catch (reason) {
		error.value = reason?.message || "Unable to create the Lot Transfer."
	} finally {
		saving.value = false
	}
}
</script>

<style scoped>
.simple-table :deep(.p-inputnumber) { width: 110px; }
.simple-transfer__secondary { min-width: 140px; }
</style>
