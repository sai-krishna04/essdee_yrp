<template>
	<div class="simple-summary">
		<div v-if="permissions.can_transfer || closableWorkOrders.length" class="simple-actions">
			<Button v-if="permissions.can_transfer" label="Make Lot Transfer" icon="pi pi-arrow-right-arrow-left" severity="secondary" outlined @click="emit('transfer')" />
			<Button v-for="row in closableWorkOrders" :key="row.name" :label="`Close Cutting · ${shortName(row.name)}`" icon="pi pi-check-square" @click="emit('close', row.name)" />
		</div>

		<section class="simple-summary__card erp-card">
			<header><h2>Lot Summary</h2></header>
			<div class="simple-summary__groups">
				<WorkOrderItemMatrix v-for="group in groups" :key="group.key" :groups="[group]" mode="summary" :stages="group.stages" :fraction-digits="group.fraction_digits" />
				<div v-if="!groups.length" class="erp-empty-state"><i class="pi pi-inbox" aria-hidden="true" /><strong>No summary yet</strong><span>Planned and delivered quantities appear once the Work Order has them.</span></div>
			</div>
		</section>

		<section class="simple-summary__transfers">
			<div class="simple-section-head"><h2>Lot Transfers from this lot</h2><span>Submitted SD YRP Lot Transfer rows with From Lot = {{ lot.lot }}</span></div>
			<div v-if="!transfers.length" class="erp-empty-state"><i class="pi pi-arrow-right-arrow-left" aria-hidden="true" /><strong>No Lot Transfers</strong><span>Leftover fabric moved to another lot shows here.</span></div>
			<div v-else class="erp-table-wrap">
				<table class="erp-data-table simple-table">
					<thead><tr><th>Date</th><th>Lot Transfer</th><th>To Lot</th><th>Item</th><th class="erp-number">Qty</th><th v-if="hasTransferSecondary" class="erp-number">Secondary Qty</th></tr></thead>
					<tbody>
						<tr v-for="(row, index) in transfers" :key="`${row.name}-${index}`">
							<td>{{ formatDisplayDate(row.posting_date) }}</td>
							<td><DocumentLink doctype="SD YRP Lot Transfer" :name="row.name" /></td>
							<td>{{ row.to_lot }}</td>
							<td>{{ row.item }}</td>
							<td class="erp-number">{{ formatNumber(row.qty, 2) }} {{ row.uom }}</td>
							<td v-if="hasTransferSecondary" class="erp-number">{{ row.secondary_qty_display || "—" }}</td>
						</tr>
					</tbody>
				</table>
			</div>
		</section>
	</div>
</template>

<script setup>
import Button from "primevue/button"
import { computed } from "vue"

import DocumentLink from "../../../components/common/DocumentLink.vue"
import { formatDisplayDate } from "../../../utils/dateFormat.js"
import WorkOrderItemMatrix from "../../fabric-store/WorkOrderItemMatrix.vue"
import { formatNumber, summaryMatrixGroups } from "./simpleCutting.js"

const props = defineProps({ lot: { type: Object, required: true } })
const emit = defineEmits(["transfer", "close"])

const permissions = computed(() => props.lot.permissions || {})
const groups = computed(() => summaryMatrixGroups(props.lot.summary, props.lot.lot))
const transfers = computed(() => props.lot.lot_transfers || [])
const hasTransferSecondary = computed(() => transfers.value.some((row) => Boolean(row.secondary_qty_display)))
const closableWorkOrders = computed(() => (permissions.value.can_close ? (props.lot.work_orders || []).filter((row) => (row.open_status || "Open") === "Open") : []))
const shortName = (name) => String(name).split("-").pop()
</script>

<style scoped>
.simple-summary { display: grid; gap: var(--erp-space-3); }
.simple-summary__card { overflow: clip; }
.simple-summary__card > header { padding: 11px 13px; background: color-mix(in srgb, var(--erp-surface-soft) 78%, var(--erp-surface)); border-bottom: 1px solid var(--erp-border); border-left: 3px solid color-mix(in srgb, var(--erp-accent) 68%, var(--erp-surface)); }
.simple-summary__card h2 { margin: 0; font-size: 14px; }
.simple-summary__groups { display: grid; gap: var(--erp-space-3); padding: var(--erp-space-3); }
.simple-summary__transfers { display: grid; gap: 10px; }
</style>
