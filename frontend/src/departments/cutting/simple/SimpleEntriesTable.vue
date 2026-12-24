<template>
	<section class="simple-entries">
		<div class="simple-section-head"><h2>Entries</h2></div>
		<div v-if="!entries.length" class="erp-empty-state"><i class="pi pi-list" aria-hidden="true" /><strong>No entries</strong><span>Record the first cutting entry from Make Entry.</span></div>
		<div v-else class="erp-table-wrap">
			<table class="erp-data-table simple-table">
				<thead>
					<tr><th class="erp-number">S.No</th><th>Date</th><th>WO</th><th>Cutter</th><th>Colour</th><th>Size × Qty (pcs)</th><th>Panels</th><th class="erp-number">Fabric kg</th><th>GRN</th><th>Cancel Entry</th></tr>
				</thead>
				<tbody>
					<tr v-for="(entry, index) in entries" :key="entry.laysheet" :class="{ 'simple-row--cancelled': entry.status === 'Cancelled' }">
						<td class="erp-number">{{ index + 1 }}</td>
						<td>{{ formatDisplayDate(entry.posting_date) }}</td>
						<td>{{ entry.work_order }}</td>
						<td>{{ entry.cutter || "—" }}</td>
						<td>{{ colourLabel(entry) }}</td>
						<td><span v-for="row in entry.sizes || []" :key="row.size" class="simple-entries__size">{{ row.size }} × {{ formatNumber(row.qty) }}</span></td>
						<td>{{ (entry.panels || []).join(", ") }}</td>
						<td class="erp-number">
							{{ Number(entry.fabric_kg) ? formatNumber(entry.fabric_kg, 2) : "—" }}
							<small v-if="entry.fabric_secondary_display" class="simple-entries__secondary">{{ entry.fabric_secondary_display }}</small>
						</td>
						<td><DocumentLink v-if="entry.grn" doctype="YRP Goods Received Note" :name="entry.grn" /><template v-else>—</template></td>
						<td>
							<Button v-if="canCancelEntry(entry)" label="Cancel" size="small" severity="danger" outlined @click="confirm(entry, index + 1)" />
							<DocumentStatusBadge v-else-if="entry.status === 'Cancelled'" label="Cancelled" />
							<template v-else>—</template>
						</td>
					</tr>
				</tbody>
			</table>
		</div>
		<DocumentConfirmationDialog
			v-model:visible="confirmVisible"
			title="Cancel entry"
			:message="confirmMessage"
			confirm-label="Cancel entry"
			cancel-label="Keep"
			confirm-icon="pi pi-times"
			:busy="cancelling"
			@confirm="cancelEntry"
		>
			<Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
		</DocumentConfirmationDialog>
	</section>
</template>

<script setup>
import Button from "primevue/button"
import Message from "primevue/message"
import { useToast } from "primevue/usetoast"
import { computed, ref } from "vue"

import { cancelSimpleEntry } from "../../../api/simpleCutting.js"
import DocumentLink from "../../../components/common/DocumentLink.vue"
import DocumentConfirmationDialog from "../../../components/documents/DocumentConfirmationDialog.vue"
import DocumentStatusBadge from "../../../components/documents/DocumentStatusBadge.vue"
import { formatDisplayDate } from "../../../utils/dateFormat.js"
import { canCancelEntry, formatNumber } from "./simpleCutting.js"

defineProps({ entries: { type: Array, default: () => [] } })
const emit = defineEmits(["changed"])

const toast = useToast()
const confirmVisible = ref(false)
const selected = ref(null)
const selectedNumber = ref(0)
const cancelling = ref(false)
const error = ref("")

const colourLabel = (entry) => (entry.major_colour && entry.major_colour !== entry.colour ? `${entry.colour} (${entry.major_colour})` : entry.colour)
const sizesText = (entry) => (entry.sizes || []).map((row) => `${row.size} × ${formatNumber(row.qty)}`).join(", ")
const confirmMessage = computed(() => (selected.value ? `Cancel entry ${selectedNumber.value} (${selected.value.colour}, ${sizesText(selected.value)})?` : ""))

function confirm(entry, number) {
	selected.value = entry
	selectedNumber.value = number
	error.value = ""
	confirmVisible.value = true
}

async function cancelEntry() {
	cancelling.value = true
	error.value = ""
	try {
		const payload = await cancelSimpleEntry(selected.value.laysheet)
		toast.add({ severity: "success", summary: `Entry ${selectedNumber.value} cancelled`, detail: "GRN, LaySheet and Marker cancelled; plan kept.", life: 4000 })
		confirmVisible.value = false
		emit("changed", payload)
	} catch (reason) {
		error.value = reason?.message || "Unable to cancel the entry."
	} finally {
		cancelling.value = false
	}
}
</script>

<style scoped>
.simple-entries { display: grid; gap: 10px; }
.simple-entries__size { display: block; white-space: nowrap; }
.simple-entries__secondary { display: block; color: var(--erp-text-muted); font-size: var(--erp-font-size-min); white-space: nowrap; }
</style>
