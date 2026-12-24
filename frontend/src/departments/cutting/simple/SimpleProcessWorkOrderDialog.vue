<template>
	<Dialog :visible="visible" modal class="erp-dialog--lg" header="Create Work Order" :dismissable-mask="false" @update:visible="emit('update:visible', $event)" @show="reset">
		<div class="simple-dialog-form">
			<div class="simple-process-fields">
				<div class="simple-field">
					<span class="required">Process</span>
					<LinkField v-model="values.process" doctype="YRP Process" :allow-create="false" :show-open-button="false" placeholder="Process" aria-label="Process" />
				</div>
				<label class="simple-field">
					<span class="required">Rate</span>
					<InputNumber v-model="values.rate" :min="0" :max-fraction-digits="3" :use-grouping="false" placeholder="Rate per pcs" input-class="simple-number-input simple-rate-input" aria-label="Rate per pcs" />
					<small v-if="rateHint" class="erp-help-text">{{ rateHint }}</small>
				</label>
				<div class="simple-field">
					<span class="required">From Supplier</span>
					<LinkField v-model="values.fromLocation" doctype="Supplier" :allow-create="false" :show-open-button="false" placeholder="From Supplier" aria-label="From Supplier" />
				</div>
				<div class="simple-field">
					<span class="required">To Supplier</span>
					<LinkField v-model="values.supplier" doctype="Supplier" :allow-create="false" :show-open-button="false" placeholder="To Supplier" aria-label="To Supplier" />
				</div>
				<DateField v-model="values.expectedDeliveryDate" label="Expected Delivery Date" required />
				<label class="simple-make-dc"><ToggleSwitch v-model="values.makeDc" /><span>Make DC</span></label>
			</div>
			<p v-if="loading" class="erp-help-text">Loading the lot's cut pieces…</p>
			<template v-else-if="pieceSections.length">
				<h3 class="simple-process-heading">Pieces for this Work Order</h3>
				<SimpleDeliverablesGrid :sections="pieceSections" />
				<p class="erp-help-text">The Work Order is created for the full available quantity in {{ values.fromLocation || "the selected location" }} for each size with quantity above 0 (rows with 0 are omitted).<span v-if="values.makeDc"> A draft DC is created for the quantities entered above.</span></p>
				<details v-if="values.makeDc && accessorySections.length" class="simple-accessories">
					<summary><strong>Accessories</strong><span>{{ accessoriesLoading ? "Updating…" : `${accessorySections.length} items · fill what goes in this DC` }}</span><i class="pi pi-chevron-down" aria-hidden="true" /></summary>
					<SimpleDeliverablesGrid :sections="accessorySections" />
				</details>
			</template>
			<Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
		</div>
		<template #footer>
			<Button label="Cancel" severity="secondary" text :disabled="saving" @click="emit('update:visible', false)" />
			<Button label="Save" icon="pi pi-check" :loading="saving" :disabled="loading || accessoriesLoading || !canSaveProcessWorkOrder(values, pieceSections, accessorySections)" @click="save" />
		</template>
	</Dialog>
</template>

<script setup>
/** Creates a Work Order of the chosen process for the typed pieces, its Process Cost and, with Make DC, a DC of their panels and the accessories. */
import Button from "primevue/button"
import Dialog from "primevue/dialog"
import InputNumber from "primevue/inputnumber"
import Message from "primevue/message"
import ToggleSwitch from "primevue/toggleswitch"
import { useToast } from "primevue/usetoast"
import { nextTick, onBeforeUnmount, reactive, ref, watch } from "vue"

import { createProcessWorkOrder, getProcessPreview, getRecentProcessRate } from "../../../api/simpleCutting.js"
import DateField from "../../../components/common/DateField.vue"
import LinkField from "../../../components/common/LinkField.vue"
import { getDefaultFromSupplier } from "../../../utils/supplierPreference.js"
import SimpleDeliverablesGrid from "./SimpleDeliverablesGrid.vue"
import { accessoryGrid, accessoryPayload, canSaveProcessWorkOrder, pieceGrid, piecePayload } from "./simpleCutting.js"
import "./simple.css"

const props = defineProps({
	visible: { type: Boolean, default: false },
	lot: { type: String, required: true },
	defaultFromLocation: { type: String, default: "" },
})
const emit = defineEmits(["update:visible", "created"])

const toast = useToast()
const values = reactive({ process: "", fromLocation: "", supplier: "", rate: null, expectedDeliveryDate: "", makeDc: true })
const pieceSections = ref([])
const accessorySections = ref([])
const loading = ref(false)
const accessoriesLoading = ref(false)
const saving = ref(false)
const error = ref("")
const rateHint = ref("")
let primaryAttribute = ""
let colourAttribute = ""
let previewRequest = 0
let accessoryRequest = 0
let rateRequest = 0
let accessoryTimer = null
let resetting = false
let autoSettingProcess = false

async function reset() {
	resetting = true
	previewRequest += 1
	accessoryRequest += 1
	rateRequest += 1
	clearTimeout(accessoryTimer)
	accessoriesLoading.value = false
	rateHint.value = ""
	Object.assign(values, { process: "", fromLocation: getDefaultFromSupplier() || props.defaultFromLocation || "", supplier: "", rate: null, expectedDeliveryDate: "", makeDc: true })
	await nextTick()
	resetting = false
	await loadPreview("")
}

