<template>
	<Dialog :visible="visible" modal class="erp-dialog--lg" header="Add Lot" :dismissable-mask="false" @update:visible="emit('update:visible', $event)">
		<div class="simple-dialog-form">
			<div class="simple-field">
				<span class="required">Lot</span>
				<LinkField v-model="lot" doctype="SD YRP Lot" :search-handler="searchCompactingLots" :allow-create="false" :show-open-button="false" placeholder="Search lot or item" empty-message="No lot without a cutting Work Order matches." aria-label="Lot" />
			</div>
			<div class="simple-field">
				<span class="required">From Supplier</span>
				<LinkField v-model="fromLocation" doctype="Supplier" :allow-create="false" :show-open-button="false" placeholder="From Supplier" aria-label="From Supplier" />
			</div>
			<div class="simple-field">
				<span class="required">To Supplier</span>
				<LinkField v-model="supplier" doctype="Supplier" :allow-create="false" :show-open-button="false" placeholder="To Supplier" aria-label="To Supplier" />
			</div>
			<p v-if="loadingRows" class="erp-help-text">Loading the lot's cloth…</p>
			<CompactingDeliverablesMatrix v-else-if="rows.length" :rows="rows" />
			<Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
		</div>
		<template #footer>
			<Button label="Cancel" severity="secondary" text :disabled="saving" @click="emit('update:visible', false)" />
			<Button label="Save" icon="pi pi-check" :loading="saving" :disabled="!canSaveCompactingLot(lot, fromLocation, supplier, rows)" @click="save" />
		</template>
	</Dialog>
</template>

<script setup>
import Button from "primevue/button"
import Dialog from "primevue/dialog"
import Message from "primevue/message"
import { useToast } from "primevue/usetoast"
import { ref, watch } from "vue"

import { createCompactingLot, getCompactingLotDeliverables, searchCompactingLots } from "../../../api/compacting.js"
import LinkField from "../../../components/common/LinkField.vue"
import { getDefaultFromSupplier } from "../../../utils/supplierPreference.js"
import CompactingDeliverablesMatrix from "./CompactingDeliverablesMatrix.vue"
import { canSaveCompactingLot, createdDetail, deliverableRows, quantityPayload } from "./compacting.js"
import "../simple/simple.css"

const props = defineProps({ visible: { type: Boolean, default: false } })
const emit = defineEmits(["update:visible", "created"])

const toast = useToast()
const lot = ref("")
const fromLocation = ref(getDefaultFromSupplier())
const supplier = ref("")
const rows = ref([])
const loadingRows = ref(false)
const saving = ref(false)
const error = ref("")

async function loadRows(selected) {
	rows.value = []
	error.value = ""
	if (!selected) return
	loadingRows.value = true
	try {
		rows.value = deliverableRows(await getCompactingLotDeliverables(selected))
	} catch (reason) {
		error.value = reason?.message || "Unable to load the lot's cloth."
	} finally {
		loadingRows.value = false
	}
}

async function save() {
	saving.value = true
	error.value = ""
	try {
		const result = await createCompactingLot(lot.value, fromLocation.value, supplier.value, quantityPayload(rows.value))
		toast.add({ severity: "success", summary: "Saved", detail: createdDetail(result), life: 6000 })
		emit("update:visible", false)
		emit("created", result)
	} catch (reason) {
		error.value = reason?.message || "Unable to save."
	} finally {
		saving.value = false
	}
}

watch(lot, loadRows)
watch(
	() => props.visible,
	(visible) => {
		if (!visible) return
		lot.value = ""
		fromLocation.value = getDefaultFromSupplier()
		supplier.value = ""
		rows.value = []
		error.value = ""
	},
)
</script>
