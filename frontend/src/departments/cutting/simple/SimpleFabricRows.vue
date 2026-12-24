<template>
	<div class="simple-fabric">
		<div class="simple-fabric__head">
			<span class="simple-fabric__label">Fabric used (optional)</span>
			<Button label="Add fabric" icon="pi pi-plus" size="small" severity="secondary" outlined @click="add" />
		</div>
		<div v-for="(row, index) in modelValue" :key="index" class="simple-fabric__row" :class="{ 'simple-fabric__row--secondary': Boolean(matchedRule(row)) }">
			<label class="simple-field"><span>Cloth</span>
				<select class="erp-native-select" :value="row.cloth_type" @change="update(index, { cloth_type: $event.target.value, dia: '', secondary_quantities: [] })">
					<option value="" /><option v-for="cloth in choices(row).cloths" :key="cloth" :value="cloth">{{ cloth }}</option>
				</select>
			</label>
			<label class="simple-field"><span>Colour</span>
				<select class="erp-native-select" :value="row.colour" @change="update(index, { colour: $event.target.value, dia: '', secondary_quantities: [] })">
					<option value="" /><option v-for="colour in choices(row).colours" :key="colour" :value="colour">{{ colour }}</option>
				</select>
			</label>
			<label class="simple-field"><span>Dia</span>
				<select class="erp-native-select" :value="row.dia" @change="update(index, { dia: $event.target.value, secondary_quantities: [] })">
					<option value="" /><option v-for="dia in choices(row).dias" :key="dia" :value="dia">{{ dia }}</option>
				</select>
			</label>
			<label class="simple-field"><span>Used kg</span>
				<InputNumber :model-value="row.used_weight" :min="0" :max-fraction-digits="3" input-class="simple-number-input" aria-label="Used kg" @update:model-value="update(index, { used_weight: $event })" />
			</label>
			<div v-if="matchedRule(row)" class="simple-field">
				<span>{{ secondaryQtyLabel(matchedRule(row).mandatory) }}</span>
				<SecondaryQtyInputs
					:cell="row"
					:item-rule="matchedRule(row)"
					:label="`Secondary quantity for ${row.cloth_type || 'fabric'}`"
					@update="updateSecondary(index, $event)"
				/>
			</div>
			<Button icon="pi pi-trash" severity="secondary" text aria-label="Remove fabric row" @click="remove(index)" />
		</div>
	</div>
</template>

<script setup>
import Button from "primevue/button"
import InputNumber from "primevue/inputnumber"

import SecondaryQtyInputs from "../../../components/stock/SecondaryQtyInputs.vue"
import { secondaryQtyLabel, setSecondaryEntries } from "../../../engine/stock/secondaryQuantities.js"
import { fabricChoices, hasManagedSecondaryUom } from "./simpleCutting.js"

const props = defineProps({
	/** Rows `{ cloth_type, colour, dia, used_weight, secondary_quantities }`. */
	modelValue: { type: Array, default: () => [] },
	/** The chosen Work Order's `fabric_options`. */
	options: { type: Array, default: () => [] },
	defaultColour: { type: String, default: "" },
})
const emit = defineEmits(["update:modelValue"])

const choices = (row) => fabricChoices(props.options, row)

function matchedRule(row) {
	const candidates = (props.options || []).filter(
		(option) =>
			(!row.cloth_type || option.cloth_type === row.cloth_type)
			&& (!row.colour || option.colour === row.colour)
			&& (!row.dia || option.dia === row.dia),
	)
	const match = candidates.find((option) => hasManagedSecondaryUom(option))
	return match ? match.secondary_uoms : null
}

function add() {
	const cloths = fabricChoices(props.options).cloths
	const draft = {
		cloth_type: cloths.length === 1 ? cloths[0] : "",
		colour: props.defaultColour || "",
		dia: "",
		used_weight: null,
		secondary_quantities: [],
	}
	const available = fabricChoices(props.options, draft)
	if (!draft.colour || !available.colours.includes(draft.colour)) {
		draft.colour = available.colours.length === 1 ? available.colours[0] : ""
	}
	const withColour = fabricChoices(props.options, draft)
	if (withColour.dias.length === 1) draft.dia = withColour.dias[0]
	emit("update:modelValue", [...props.modelValue, draft])
}

function update(index, values) {
	emit("update:modelValue", props.modelValue.map((row, rowIndex) => (rowIndex === index ? { ...row, ...values } : row)))
}

function updateSecondary(index, entries) {
	const next = { ...(props.modelValue[index] || {}) }
	setSecondaryEntries(next, entries)
	update(index, { secondary_quantities: next.secondary_quantities, secondary_uom: next.secondary_uom, secondary_qty: next.secondary_qty })
}

function remove(index) {
	emit("update:modelValue", props.modelValue.filter((_, rowIndex) => rowIndex !== index))
}
</script>

<style scoped>
.simple-fabric { display: grid; gap: 8px; }
.simple-fabric__head { display: flex; align-items: center; justify-content: space-between; }
.simple-fabric__label { color: var(--erp-text-muted); font-size: var(--erp-font-size-min); font-weight: 700; letter-spacing: .04em; text-transform: uppercase; }
.simple-fabric__row { display: grid; grid-template-columns: 2fr 1.4fr 1fr 1fr auto; align-items: end; gap: 8px; }
.simple-fabric__row--secondary { grid-template-columns: 1.8fr 1.2fr 0.9fr 0.9fr 1.2fr auto; }
.simple-fabric__row :deep(.p-inputnumber) { width: 100%; }
@media (max-width: 640px) { .simple-fabric__row { grid-template-columns: 1fr 1fr; } }
</style>
