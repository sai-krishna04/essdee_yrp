<template>
	<Dialog :visible="visible" modal class="erp-dialog--sm" header="Update Process Cost" :dismissable-mask="false" @update:visible="emit('update:visible', $event)" @show="reset">
		<div class="simple-dialog-form">
			<p>Work Order {{ workOrder }}<template v-if="lot"> · Lot {{ lot }}</template></p>
			<label class="simple-field">
				<span class="required">Rate</span>
				<InputNumber v-model="rate" :min="0" :max-fraction-digits="3" :use-grouping="false" placeholder="Rate per piece" input-class="simple-number-input" aria-label="Rate" />
			</label>
			<Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
		</div>
		<template #footer>
			<Button label="Cancel" severity="secondary" text :disabled="saving" @click="emit('update:visible', false)" />
			<Button label="Update" icon="pi pi-check" :loading="saving" :disabled="!(Number(rate) > 0)" @click="save" />
		</template>
	</Dialog>
</template>

<script setup>
/** Asks the rate and sets the Process Cost of a Process Cost Pending Work Order, unlocking its entries and GRN. */
import Button from "primevue/button"
import Dialog from "primevue/dialog"
import InputNumber from "primevue/inputnumber"
import Message from "primevue/message"
import { useToast } from "primevue/usetoast"
import { ref } from "vue"

import { updateProcessCost } from "../../../api/compacting.js"
import "../simple/simple.css"

const props = defineProps({ visible: { type: Boolean, default: false }, workOrder: { type: String, required: true }, lot: { type: String, default: "" } })
const emit = defineEmits(["update:visible", "updated"])

const toast = useToast()
const rate = ref(null)
const saving = ref(false)
const error = ref("")

function reset() {
	rate.value = null
	error.value = ""
}

async function save() {
	saving.value = true
	error.value = ""
	try {
		const result = await updateProcessCost(props.workOrder, rate.value)
		toast.add({ severity: "success", summary: "Process Cost updated", detail: `${result.work_order} · ${result.process_cost}. Entries and GRN can be made now.`, life: 6000 })
		emit("update:visible", false)
		emit("updated", result)
	} catch (reason) {
		error.value = reason?.message || "Unable to update the Process Cost."
	} finally {
		saving.value = false
	}
}
</script>