async function loadRecentRate() {
	const request = ++rateRequest
	rateHint.value = ""
	if (!props.visible || !props.lot || !values.process || !values.supplier) return
	try {
		const recent = await getRecentProcessRate(props.lot, values.supplier, values.process)
		if (request !== rateRequest) return
		if (recent?.rate !== null && recent?.rate !== undefined && Number(recent.rate) > 0) {
			values.rate = Number(recent.rate)
			rateHint.value = recent.lot
				? `Prefilled from ${recent.process_cost} (${recent.lot})`
				: `Prefilled from ${recent.process_cost}`
		} else {
			values.rate = null
		}
	} catch {
		if (request === rateRequest) rateHint.value = ""
	}
}

async function loadPreview(process) {
	const request = ++previewRequest
	accessoryRequest += 1
	clearTimeout(accessoryTimer)
	accessoriesLoading.value = false
	pieceSections.value = []
	accessorySections.value = []
	error.value = ""
	loading.value = true
	try {
		const preview = await getProcessPreview(props.lot, process || undefined, undefined, values.fromLocation || undefined)
		if (request !== previewRequest) return
		if (!values.process && preview.process) {
			autoSettingProcess = true
			values.process = preview.process
			await nextTick()
			autoSettingProcess = false
		}
		primaryAttribute = preview.primary_attribute
		colourAttribute = preview.colour_attribute || ""
		pieceSections.value = pieceGrid(preview.pieces, primaryAttribute, colourAttribute)
		accessorySections.value = accessoryGrid(preview.accessories || [], primaryAttribute, [], colourAttribute)
	} catch (reason) {
		if (request === previewRequest) error.value = reason?.message || "Unable to load the lot's cut pieces."
	} finally {
		if (request === previewRequest) loading.value = false
	}
}

async function save() {
	saving.value = true
	error.value = ""
	try {
		const accessories = values.makeDc ? accessoryPayload(accessorySections.value) : []
		const result = await createProcessWorkOrder(props.lot, values, piecePayload(pieceSections.value), accessories)
		const dc = result.delivery_challan ? ` · Draft DC ${result.delivery_challan}` : ""
		toast.add({ severity: "success", summary: "Work Order created", detail: `${result.work_order}${dc} · Process Cost ${result.process_cost}`, life: 6000 })
		emit("update:visible", false)
		emit("created", result)
	} catch (reason) {
		error.value = reason?.message || "Unable to create the Work Order."
	} finally {
		saving.value = false
	}
}

/** Accessories follow the typed pieces: refetched a moment after the last change. */
function refreshAccessories() {
	clearTimeout(accessoryTimer)
	if (!props.visible || !values.process) return
	const pieces = piecePayload(pieceSections.value)
	if (!pieces.some((row) => row.qty > 0)) return
	accessoriesLoading.value = true
	accessoryTimer = setTimeout(async () => {
		const request = ++accessoryRequest
		try {
			const preview = await getProcessPreview(props.lot, values.process, pieces, values.fromLocation || undefined)
			if (request === accessoryRequest) accessorySections.value = accessoryGrid(preview.accessories || [], primaryAttribute, accessorySections.value, colourAttribute)
		} catch (reason) {
			if (request === accessoryRequest) error.value = reason?.message || "Unable to work out the accessories."
		} finally {
			if (request === accessoryRequest) accessoriesLoading.value = false
		}
	}, 400)
}

watch(() => piecePayload(pieceSections.value).map((row) => row.qty).join(), (now, before) => {
	if (before && values.process) refreshAccessories()
})

watch(() => values.process, (process, previous) => {
	if (!props.visible || resetting || autoSettingProcess || process === previous) return
	if (!process) {
		previewRequest += 1
		accessoryRequest += 1
		clearTimeout(accessoryTimer)
		accessoriesLoading.value = false
		loading.value = false
		pieceSections.value = []
		accessorySections.value = []
		error.value = ""
		return
	}
	loadPreview(process)
})

watch(() => values.fromLocation, (location, previous) => {
	if (props.visible && !resetting && location !== previous) loadPreview(values.process)
})

onBeforeUnmount(() => clearTimeout(accessoryTimer))

watch([() => values.process, () => values.supplier], ([process, supplier]) => {
	if (!props.visible || resetting) return
	if (!process || !supplier) {
		rateRequest += 1
		values.rate = null
		rateHint.value = ""
		return
	}
	loadRecentRate()
})
</script>

<style scoped>
.simple-process-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px 16px; align-items: end; }
.simple-process-fields :deep(.simple-rate-input) { text-align: left; }
.simple-make-dc { display: inline-flex; align-items: center; gap: 10px; min-height: 40px; font-weight: 600; }
.simple-process-heading { margin: 8px 0 0; font-size: 15px; }
.simple-accessories { border: 1px solid var(--erp-border); border-radius: var(--erp-control-radius); background: var(--erp-surface); }
.simple-accessories > summary { display: flex; align-items: center; gap: 10px; padding: 10px 12px; cursor: pointer; list-style: none; }
.simple-accessories > summary::-webkit-details-marker { display: none; }
.simple-accessories > summary span { color: var(--erp-text-muted); font-size: var(--erp-font-size-min); }
.simple-accessories > summary i { margin-left: auto; transition: transform 0.15s; }
.simple-accessories[open] > summary i { transform: rotate(180deg); }
.simple-accessories > :not(summary) { padding: 0 12px 12px; }
@media (max-width: 640px) { .simple-process-fields { grid-template-columns: 1fr; } }
</style>
