<template>
	<Dialog
		:visible="visible"
		modal
		class="erp-dialog--lg"
		:dismissable-mask="false"
		:closable="!saving"
		@update:visible="emit('update:visible', $event)"
	>
		<template #header>
			<div class="simple-dialog-title">
				<strong>Reduce Stock</strong>
				<code v-if="warehouse">{{ warehouse }}</code>
			</div>
		</template>

		<div class="simple-dialog-form">
			<div class="reduce-stock-context">
				<div class="reduce-stock-context__row">
					<span class="reduce-stock-label">Location</span>
					<strong>{{ supplier ? `${supplier} (${warehouse})` : warehouse }}</strong>
				</div>
				<div class="reduce-stock-context__row">
					<span class="reduce-stock-label">Selected Lots ({{ lots.length }})</span>
					<div class="reduce-stock-lots">
						<span v-for="lot in lots" :key="lot" class="reduce-stock-lot-chip">{{ lot }}</span>
					</div>
				</div>
			</div>

			<p v-if="loading" class="erp-help-text">Loading available items in the selected lots…</p>
			<div v-else-if="!items.length && !error" class="erp-empty-state">
				<i class="pi pi-inbox" aria-hidden="true" />
				<strong>No positive stock in selected lots</strong>
				<span>None of the selected lots hold positive stock at {{ warehouse }}.</span>
			</div>
			<template v-else-if="items.length">
				<label class="simple-field">
					<span class="required">Item</span>
					<Select
						v-model="selectedItem"
						:options="items"
						option-label="item"
						option-value="item"
						filter
						filter-placeholder="Search item or colour…"
						placeholder="Select item to reduce to zero"
						aria-label="Item"
						fluid
					>
						<template #option="{ option }">
							<div class="reduce-item-option">
								<strong>{{ option.item }}</strong>
								<small>{{ formatNumber(option.total_qty, 3) }} {{ option.uom }}<template v-if="option.secondary_total_display"> · {{ option.secondary_total_display }}</template> · {{ option.lot_count }} {{ option.lot_count === 1 ? "lot" : "lots" }}</small>
							</div>
						</template>
					</Select>
				</label>

				<template v-if="selectedItem">
					<div class="reduce-stock-total">
						<span>Total qty to reduce to zero</span>
						<strong>{{ formatNumber(preview.totalQty, 3) }} {{ preview.uom }}</strong>
						<strong v-if="preview.secondaryTotalDisplay">({{ preview.secondaryTotalDisplay }})</strong>
						<small>across {{ preview.lots.length }} of {{ lots.length }} selected {{ lots.length === 1 ? "lot" : "lots" }}</small>
					</div>

					<div v-if="preview.rows.length" class="erp-table-wrap">
						<table class="erp-data-table simple-table">
							<thead>
								<tr>
									<th>Lot</th>
									<th>Received Type</th>
									<th class="erp-number">Current Stock</th>
									<th class="erp-number">Reduce Qty</th>
									<th class="erp-number">New Stock</th>
									<th v-if="preview.secondaryUoms" class="erp-number">Current Secondary</th>
									<th v-if="preview.secondaryUoms" class="erp-number">{{ secondaryHeading }}</th>
								</tr>
							</thead>
							<tbody>
								<tr v-for="(row, index) in preview.rows" :key="`${row.lot}-${row.received_type || ''}-${index}`">
									<td>{{ row.lot }}</td>
									<td>{{ row.received_type || "—" }}</td>
									<td class="erp-number">{{ formatNumber(row.qty, 3) }} {{ row.uom }}</td>
									<td class="erp-number reduce-qty-cell">-{{ formatNumber(row.qty, 3) }}</td>
									<td class="erp-number">0.000</td>
									<td v-if="preview.secondaryUoms" class="erp-number">{{ row.secondary_balance_display || "—" }}</td>
									<td v-if="preview.secondaryUoms" class="erp-number reduce-secondary-cell">
										<SecondaryQtyInputs
											v-if="hasManagedSecondaryUom(row)"
											:cell="row"
											:item-rule="row.secondary_uoms"
											:require-mandatory="Number(row.qty) > 0"
											:label="`Reduce secondary quantity for ${row.lot}`"
											@update="setSecondaryEntries(row, $event)"
										/>
										<span v-else>—</span>
									</td>
								</tr>
							</tbody>
						</table>
					</div>

					<label class="simple-field">
						<span>Remarks</span>
						<InputText v-model="comments" placeholder="Optional remarks (e.g. fabric taken by sales)" aria-label="Remarks" />
					</label>
				</template>
			</template>

			<Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
		</div>

		<template #footer>
			<Button label="Cancel" severity="secondary" text :disabled="saving" @click="emit('update:visible', false)" />
			<Button label="Save" icon="pi pi-check" severity="danger" :loading="saving" :disabled="loading || !selectedItem || !preview.rows.length" @click="save" />
		</template>
	</Dialog>
</template>

<script setup>
import Button from "primevue/button"
import Dialog from "primevue/dialog"
import InputText from "primevue/inputtext"
import Message from "primevue/message"
import Select from "primevue/select"
import { useToast } from "primevue/usetoast"
import { computed, ref, watch } from "vue"

