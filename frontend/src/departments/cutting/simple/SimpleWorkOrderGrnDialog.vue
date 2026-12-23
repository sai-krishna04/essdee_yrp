<template>
	<Dialog :visible="visible" modal class="erp-dialog--lg" :dismissable-mask="false" @update:visible="emit('update:visible', $event)" @show="load()">
		<template #header>
			<div class="simple-dialog-title">
				<strong>Create GRN</strong>
				<code v-if="workOrder">{{ workOrder }}</code>
			</div>
		</template>
		<div class="simple-dialog-form">
			<div class="simple-process-fields">
				<label class="simple-field">
					<span>From Supplier</span>
					<input class="p-inputtext" :value="values.supplier" readonly aria-label="From Supplier" />
				</label>
				<div class="simple-field">
					<span class="required">Delivery Location</span>
					<LinkField v-model="values.deliveryLocation" doctype="Supplier" :allow-create="false" :show-open-button="false" placeholder="Delivery Location" aria-label="Delivery Location" />
				</div>
				<div class="simple-field simple-field--full">
					<span :class="{ required: requiresDeliveryChallan }">Delivery Challan</span>
					<LinkField v-model="values.deliveryChallan" doctype="YRP Delivery Challan" :filters="{ work_order: workOrder, docstatus: 1 }" :allow-create="false" :show-open-button="false" show-clear placeholder="Optional Delivery Challan" aria-label="Delivery Challan" />
				</div>
			</div>
			<p v-if="loading" class="erp-help-text">Loading receivables for this Work Order…</p>
			<template v-else-if="receivableSections.length">
				<h3 class="simple-process-heading">Receivables for this GRN</h3>
				<SimpleDeliverablesGrid :sections="receivableSections" />
				<p class="erp-help-text">A draft GRN is created with the quantities received for each size above.</p>
			</template>
			<Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
		</div>
		<template #footer>
			<Button label="Cancel" severity="secondary" text :disabled="saving" @click="emit('update:visible', false)" />
			<Button label="Save" icon="pi pi-check" :loading="saving" :disabled="loading || !canSaveSimpleGrn(values.deliveryLocation, receivableSections, { requiresDeliveryChallan, deliveryChallan: values.deliveryChallan })" @click="save" />
		</template>
	</Dialog>
</template>

<script setup>
/** Creates a Goods Received Note directly from a Simple Lot Work Order using the same grid popup as Create Work Order, showing receivable quantities. */
import Button from "primevue/button"
import Dialog from "primevue/dialog"
import Message from "primevue/message"
import { useToast } from "primevue/usetoast"
import { reactive, ref, watch } from "vue"

import { createWorkOrderGrn, getWorkOrderGrnPreview } from "../../../api/simpleCutting.js"
import LinkField from "../../../components/common/LinkField.vue"
import SimpleDeliverablesGrid from "./SimpleDeliverablesGrid.vue"
import { accessoryPayload, canSaveSimpleGrn, quantityGrid } from "./simpleCutting.js"
import "./simple.css"

const props = defineProps({ visible: { type: Boolean, default: false }, workOrder: { type: String, default: "" } })
const emit = defineEmits(["update:visible", "created"])

const toast = useToast()
const values = reactive({ supplier: "", deliveryLocation: "", deliveryChallan: "" })
const requiresDeliveryChallan = ref(false)
const receivableSections = ref([])
const loading = ref(false)
const saving = ref(false)
const error = ref("")
let previewRequest = 0
let loadingInitial = false

async function load(deliveryChallan = undefined) {
	if (!props.workOrder) return
	const request = ++previewRequest
	if (deliveryChallan === undefined) {
		loadingInitial = true
		Object.assign(values, { supplier: "", deliveryLocation: "", deliveryChallan: "" })
		requiresDeliveryChallan.value = false
	}
	receivableSections.value = []
	error.value = ""
	loading.value = true
	try {
		const preview = await getWorkOrderGrnPreview(props.workOrder, deliveryChallan)
		if (request !== previewRequest) return
		values.supplier = preview.supplier || ""
		if (!values.deliveryLocation) values.deliveryLocation = preview.delivery_location || ""
		if (deliveryChallan === undefined) values.deliveryChallan = preview.delivery_challan || ""
		requiresDeliveryChallan.value = Boolean(preview.requires_delivery_challan)
		const primary = preview.primary_attribute || ""
		const colour = preview.colour_attribute || ""
		receivableSections.value = quantityGrid(preview.receivables || [], primary, false, colour ? [colour] : [])
	} catch (reason) {
		if (request === previewRequest) error.value = reason?.message || "Unable to load receivables for this Work Order."
	} finally {
		if (request === previewRequest) {
			loading.value = false
			await Promise.resolve()
			loadingInitial = false
		}
	}
}

async function save() {
	saving.value = true
	error.value = ""
	try {
		const result = await createWorkOrderGrn(props.workOrder, values.deliveryLocation, accessoryPayload(receivableSections.value), values.deliveryChallan)
		toast.add({ severity: "success", summary: "Draft GRN created", detail: `${result.goods_received_note} · ${props.workOrder}`, life: 6000 })
		emit("update:visible", false)
		emit("created", result)
	} catch (reason) {
		error.value = reason?.message || "Unable to create the Goods Received Note."
	} finally {
		saving.value = false
	}
}

watch(() => values.deliveryChallan, (dc, previous) => {
	if (props.visible && !loadingInitial && dc !== previous) load(dc || "")
})
</script>

<style scoped>
.simple-process-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px 16px; align-items: end; }
.simple-field--full { grid-column: 1 / -1; }
.simple-process-heading { margin: 8px 0 0; font-size: 15px; }
@media (max-width: 640px) { .simple-process-fields { grid-template-columns: 1fr; } }
</style>
