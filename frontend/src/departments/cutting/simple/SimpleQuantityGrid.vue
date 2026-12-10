<template>
	<div class="erp-table-wrap">
		<table class="erp-data-table simple-table simple-grid">
			<thead>
				<tr><th>Colour</th><th v-for="size in sizes" :key="size" class="erp-number">{{ size }}</th><th v-if="showCut" class="erp-number">Total</th></tr>
			</thead>
			<tbody>
				<tr v-for="row in rows" :key="row.colour">
					<th scope="row">{{ row.colour }}</th>
					<td v-for="size in sizes" :key="size" class="erp-number">
						<template v-if="showCut">{{ formatNumber(row.values?.[size]?.qty ?? 0) }}<small class="simple-sub">cut {{ formatNumber(row.values?.[size]?.cut_qty ?? 0) }}</small></template>
						<template v-else>{{ formatNumber(row.values?.[size] ?? 0) }}</template>
					</td>
					<td v-if="showCut" class="erp-number"><strong>{{ formatNumber(row.total) }}</strong><small class="simple-sub">cut {{ formatNumber(row.cut_total) }}</small></td>
				</tr>
			</tbody>
			<tfoot v-if="showCut && totals">
				<tr>
					<th scope="row">Total</th>
					<td v-for="size in sizes" :key="size" class="erp-number"><strong>{{ formatNumber(totals[size]?.qty ?? 0) }}</strong><small class="simple-sub">cut {{ formatNumber(totals[size]?.cut_qty ?? 0) }}</small></td>
					<td class="erp-number"><strong>{{ formatNumber(grandTotal) }}</strong></td>
				</tr>
			</tfoot>
		</table>
	</div>
</template>

<script setup>
import { computed } from "vue"

import { formatNumber } from "./simpleCutting.js"

const props = defineProps({
	sizes: { type: Array, default: () => [] },
	/** Order rows `{ colour, values: { size: { qty, cut_qty } }, total, cut_total }`, or balance rows `{ colour, values: { size: number } }`. */
	rows: { type: Array, default: () => [] },
	totals: { type: Object, default: null },
	showCut: { type: Boolean, default: false },
})

const grandTotal = computed(() => props.rows.reduce((total, row) => total + Number(row.total || 0), 0))
</script>

<style scoped>
.simple-grid tbody th, .simple-grid tfoot th { text-align: left; font-weight: 700; }
.simple-grid tfoot :is(th, td) { background: var(--erp-surface-soft); }
</style>