import { getReducibleItems, reduceLotStock } from "../../../api/simpleCutting.js"
import SecondaryQtyInputs from "../../../components/stock/SecondaryQtyInputs.vue"
import { hasRequiredSecondaryQuantity, secondaryEntries, secondaryQtyLabel, setSecondaryEntries } from "../../../engine/stock/secondaryQuantities.js"
import { formatNumber, hasManagedSecondaryUom, reduceStockPreview } from "./simpleCutting.js"
import "./simple.css"

const props = defineProps({
	visible: { type: Boolean, default: false },
	supplier: { type: String, default: "" },
	warehouse: { type: String, default: "" },
	lots: { type: Array, default: () => [] },
})
const emit = defineEmits(["update:visible", "saved"])

const toast = useToast()
const loading = ref(false)
const saving = ref(false)
const error = ref("")
const items = ref([])
const rows = ref([])
const selectedItem = ref("")
const comments = ref("")
let loadSequence = 0

const preview = computed(() => reduceStockPreview(rows.value, selectedItem.value))
const secondaryHeading = computed(() => secondaryQtyLabel(preview.value.secondaryUoms?.mandatory || []))

async function loadItems() {
	const sequence = ++loadSequence
	items.value = []
	rows.value = []
	selectedItem.value = ""
	comments.value = ""
	error.value = ""
	if (!props.warehouse || !props.lots?.length) return
	loading.value = true
	try {
		const result = await getReducibleItems(props.warehouse, props.lots)
		if (sequence !== loadSequence) return
		items.value = result?.items || []
		rows.value = (result?.rows || []).map((row) => {
			const next = { ...row }
			if (hasManagedSecondaryUom(next)) {
				setSecondaryEntries(next, next.secondary_balances || [])
			}
			return next
		})
		if (items.value.length === 1) selectedItem.value = items.value[0].item
	} catch (reason) {
		if (sequence === loadSequence) error.value = reason?.message || "Unable to load items for the selected lots."
	} finally {
		if (sequence === loadSequence) loading.value = false
	}
}

async function save() {
	if (!selectedItem.value || !preview.value.rows.length || saving.value) return
	const missingSecondary = preview.value.rows.find(
		(row) => Number(row.qty) > 0 && hasManagedSecondaryUom(row) && !hasRequiredSecondaryQuantity(row, row.secondary_uoms),
	)
	if (missingSecondary) {
		error.value = `Enter Secondary Qty (${missingSecondary.secondary_uoms.mandatory.join(" / ")}) for ${missingSecondary.lot}.`
		return
	}
	saving.value = true
	error.value = ""
	try {
		const secondaryOverrides = preview.value.secondaryUoms
			? preview.value.rows.map((row) => ({
				lot: row.lot || "",
				received_type: row.received_type || "",
				secondary_quantities: secondaryEntries(row, row.secondary_uoms),
			}))
			: null
		const result = await reduceLotStock(
			props.warehouse,
			props.lots,
			selectedItem.value,
			props.supplier,
			comments.value,
			secondaryOverrides,
		)
		toast.add({
			severity: "success",
			summary: `Stock reduced · ${result.stock_update}`,
			detail: `Reduced ${formatNumber(result.total_qty, 3)} ${result.uom} of ${result.item} to 0 across ${result.lots.length} ${result.lots.length === 1 ? "lot" : "lots"}.`,
			life: 6000,
		})
		emit("saved", result)
		emit("update:visible", false)
	} catch (reason) {
		error.value = reason?.message || "Unable to reduce stock."
	} finally {
		saving.value = false
	}
}

watch(() => props.visible, (visible) => {
	if (visible) loadItems()
})
</script>

<style scoped>
.reduce-stock-context {
	display: grid;
	gap: 8px;
	padding: 10px 12px;
	background: var(--erp-surface-soft);
	border: 1px solid var(--erp-border);
	border-radius: var(--erp-control-radius);
}

.reduce-stock-context__row {
	display: grid;
	gap: 4px;
}

.reduce-stock-label {
	color: var(--erp-text-muted);
	font-size: var(--erp-font-size-min);
	font-weight: 700;
	text-transform: uppercase;
	letter-spacing: 0.04em;
}

.reduce-stock-lots {
	display: flex;
	flex-wrap: wrap;
	gap: 6px;
}

.reduce-stock-lot-chip {
	display: inline-flex;
	align-items: center;
	padding: 2px 8px;
	background: var(--erp-surface);
	border: 1px solid var(--erp-border);
	border-radius: var(--erp-pill-radius);
	font-size: var(--erp-font-size-caption);
	font-weight: 600;
}

.reduce-item-option {
	display: flex;
	flex-direction: column;
	gap: 2px;
}

.reduce-item-option small {
	color: var(--erp-text-muted);
}

.reduce-stock-total {
	display: flex;
	flex-wrap: wrap;
	align-items: baseline;
	gap: 8px;
	padding: 10px 12px;
	background: color-mix(in srgb, var(--erp-danger) 8%, var(--erp-surface));
	border: 1px solid color-mix(in srgb, var(--erp-danger) 30%, var(--erp-border));
	border-radius: var(--erp-control-radius);
}

.reduce-stock-total strong {
	color: var(--erp-danger);
	font-size: 16px;
}

.reduce-stock-total small {
	color: var(--erp-text-muted);
}

.reduce-qty-cell {
	color: var(--erp-danger);
	font-weight: 700;
}

.reduce-secondary-cell {
	min-width: 140px;
}
</style>
