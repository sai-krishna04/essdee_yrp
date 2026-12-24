<template>
	<Dialog :visible="visible" modal class="erp-dialog--lg simple-entry-dialog" :dismissable-mask="false" @update:visible="emit('update:visible', $event)">
		<template #header><div class="simple-dialog-title"><strong>New Entry</strong><code>{{ lot.lot }}</code></div></template>
		<form class="simple-dialog-form" @submit.prevent="save">
			<div class="simple-field-grid">
				<label class="simple-field"><span class="required">Work Order</span>
					<select v-model="workOrder" class="erp-native-select"><option v-for="row in openWorkOrders" :key="row.name" :value="row.name">{{ row.name }}</option></select>
				</label>
				<label class="simple-field"><span class="required">Cutter</span>
					<select v-model="cutter" class="erp-native-select">
						<option value="" />
						<option v-for="option in availableCutters" :key="option.name" :value="option.name">{{ option.label }}</option>
					</select>
				</label>
				<label class="simple-field"><span class="required">Colour</span>
					<select v-model="colour" class="erp-native-select"><option v-for="name in lot.colours || []" :key="name" :value="name">{{ name }}</option></select>
				</label>
				<DateField v-model="processedDate" label="Processed Date" required />
			</div>

			<div class="simple-entry-sizes__head">
				<span class="simple-field-label required">Size(s) &amp; Qty</span>
				<SelectButton v-model="uom" :options="ENTRY_UOMS" :allow-empty="false" aria-label="Quantity unit" />
			</div>
			<div class="simple-entry-sizes">
				<label v-for="size in lot.sizes || []" :key="size" class="simple-entry-size" :class="{ 'simple-entry-size--filled': Number(quantities[size]) > 0 }">
					<strong>{{ size }}</strong>
					<InputNumber v-model="quantities[size]" :min="0" :use-grouping="false" placeholder="0" input-class="simple-number-input" :aria-label="`${size} quantity`" />
					<div v-if="pieceSecondaryRule" class="simple-entry-size__secondary" @click.stop>
						<SecondaryQtyInputs
							:cell="sizeSecondaryCell(size)"
							:item-rule="pieceSecondaryRule"
							:require-mandatory="Number(quantities[size]) > 0"
							:label="`${size} secondary quantity`"
							@update="updateSizeSecondary(size, $event)"
						/>
					</div>
					<small v-if="uom === 'Dozen' && Number(quantities[size]) > 0">{{ quantities[size] }} dz = <b>{{ toPieces(quantities[size], uom) }} pcs</b></small>
					<small>bal {{ formatNumber(balance[size] ?? 0) }} pcs</small>
				</label>
			</div>
			<div class="simple-entry-totals">
				<span>Total <b>{{ formatNumber(totals.pieces) }}</b> pcs</span>
				<span>Bundles <b>{{ totals.bundles }}</b> (size × panel)</span>
				<span>GRN panel pcs <b>{{ formatNumber(totals.panelPieces) }}</b></span>
			</div>

			<div class="simple-field">
				<span class="required">Panels</span>
				<div class="simple-entry-panels">
					<label v-for="row in lot.panels || []" :key="row.panel" class="simple-entry-panel" :class="{ 'simple-entry-panel--on': panels.includes(row.panel) }">
						<Checkbox v-model="panels" :value="row.panel" />{{ row.panel }}<small v-if="Number(row.quantity) > 1">×{{ row.quantity }}</small>
					</label>
				</div>
			</div>

			<div class="simple-field-grid">
				<SimpleColourField v-model="majorColour" label="Major Colour" :field="fields.major_colour" fixed-hint="Fixed by the ticked panels." pick-hint="Major panel is not ticked: pick the major colour." />
				<SimpleColourField v-if="fields.set_colour" v-model="setColour" label="Set Colour" :field="fields.set_colour" fixed-hint="Fixed by the ticked panels." pick-hint="Pick the set colour." />
			</div>

			<SimpleFabricRows v-model="fabric" :options="fabricOptions" :default-colour="colour" />
			<Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
		</form>
		<template #footer>
			<Button label="Cancel" severity="secondary" text :disabled="saving" @click="emit('update:visible', false)" />
			<Button label="Save" icon="pi pi-check" :loading="saving" @click="save" />
		</template>
	</Dialog>
