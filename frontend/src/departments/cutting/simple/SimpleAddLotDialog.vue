<template>
	<Dialog :visible="visible" modal class="erp-dialog--sm" header="Add Lot" :dismissable-mask="false" @update:visible="emit('update:visible', $event)">
		<div class="simple-dialog-form">
			<div class="simple-field">
				<span class="required">Lot</span>
				<LinkField v-model="lot" doctype="SD YRP Lot" :search-handler="searchLots" :allow-create="false" :show-open-button="false" placeholder="Search lot or item" empty-message="No lot without a cutting Work Order matches." aria-label="Lot" />
			</div>
			<label class="simple-field">
				<span class="required">Cutting Unit</span>
				<select v-model="supplier" class="erp-native-select" aria-label="Cutting Unit">
					<option value="" disabled>Select unit</option>
					<option v-for="unit in units" :key="unit.name" :value="unit.name">{{ unit.supplier_name || unit.name }}</option>
				</select>
			</label>
			<label class="simple-field">
				<span class="required">Rate</span>
				<InputNumber v-model="rate" :min="0" :max-fraction-digits="3" :use-grouping="false" placeholder="Rate per piece" input-class="simple-number-input" aria-label="Rate" />
				<small v-if="rateHint" class="erp-help-text">{{ rateHint }}</small>
			</label>
			<Message v-if="warning" severity="warn" :closable="false">{{ warning }}</Message>
			<Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
		</div>
		<template #footer>
			<Button label="Cancel" severity="secondary" text :disabled="saving" @click="emit('update:visible', false)" />
			<Button label="Create Work Order" icon="pi pi-check" :loading="saving" :disabled="!canCreateLotWorkOrder(lot, supplier, rate)" @click="create" />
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

import { createLotWorkOrder, getRecentProcessRate, searchAddableLots } from "../../../api/simpleCutting.js"
import LinkField from "../../../components/common/LinkField.vue"
import { getDefaultFromSupplier } from "../../../utils/supplierPreference.js"
import { addableLotOptions, canCreateLotWorkOrder, createdLotDetail, ipdWarning, newWorkOrderDefaults } from "./simpleCutting.js"

const props = defineProps({
	visible: { type: Boolean, default: false },
	units: { type: Array, default: () => [] },
})
const emit = defineEmits(["update:visible", "created"])

const toast = useToast()
const lot = ref("")
const supplier = ref("")
const error = ref("")
const saving = ref(false)
const rate = ref(null)
const rateHint = ref("")
const options = ref([])
const warning = computed(() => ipdWarning(options.value.find((row) => row.name === lot.value)))
let rateRequest = 0

async function loadRecentRate() {
	const request = ++rateRequest
	rateHint.value = ""
	if (!props.visible || !lot.value || !supplier.value) return
	try {
		const recent = await getRecentProcessRate(lot.value, supplier.value)
		if (request !== rateRequest) return
		if (recent?.rate !== null && recent?.rate !== undefined && Number(recent.rate) > 0) {
			rate.value = Number(recent.rate)
			rateHint.value = recent.lot
				? `Prefilled from ${recent.process_cost} (${recent.lot})`
				: `Prefilled from ${recent.process_cost}`
		} else {
			rate.value = null
		}
	} catch {
		if (request === rateRequest) rateHint.value = ""
	}
}

async function searchLots(search) {
	options.value = addableLotOptions(await searchAddableLots(search))
	return options.value
}

async function create() {
	saving.value = true
	error.value = ""
	try {
		const result = await createLotWorkOrder(lot.value, supplier.value, rate.value)
		toast.add({ severity: "success", summary: "Work Order created", detail: createdLotDetail(result), life: 5000 })
		emit("update:visible", false)
		emit("created", result.lot)
	} catch (reason) {
		error.value = reason?.message || "Unable to create the Work Order."
	} finally {
		saving.value = false
	}
}

watch(
	() => props.visible,
	(visible) => {
		if (!visible) return
		rateRequest += 1
		lot.value = ""
		rate.value = null
		rateHint.value = ""
		const mapped = getDefaultFromSupplier()
		const mappedUnit = mapped && (props.units || []).some((unit) => unit.name === mapped) ? mapped : ""
		supplier.value = mappedUnit || newWorkOrderDefaults(props.units).supplier || ""
		error.value = ""
	},
)

watch([lot, supplier], ([nextLot, nextSupplier]) => {
	if (!props.visible) return
	if (!nextLot || !nextSupplier) {
		rateRequest += 1
		rate.value = null
		rateHint.value = ""
		return
	}
	loadRecentRate()
})
</script>
