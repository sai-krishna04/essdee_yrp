<template>
	<section class="supplier-bill erp-card" aria-labelledby="supplier-bill-title" :aria-busy="uploading || busy">
		<h2 id="supplier-bill-title" class="supplier-bill__title">Supplier Bill</h2>
		<div class="supplier-bill__body">
			<a v-if="modelValue" :href="modelValue" target="_blank" rel="noopener" class="supplier-bill__file">
				<i class="pi pi-file-pdf" aria-hidden="true" /><span>{{ fileLabel }}</span>
			</a>
			<span v-else class="supplier-bill__empty">No supplier bill uploaded.</span>
			<template v-if="canUpload">
				<Button
					:label="modelValue ? 'Replace Bill' : 'Upload Bill'"
					icon="pi pi-upload"
					severity="secondary"
					:loading="uploading || busy"
					:disabled="uploading || busy"
					@click="picker?.click()"
				/>
				<Button
					v-if="modelValue"
					label="Remove Bill"
					icon="pi pi-trash"
					severity="danger"
					text
					:disabled="uploading || busy"
					@click="confirmRemove"
				/>
				<input ref="picker" type="file" accept="application/pdf,image/*" aria-label="Choose supplier bill" hidden @change="upload" />
			</template>
		</div>
		<span v-if="uploading" role="status" aria-live="polite" class="supplier-bill__progress">Uploading {{ progress }}%</span>
		<div v-else-if="modelValue && readingText" class="supplier-bill__reading">
			<span role="status" aria-live="polite" :class="['supplier-bill__status', `supplier-bill__status--${reading.status?.toLowerCase()}`]">
				<i v-if="isReading" class="pi pi-spin pi-spinner" aria-hidden="true" />{{ readingText }}
			</span>
			<Button
				v-if="canUpload && !isReading"
				label="Re-read"
				icon="pi pi-refresh"
				severity="secondary"
				text
				size="small"
				:disabled="busy"
				@click="reread"
			/>
		</div>
		<DocumentErrorDialog :message="error" :title="errorTitle" @dismiss="error = ''" />
	</section>
</template>

<script setup>
import Button from "primevue/button"
import { useConfirm } from "primevue/useconfirm"
import { computed, onBeforeUnmount, ref, watch } from "vue"

import { uploadFile } from "../../../api/frappe.js"
import { getSupplierBillReading, rereadSupplierBill } from "../../../api/hr.js"
import DocumentErrorDialog from "../../../components/documents/DocumentErrorDialog.vue"

const props = defineProps({
	modelValue: { type: String, default: "" },
	docname: { type: String, default: "" },
	canUpload: { type: Boolean, default: false },
	busy: { type: Boolean, default: false },
})
const emit = defineEmits(["uploaded", "removed"])
const confirm = useConfirm()
const POLL_INTERVAL_MS = 2000
const picker = ref(null)
const uploading = ref(false)
const progress = ref(0)
const error = ref("")
const errorTitle = ref("Supplier bill could not be uploaded")
const fileLabel = computed(() => decodeURIComponent(props.modelValue.split("?")[0].split("/").pop()))
const reading = ref({})
const isReading = computed(() => reading.value.status === "Pending")
const readingText = computed(() => {
	const { status, grn_numbers: numbers = [], error: reason } = reading.value
	if (status === "Pending") return "Reading…"
	if (status === "Done") return `Read: ${numbers.length} GRN${numbers.length === 1 ? "" : "s"} found`
	if (status === "Failed") return `Could not read the bill: ${reason || "unknown error"}`
	return ""
})
let controller = null
let pollTimer = null
let isUnmounted = false

async function refreshReading() {
	clearTimeout(pollTimer)
	if (!props.modelValue) reading.value = {}
	if (!props.docname || !props.modelValue || props.busy) return
	try {
		reading.value = await getSupplierBillReading(props.docname) || {}
	} catch {
		reading.value = {}
	}
	if (isReading.value && !isUnmounted) pollTimer = setTimeout(refreshReading, POLL_INTERVAL_MS)
}

async function reread() {
	try {
		reading.value = await rereadSupplierBill(props.docname) || {}
		refreshReading()
	} catch (reason) {
		errorTitle.value = "Supplier bill could not be read"
		error.value = reason?.message || "Unable to read the supplier bill again."
	}
}

function confirmRemove() {
	confirm.require({
		header: "Remove supplier bill",
		message: `Remove ${fileLabel.value} from this Bill Tracking? The file and the GRNs read from it are deleted.`,
		acceptLabel: "Remove",
		rejectLabel: "Cancel",
		acceptProps: { severity: "danger" },
		accept: () => emit("removed"),
	})
}

watch(() => [props.docname, props.modelValue, props.busy], refreshReading, { immediate: true })

async function upload(event) {
	const file = event.target.files?.[0]
	event.target.value = ""
	if (!file || uploading.value) return
	uploading.value = true
	progress.value = 0
	error.value = ""
	errorTitle.value = "Supplier bill could not be uploaded"
	controller = new AbortController()
	try {
		const result = await uploadFile(file, {
			doctype: "YRP Bill Tracking",
			docname: props.docname,
			fieldname: "sd_yrp_supplier_bill",
			signal: controller.signal,
			onProgress: (value) => { progress.value = value },
		})
		if (!result.file_url) throw new Error("The upload did not return a file URL.")
		emit("uploaded", result.file_url)
	} catch (reason) {
		if (reason.name !== "AbortError") error.value = reason?.message || "Unable to upload the supplier bill."
	} finally {
		uploading.value = false
	}
}

onBeforeUnmount(() => {
	isUnmounted = true
	controller?.abort()
	clearTimeout(pollTimer)
})
</script>

<style scoped>
.supplier-bill { min-width: 0; overflow: hidden; border-color: var(--erp-border); box-shadow: var(--erp-shadow-xs); }
.supplier-bill__title { margin: 0; padding: 12px 14px; border-bottom: 1px solid var(--erp-border); color: var(--erp-text); font-size: var(--erp-font-size-body, 14px); font-weight: 700; }
.supplier-bill__body { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--erp-space-2); padding: 12px 14px; }
.supplier-bill__file { display: inline-flex; min-width: 0; align-items: center; gap: 6px; color: var(--erp-accent-ink); overflow-wrap: anywhere; }
.supplier-bill__empty, .supplier-bill__progress { color: var(--erp-text-muted); font-size: var(--erp-font-size-caption); }
.supplier-bill__progress { display: block; padding: 0 14px 12px; }
.supplier-bill__reading { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--erp-space-2); padding: 0 14px 12px; }
.supplier-bill__status { display: inline-flex; align-items: center; gap: 6px; color: var(--erp-text-muted); font-size: var(--erp-font-size-caption); }
.supplier-bill__status--done { color: var(--erp-success-text); }
.supplier-bill__status--failed { color: var(--erp-danger); overflow-wrap: anywhere; }
@media (max-width: 640px) { .supplier-bill__body :deep(.p-button) { width: 100%; } }
</style>