</template>

<script setup>
import Button from "primevue/button"
import Checkbox from "primevue/checkbox"
import Dialog from "primevue/dialog"
import InputNumber from "primevue/inputnumber"
import Message from "primevue/message"
import SelectButton from "primevue/selectbutton"
import { computed, reactive, ref, watch } from "vue"

import { createSimpleEntry, getEntryFields } from "../../../api/simpleCutting.js"
import DateField from "../../../components/common/DateField.vue"
import SecondaryQtyInputs from "../../../components/stock/SecondaryQtyInputs.vue"
import { todayIso } from "../../../components/reports/reportUtils.js"
import { hasRequiredSecondaryQuantity, setSecondaryEntries } from "../../../engine/stock/secondaryQuantities.js"
import SimpleColourField from "./SimpleColourField.vue"
import SimpleFabricRows from "./SimpleFabricRows.vue"
import { ENTRY_UOMS, balanceToCut, defaultEntryWorkOrder, defaultPanels, entrySizes, entryTotals, formatNumber, hasManagedSecondaryUom, toPieces } from "./simpleCutting.js"

const props = defineProps({
	visible: { type: Boolean, default: false },
	lot: { type: Object, required: true },
})
const emit = defineEmits(["update:visible", "saved"])

const workOrder = ref("")
const cutter = ref("")
const colour = ref("")
const processedDate = ref(todayIso())
const uom = ref("Piece")
const quantities = reactive({})
const sizeSecondary = reactive({})
const panels = ref([])
const majorColour = ref("")
const setColour = ref("")
const fields = ref({ major_colour: null, set_colour: null })
const fabric = ref([])
const error = ref("")
const saving = ref(false)
let fieldsRequest = 0

const openWorkOrders = computed(() => (props.lot.work_orders || []).filter((row) => (row.open_status || "Open") === "Open"))
const availableCutters = computed(() => {
	const raw = props.lot.cutters_by_work_order?.[workOrder.value] ?? props.lot.cutters ?? []
	return raw.map((entry) => {
		if (typeof entry === "string") return { name: entry, label: entry }
		const detail = [entry.branch, entry.department, entry.designation].filter(Boolean).join(" · ")
		return { name: entry.name, label: detail ? `${entry.name} (${detail})` : entry.name }
	})
})
const balance = computed(() => balanceToCut(props.lot.order).find((row) => row.colour === colour.value)?.values || {})
const totals = computed(() => entryTotals(quantities, uom.value, props.lot.panels, panels.value))
const fabricOptions = computed(() => props.lot.fabric_options?.[workOrder.value] || [])
const pieceSecondaryRule = computed(() => {
	const rule = props.lot.piece_secondary_uoms?.[workOrder.value] || null
	return hasManagedSecondaryUom({ secondary_uoms: rule }) ? rule : null
})

function sizeSecondaryCell(size) {
	if (!sizeSecondary[size]) {
		sizeSecondary[size] = { secondary_quantities: [], secondary_uom: "", secondary_qty: 0 }
	}
	return sizeSecondary[size]
}

function updateSizeSecondary(size, entries) {
	const cell = sizeSecondaryCell(size)
	setSecondaryEntries(cell, entries)
}

function reset() {
	workOrder.value = defaultEntryWorkOrder(props.lot.work_orders)
	cutter.value = ""
	colour.value = props.lot.colours?.[0] || ""
	processedDate.value = todayIso()
	uom.value = "Piece"
	for (const key of Object.keys(quantities)) delete quantities[key]
	for (const key of Object.keys(sizeSecondary)) delete sizeSecondary[key]
	panels.value = defaultPanels(props.lot.panels)
	fabric.value = []
	error.value = ""
}

async function loadFields() {
	if (!props.visible || !workOrder.value || !colour.value || !panels.value.length) return
	const request = ++fieldsRequest
	try {
		const result = await getEntryFields(props.lot.lot, workOrder.value, panels.value, colour.value)
		if (request !== fieldsRequest) return
		fields.value = { major_colour: result?.major_colour || null, set_colour: result?.set_colour || null }
		majorColour.value = result?.major_colour?.fixed || ""
		setColour.value = result?.set_colour?.fixed || ""
	} catch (reason) {
		if (request === fieldsRequest) error.value = reason?.message || "Unable to load colour fields."
	}
}

