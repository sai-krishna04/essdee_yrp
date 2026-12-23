<template>
	<Dialog
		:visible="visible"
		modal
		header="Create FG Stock"
		class="erp-dialog--lg"
		:dismissable-mask="false"
		@update:visible="emit('update:visible', $event)"
		@show="initDraft"
	>
		<div class="fg-stock-dialog">
			<p class="fg-stock-dialog__hint">
				Save the required details and quantities below. An <strong>SD YRP FG Stock Entry</strong> will be created automatically when this Goods Received Note is submitted.
			</p>

			<div class="fg-stock-dialog__fields">
				<LinkField v-model="draft.warehouse" label="Warehouse *" doctype="Warehouse" required :show-open-button="false" :disabled="saving" />
				<DateField v-model="draft.posting_date" label="Posting Date" required :disabled="saving" />
				<TimeField v-model="draft.posting_time" label="Posting Time" required :disabled="saving" />
				<LinkField v-model="draft.supplier" label="Supplier" doctype="Supplier" :show-open-button="false" show-clear :disabled="saving" />
				<LinkField v-model="draft.lot" label="Lot" doctype="SD YRP Lot" :show-open-button="false" show-clear :disabled="saving" />
				<label class="fg-stock-dialog__input">
					<span>DC Number</span>
					<InputText v-model="draft.dc_number" :disabled="saving" fluid />
				</label>
				<label class="fg-stock-dialog__input">
					<span>Received By</span>
					<InputText v-model="draft.received_by" :disabled="saving" fluid />
				</label>
				<label class="fg-stock-dialog__input fg-stock-dialog__wide">
					<span>Comments</span>
					<InputText v-model="draft.comments" placeholder="Optional notes for FG Stock Entry" :disabled="saving" fluid />
				</label>
			</div>

			<div class="fg-stock-dialog__items-head">
				<div>
					<h3>FG Stock Items</h3>
					<small>Autofilled from the GRN received quantities. Adjust qty or set 0 to omit a row.</small>
				</div>
				<Button label="Refresh from GRN" icon="pi pi-refresh" severity="secondary" text size="small" :disabled="saving" @click="refreshFromGrn" />
			</div>

			<Message v-if="!draft.items.length" severity="warn" :closable="false">
				Enter received quantities in the GRN (or Loose Piece items) first so FG Stock items can be autofilled.
			</Message>
			<div v-else class="erp-table-wrap">
				<table class="erp-data-table fg-stock-dialog__table">
					<thead>
						<tr>
							<th>Item</th>
							<th>Lot</th>
							<th>Accepted Type</th>
							<th>UOM</th>
							<th class="erp-number">Qty *</th>
						</tr>
					</thead>
					<tbody>
						<tr v-for="row in draft.items" :key="row.key">
							<td><strong>{{ row.label }}</strong></td>
							<td>{{ row.lot || "—" }}</td>
							<td>{{ row.received_type || "—" }}</td>
							<td>{{ row.uom || "—" }}</td>
							<td class="erp-number fg-stock-dialog__qty">
								<InputNumber
									v-model="row.qty"
									:min="0"
									:max-fraction-digits="3"
									:use-grouping="false"
									:disabled="saving"
									:aria-label="`FG Stock quantity for ${row.label}`"
									fluid
								/>
							</td>
						</tr>
					</tbody>
					<tfoot>
						<tr>
							<th colspan="4">Total Qty</th>
							<th class="erp-number">{{ totalQty }}</th>
						</tr>
					</tfoot>
				</table>
			</div>
		</div>

		<template #footer>
			<div class="fg-stock-dialog__footer">
				<Button v-if="savedPayload" label="Remove" icon="pi pi-trash" severity="danger" text :disabled="saving" @click="remove" />
				<span v-else />
				<div class="fg-stock-dialog__actions">
					<Button label="Cancel" severity="secondary" text :disabled="saving" @click="emit('update:visible', false)" />
					<Button label="Save" icon="pi pi-check" :loading="saving" :disabled="saving || !valid" @click="save" />
				</div>
			</div>
		</template>
	</Dialog>
</template>

<script setup>
import Button from "primevue/button"
import Dialog from "primevue/dialog"
import InputNumber from "primevue/inputnumber"
import InputText from "primevue/inputtext"
import Message from "primevue/message"
import { computed, reactive } from "vue"

import DateField from "../../components/common/DateField.vue"
import LinkField from "../../components/common/LinkField.vue"
import TimeField from "../../components/common/TimeField.vue"
import { buildFgStockDefaults, buildFgStockPayload, canSaveFgStock, extractGrnFgStockItems } from "./grnFgStock.js"

const props = defineProps({
	visible: { type: Boolean, default: false },
	form: { type: Object, default: () => ({}) },
	itemGroups: { type: Array, default: () => [] },
	loosePieceGroups: { type: Array, default: () => [] },
	savedPayload: { type: Object, default: null },
	saving: { type: Boolean, default: false },
})
const emit = defineEmits(["update:visible", "save", "clear"])

const draft = reactive({
	warehouse: "",
	posting_date: "",
	posting_time: "",
	supplier: "",
	lot: "",
	dc_number: "",
	received_by: "",
	comments: "",
	items: [],
})

const valid = computed(() => canSaveFgStock(draft))
const totalQty = computed(() => {
	const total = draft.items.reduce((sum, row) => sum + Number(row.qty || 0), 0)
	return Number(total).toLocaleString("en-IN", { maximumFractionDigits: 3 })
})

function currentUserLabel() {
	const user = globalThis.window?.frappe?.boot?.user
	return user?.full_name || user?.name || ""
}

function initDraft() {
	const initial = buildFgStockDefaults({
		form: props.form,
		itemGroups: props.itemGroups,
		loosePieceGroups: props.loosePieceGroups,
		savedPayload: props.savedPayload,
		user: currentUserLabel(),
	})
	Object.assign(draft, initial)
}

function refreshFromGrn() {
	draft.items = extractGrnFgStockItems(props.itemGroups, props.loosePieceGroups, draft.lot || props.form?.lot || "")
}

function save() {
	if (!valid.value) return
	emit("save", buildFgStockPayload(draft))
}

function remove() {
	emit("clear")
}
</script>

<style scoped>
.fg-stock-dialog { display: grid; gap: var(--erp-space-3); }
.fg-stock-dialog__hint { margin: 0; color: var(--erp-text-muted); font-size: var(--erp-font-size-caption); }
.fg-stock-dialog__fields { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
.fg-stock-dialog__input { display: grid; gap: 6px; align-content: start; }
.fg-stock-dialog__input span { color: var(--erp-text-muted); font-size: var(--erp-font-size-caption); font-weight: 600; }
.fg-stock-dialog__wide { grid-column: span 2; }
.fg-stock-dialog__items-head { display: flex; align-items: flex-end; justify-content: space-between; gap: 12px; }
.fg-stock-dialog__items-head h3 { margin: 0; font-size: 15px; }
.fg-stock-dialog__items-head small { color: var(--erp-text-muted); font-size: var(--erp-font-size-caption); }
.fg-stock-dialog__table th.erp-number, .fg-stock-dialog__table td.erp-number { text-align: right; }
.fg-stock-dialog__qty { width: 130px; }
.fg-stock-dialog__footer { display: flex; width: 100%; align-items: center; justify-content: space-between; gap: 12px; }
.fg-stock-dialog__actions { display: flex; gap: 8px; }
@media (max-width: 720px) {
	.fg-stock-dialog__fields { grid-template-columns: 1fr; }
	.fg-stock-dialog__wide { grid-column: auto; }
}
</style>
