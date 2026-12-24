<template>
	<Dialog
		class="bill-tracking-scans erp-dialog--md"
		:visible="visible"
		modal
		header="Scanned Documents"
		@update:visible="emit('update:visible', $event)"
	>
		<p v-if="loading" role="status" class="bill-tracking-scans__note">Loading scanned documents…</p>
		<p v-else-if="error" role="alert" class="bill-tracking-scans__error">{{ error }}</p>
		<p v-else-if="!scans.length" class="bill-tracking-scans__note">No scanned documents for this bill yet.</p>
		<ul v-else class="bill-tracking-scans__list">
			<li v-for="scan in scans" :key="scan.name" class="bill-tracking-scans__row">
				<div class="bill-tracking-scans__identity">
					<strong>{{ scan.name }}</strong>
					<span>{{ scan.scanner_layout }} · {{ scan.pages }} page{{ scan.pages === 1 ? "" : "s" }} · {{ formatDisplayDatetime(scan.creation) }}</span>
				</div>
				<a :href="scanPdfUrl(scan.name)" target="_blank" rel="noopener" class="bill-tracking-scans__view">
					<i class="pi pi-file-pdf" aria-hidden="true" />View
				</a>
			</li>
		</ul>
		<template #footer>
			<Button label="Close" severity="secondary" text @click="emit('update:visible', false)" />
			<Button label="Add New" icon="pi pi-camera" @click="addNew" />
		</template>
	</Dialog>
</template>

<script setup>
import Button from "primevue/button"
import Dialog from "primevue/dialog"
import { onBeforeUnmount, ref, watch } from "vue"

import { getBillTrackingScans } from "../../../api/hr.js"
import { formatDisplayDatetime } from "../../../utils/dateFormat.js"

const props = defineProps({
	visible: { type: Boolean, default: false },
	docname: { type: String, default: "" },
})
const emit = defineEmits(["update:visible"])
const scans = ref([])
const loading = ref(false)
const error = ref("")

function scanPdfUrl(scan) {
	return `/api/method/frappe_tools.frappe_tools.doctype.scanned_document.scanned_document.get_scan_pdf?name=${encodeURIComponent(scan)}`
}

function addNew() {
	window.open(`/app/document-scanner/${encodeURIComponent("YRP Bill Tracking")}/${encodeURIComponent(props.docname)}/new`, "_blank", "noopener")
}

async function loadScans() {
	loading.value = true
	error.value = ""
	try {
		scans.value = await getBillTrackingScans(props.docname) || []
	} catch (reason) {
		error.value = reason?.message || "Unable to load the scanned documents."
	} finally {
		loading.value = false
	}
}

function refreshOnReturn() {
	if (props.visible && props.docname && globalThis.document?.visibilityState === "visible") loadScans()
}

watch(() => props.visible, (visible) => { if (visible && props.docname) loadScans() }, { immediate: true })
globalThis.document?.addEventListener("visibilitychange", refreshOnReturn)
onBeforeUnmount(() => globalThis.document?.removeEventListener("visibilitychange", refreshOnReturn))
</script>

<style scoped>
.bill-tracking-scans__list { display: grid; gap: var(--erp-space-2); margin: 0; padding: 0; list-style: none; }
.bill-tracking-scans__row { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--erp-space-2); padding: 10px 12px; border: 1px solid var(--erp-border); border-radius: 8px; }
.bill-tracking-scans__identity { display: grid; min-width: 0; gap: 2px; }
.bill-tracking-scans__identity span, .bill-tracking-scans__note { color: var(--erp-text-muted); font-size: var(--erp-font-size-caption); }
.bill-tracking-scans__view { display: inline-flex; align-items: center; gap: 6px; color: var(--erp-accent-ink); }
.bill-tracking-scans__error { color: var(--erp-danger); }
</style>