function validationError() {
	if (!workOrder.value || !cutter.value || !colour.value || !processedDate.value) return "Work Order, Cutter, Colour and Processed Date are required."
	if (!entrySizes(props.lot.sizes, quantities).length) return "Enter a quantity for at least one size."
	if (pieceSecondaryRule.value) {
		const missingSize = (props.lot.sizes || []).find(
			(size) => Number(quantities[size]) > 0 && !hasRequiredSecondaryQuantity(sizeSecondaryCell(size), pieceSecondaryRule.value),
		)
		if (missingSize) return `Enter ${pieceSecondaryRule.value.mandatory.join(" / ")} quantity for size ${missingSize}.`
	}
	if (!panels.value.length) return "Tick at least one panel."
	if (fields.value.major_colour && !majorColour.value) return "Major Colour is required."
	if (fields.value.set_colour && !setColour.value) return "Set Colour is required."
	if (fabric.value.some((row) => !row.cloth_type || !row.colour || !row.dia || !(Number(row.used_weight) > 0))) return "Complete every fabric row or remove it."
	return ""
}

async function save() {
	error.value = validationError()
	if (error.value || saving.value) return
	saving.value = true
	try {
		const payload = await createSimpleEntry({
			lot: props.lot.lot, work_order: workOrder.value, cutter: cutter.value, colour: colour.value,
			processed_date: processedDate.value,
			sizes: entrySizes(props.lot.sizes, quantities, sizeSecondary, pieceSecondaryRule.value), uom: uom.value, panels: panels.value,
			major_colour: majorColour.value || null, set_colour: setColour.value || null,
			fabric: fabric.value.length ? fabric.value : null,
		})
		emit("saved", payload, workOrder.value)
		emit("update:visible", false)
	} catch (reason) {
		error.value = reason?.message || "Unable to save the entry."
	} finally {
		saving.value = false
	}
}

watch(() => props.visible, (visible) => { if (visible) reset() }, { immediate: true })
watch([workOrder, colour, panels], loadFields)
watch(availableCutters, (options) => {
	if (cutter.value && !options.some((opt) => opt.name === cutter.value)) cutter.value = ""
})
</script>

<style scoped>
.simple-entry-sizes__head { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.simple-field-label { color: var(--erp-text-muted); font-size: var(--erp-font-size-min); font-weight: 700; letter-spacing: .04em; text-transform: uppercase; }
.simple-field-label.required::after { margin-left: 3px; color: var(--erp-danger); content: "*"; }
.simple-entry-sizes { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 10px; }
.simple-entry-size { display: grid; gap: 6px; padding: 10px; background: var(--erp-surface-soft); border: 1px solid var(--erp-border); border-radius: var(--erp-control-radius); }
.simple-entry-size--filled { background: var(--erp-accent-soft); border-color: var(--erp-accent-border); }
.simple-entry-size small { color: var(--erp-text-muted); font-size: var(--erp-font-size-min); }
.simple-entry-size small b { color: var(--erp-accent-ink); }
.simple-entry-size :deep(.p-inputnumber) { width: 100%; }
.simple-entry-size__secondary { margin-top: 2px; }
.simple-entry-totals { display: flex; flex-wrap: wrap; gap: 6px 18px; padding: 10px 12px; background: var(--erp-surface-muted); border-radius: var(--erp-control-radius); }
.simple-entry-panels { display: flex; flex-wrap: wrap; gap: 8px; }
.simple-entry-panel { display: inline-flex; align-items: center; gap: 8px; padding: 7px 12px; border: 1px solid var(--erp-border); border-radius: var(--erp-control-radius); cursor: pointer; }
.simple-entry-panel--on { color: var(--erp-success-text); background: var(--erp-success-soft); border-color: color-mix(in srgb, var(--erp-success) 40%, var(--erp-surface)); }
.simple-entry-panel small { color: var(--erp-text-muted); }
</style>
