<template>
	<Dialog :visible="visible" modal class="erp-dialog--lg" :dismissable-mask="false" @update:visible="emit('update:visible', $event)" @show="load()">
		<template #header>
			<div class="simple-dialog-title">
				<strong>Create DC</strong>
				<code v-if="workOrder">{{ workOrder }}</code>
			</div>
		</template>
		<div class="simple-dialog-form">
			<div class="simple-process-fields">
				<div class="simple-field">
					<span class="required">From Supplier</span>
					<LinkField v-model="values.fromLocation" doctype="Supplier" :allow-create="false" :show-open-button="false" placeholder="From Supplier" aria-label="From Supplier" />
				</div>
				<label class="simple-field">
					<span>To Supplier</span>
					<input class="p-inputtext" :value="values.supplier" readonly aria-label="To Supplier" />
				</label>
			</div>
			<p v-if="loading" class="erp-help-text">Loading deliverables for this Work Order…</p>
			<template v-else-if="mode === 'pieces' && pieceSections.length">
				<h3 class="simple-process-heading">Pieces for this DC</h3>
				<SimpleDeliverablesGrid :sections="pieceSections" />
				<p class="erp-help-text">A draft DC is created with all panels for the piece quantities entered above.</p>
				<details v-if="accessorySections.length" class="simple-accessories">
					<summary><strong>Accessories</strong><span>{{ accessoriesLoading ? "Updating…" : `${accessorySections.length} items · fill what goes in this DC` }}</span><i class="pi pi-chevron-down" aria-hidden="true" /></summary>
					<SimpleDeliverablesGrid :sections="accessorySections" />
				</details>
			</template>
			<template v-else-if="itemSections.length">
				<h3 class="simple-process-heading">Deliverables for this DC</h3>
				<SimpleDeliverablesGrid :sections="itemSections" />
			</template>
			<Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
		</div>
		<template #footer>
			<Button label="Cancel" severity="secondary" text :disabled="saving" @click="emit('update:visible', false)" />
			<Button label="Save" icon="pi pi-check" :loading="saving" :disabled="loading || accessoriesLoading || !canSaveSimpleDc(values.fromLocation, mode, pieceSections, accessorySections, itemSections)" @click="save" />
		</template>
	</Dialog>
</template>

<script setup>
/** Creates a Delivery Challan directly from a Simple Lot Work Order using the same grid popup as Create Work Order. */
import Button from "primevue/button"
import Dialog from "primevue/dialog"
import Message from "primevue/message"
import { useToast } from "primevue/usetoast"
import { reactive, ref, watch } from "vue"

import { createWorkOrderDc, getWorkOrderDcPreview } from "../../../api/simpleCutting.js"
import LinkField from "../../../components/common/LinkField.vue"
import { getDefaultFromSupplier } from "../../../utils/supplierPreference.js"
import SimpleDeliverablesGrid from "./SimpleDeliverablesGrid.vue"
import { accessoryGrid, accessoryPayload, canSaveSimpleDc, pieceGrid, piecePayload, quantityGrid } from "./simpleCutting.js"
import "./simple.css"

const props = defineProps({ visible: { type: Boolean, default: false }, workOrder: { type: String, default: "" } })
const emit = defineEmits(["update:visible", "created"])

const toast = useToast()
const values = reactive({ fromLocation: "", supplier: "" })
const mode = ref("pieces")
const pieceSections = ref([])
const accessorySections = ref([])
const itemSections = ref([])
const loading = ref(false)
const accessoriesLoading = ref(false)
const saving = ref(false)
const error = ref("")
let primaryAttribute = ""
let colourAttribute = ""
let previewRequest = 0
let accessoryRequest = 0
let accessoryTimer = null

async function load() {
	if (!props.workOrder) return
	const request = ++previewRequest
	Object.assign(values, { fromLocation: "", supplier: "" })
	mode.value = "pieces"
	pieceSections.value = []
	accessorySections.value = []
	itemSections.value = []
	error.value = ""
	loading.value = true
	try {
		const preview = await getWorkOrderDcPreview(props.workOrder)
		if (request !== previewRequest) return
		values.fromLocation = getDefaultFromSupplier() || preview.default_from_location || ""
		values.supplier = preview.supplier || ""
		mode.value = preview.mode || "pieces"
		primaryAttribute = preview.primary_attribute || ""
		colourAttribute = preview.colour_attribute || ""
		if (mode.value === "pieces") {
			pieceSections.value = pieceGrid(preview.pieces || [], primaryAttribute, colourAttribute)
			accessorySections.value = accessoryGrid(preview.accessories || [], primaryAttribute, [], colourAttribute)
		} else {
			itemSections.value = quantityGrid(preview.items || [], primaryAttribute, false, colourAttribute ? [colourAttribute] : [])
		}
	} catch (reason) {
		if (request === previewRequest) error.value = reason?.message || "Unable to load deliverables for this Work Order."
	} finally {
		if (request === previewRequest) loading.value = false
	}
}

async function save() {
	saving.value = true
	error.value = ""
	try {
		const payload = mode.value === "pieces"
			? { pieces: piecePayload(pieceSections.value), accessories: accessoryPayload(accessorySections.value) }
			: { items: accessoryPayload(itemSections.value) }
		const result = await createWorkOrderDc(props.workOrder, values.fromLocation, payload)
		toast.add({ severity: "success", summary: "Draft Delivery Challan created", detail: `${result.delivery_challan} · ${props.workOrder}`, life: 6000 })
		emit("update:visible", false)
		emit("created", result)
	} catch (reason) {
		error.value = reason?.message || "Unable to create the Delivery Challan."
	} finally {
		saving.value = false
	}
}

function refreshAccessories() {
	if (mode.value !== "pieces" || !accessorySections.value.length) return
	clearTimeout(accessoryTimer)
	const pieces = piecePayload(pieceSections.value)
	if (!pieces.some((row) => row.qty > 0)) return
	accessoriesLoading.value = true
	accessoryTimer = setTimeout(async () => {
		const request = ++accessoryRequest
		try {
			const preview = await getWorkOrderDcPreview(props.workOrder, pieces)
			if (request === accessoryRequest) accessorySections.value = accessoryGrid(preview.accessories || [], primaryAttribute, accessorySections.value, colourAttribute)
		} catch (reason) {
			if (request === accessoryRequest) error.value = reason?.message || "Unable to work out the accessories."
		} finally {
			if (request === accessoryRequest) accessoriesLoading.value = false
		}
	}, 400)
}

watch(() => piecePayload(pieceSections.value).map((row) => row.qty).join(), (now, before) => {
	if (props.visible && before) refreshAccessories()
})
</script>

<style scoped>
.simple-process-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px 16px; align-items: end; }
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
