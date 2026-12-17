<template>
	<div class="compacting-matrix-stack">
		<section v-for="section in sections" :key="section.item" class="compacting-matrix">
			<header class="compacting-matrix__header">
				<strong>{{ section.item }}</strong>
				<span>{{ section.rows.length }} {{ section.rows.length === 1 ? "combination" : "combinations" }}</span>
			</header>
			<div class="erp-table-wrap">
				<table class="erp-data-table compacting-matrix__table">
					<thead>
						<tr>
							<th v-for="attribute in section.attributes" :key="attribute">{{ attribute }}</th>
							<th class="erp-number">Required</th>
							<th class="erp-number">DC Quantity</th>
						</tr>
					</thead>
					<tbody>
						<tr v-for="row in section.rows" :key="`${row.item_variant}|${row.set_combination}`">
							<td v-for="attribute in section.attributes" :key="attribute">{{ row.attributes?.[attribute] || "—" }}</td>
							<td class="erp-number"><strong>{{ row.required_qty }}</strong> {{ row.uom }}</td>
							<td class="erp-number"><InputNumber v-model="row.qty" :min="0" :max-fraction-digits="3" :use-grouping="false" input-class="simple-number-input" :aria-label="`DC quantity of ${row.item_variant}`" /></td>
						</tr>
					</tbody>
				</table>
			</div>
		</section>
	</div>
</template>

<script setup>
/** The lot's cloth laid out like the Work Order's Deliverables, with a DC quantity box per row. */
import InputNumber from "primevue/inputnumber"
import { computed } from "vue"

import { deliverableSections } from "./compacting.js"

const props = defineProps({ rows: { type: Array, default: () => [] } })
const sections = computed(() => deliverableSections(props.rows))
</script>

<style scoped>
.compacting-matrix-stack { display: grid; min-width: 0; gap: var(--erp-space-3); }
.compacting-matrix { overflow: clip; min-width: 0; background: var(--erp-surface); border: 1px solid var(--erp-border); border-radius: var(--erp-control-radius); }
.compacting-matrix__header { display: flex; min-height: 42px; align-items: center; justify-content: space-between; gap: 12px; padding: 7px 10px; background: color-mix(in srgb, var(--erp-surface-soft) 76%, var(--erp-surface)); border-bottom: 1px solid var(--erp-border); }
.compacting-matrix__header strong { color: var(--erp-text); font-size: var(--erp-font-size-md); font-weight: 700; }
.compacting-matrix__header span { padding: 3px 7px; color: var(--erp-text-muted); font-size: var(--erp-font-size-min); font-weight: 700; background: var(--erp-surface); border: 1px solid var(--erp-border); border-radius: var(--erp-pill-radius); }
.compacting-matrix__table :is(th, td) { padding-top: 7px; padding-bottom: 7px; white-space: nowrap; }
</style>
