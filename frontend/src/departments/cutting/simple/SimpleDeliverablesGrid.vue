<template>
	<div class="simple-grid-stack">
		<section v-for="section in sections" :key="section.item" class="simple-grid" :class="{ 'simple-grid--plain': !section.attributes.length }">
			<header class="simple-grid__header">
				<strong>{{ section.item }}</strong>
				<span v-if="section.uom">{{ section.uom }}</span>
			</header>
			<div class="erp-table-wrap">
				<table class="erp-data-table simple-grid__table">
					<thead>
						<tr>
							<th v-if="section.attributes.length">{{ section.attributes.join(" · ") }}</th>
							<th v-for="column in section.columns" :key="column" class="erp-number">{{ column }}</th>
						</tr>
					</thead>
					<tbody>
						<tr v-for="line in section.lines" :key="line.label">
							<th v-if="section.attributes.length" scope="row">{{ line.label }}</th>
							<td v-for="column in section.columns" :key="column" class="simple-grid__cell">
								<div v-if="line.cells[column]" class="simple-grid__entry">
									<span class="simple-grid__needed"><strong>{{ formatNumber(line.cells[column].required_qty) }}</strong> bal {{ section.uom || "Pcs" }}</span>
									<InputNumber v-model="line.cells[column].qty" :disabled="disabled" :min="0" :max-fraction-digits="3" :use-grouping="false" input-class="simple-grid__input" :aria-label="`Quantity of ${section.item} ${line.label} ${column}, ${line.cells[column].required_qty} balance`" />
									<div v-if="hasManagedSecondaryUom(line.cells[column])" class="simple-grid__secondary">
										<SecondaryQtyInputs
											:cell="line.cells[column]"
											:item-rule="line.cells[column].secondary_uoms"
											:disabled="disabled"
											:require-mandatory="Number(line.cells[column].qty) > 0"
											:label="`Secondary quantity for ${section.item} ${line.label} ${column}`"
											@update="setSecondaryEntries(line.cells[column], $event)"
										/>
									</div>
								</div>
								<span v-else class="simple-grid__empty">—</span>
							</td>
						</tr>
					</tbody>
				</table>
			</div>
		</section>
	</div>
</template>

<script setup>
/** Size-grid sections (from quantityGrid) with a quantity box per cell under its balance. */
import InputNumber from "primevue/inputnumber"
import SecondaryQtyInputs from "../../../components/stock/SecondaryQtyInputs.vue"
import { setSecondaryEntries } from "../../../engine/stock/secondaryQuantities.js"
import { formatNumber, hasManagedSecondaryUom } from "./simpleCutting.js"

defineProps({ sections: { type: Array, default: () => [] }, disabled: { type: Boolean, default: false } })
</script>

<style scoped>
.simple-grid-stack { display: grid; gap: var(--erp-space-3); }
.simple-grid { overflow: clip; background: var(--erp-surface); border: 1px solid var(--erp-border); border-radius: var(--erp-control-radius); }
.simple-grid__header { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 8px 12px; background: color-mix(in srgb, var(--erp-surface-soft) 76%, var(--erp-surface)); border-bottom: 1px solid var(--erp-border); }
.simple-grid__header strong { font-size: var(--erp-font-size-md); }
.simple-grid__header span { color: var(--erp-text-muted); font-size: var(--erp-font-size-min); font-weight: 700; }
.simple-grid__table :is(th, td) { padding: 8px 10px; white-space: nowrap; vertical-align: middle; }
.simple-grid__table thead th { text-align: center; }
.simple-grid__table thead th:first-child { text-align: left; }
.simple-grid__table tbody th { font-weight: 600; text-align: left; }
.simple-grid__cell { text-align: center; }
.simple-grid__entry { display: inline-grid; justify-items: center; gap: 4px; }
.simple-grid__needed { color: var(--erp-text-muted); font-size: var(--erp-font-size-min); }
.simple-grid__needed strong { color: var(--erp-text); }
.simple-grid__empty { color: var(--erp-text-muted); }
.simple-grid :deep(.simple-grid__input) { width: 80px; text-align: center; }
.simple-grid__secondary { width: 120px; }
.simple-grid__secondary :deep(.p-inputnumber-input) { width: 100%; text-align: center; }
.simple-grid--plain .simple-grid__table thead th,
.simple-grid--plain .simple-grid__cell { text-align: left; }
.simple-grid--plain .simple-grid__entry { justify-items: start; }
.simple-grid--plain :deep(.simple-grid__input) { text-align: left; }
</style>
