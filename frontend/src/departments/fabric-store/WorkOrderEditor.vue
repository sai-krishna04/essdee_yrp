<template>
	<section class="work-order-editor erp-card erp-editor-shell" aria-label="Work Order editor" :aria-busy="loading">
		<header class="work-order-editor__header erp-editor-header">
			<div class="work-order-editor__leading"><InlinePageNavigation /><div class="work-order-editor__identity"><span>{{ name || (duplicateFrom ? `Duplicate of ${duplicateFrom}` : "New document") }}</span><h1 class="erp-doc-title">{{ name ? "Edit Work Order" : "New Work Order" }}</h1></div></div>
			<div class="erp-editor-actions">
				<DocumentSaveState :saving="saving === 'draft'" :dirty="dirty" />
				<Button label="Cancel" icon="pi pi-times" severity="secondary" text :disabled="busy" @click="requestCancel" />
				<Button v-if="calculationMode" :label="calculationLabel" icon="pi pi-calculator" severity="secondary" outlined :disabled="busy" @click="openCalculation" />
				<Button v-if="canDraft" label="Save Work Order" icon="pi pi-save" :loading="saving === 'draft'" :disabled="busy || !canSave || live.state.value === 'deleted'" @click="save(false)" />
			</div>
		</header>

		<DocumentErrorDialog
			:message="loadFailed ? '' : error"
			title="Work Order could not be saved"
		/>
		<DocumentLiveBar :state="live.state.value" :modified-at="live.remoteModified.value" :dirty="dirty" :reloading="live.reloading.value" @reload="live.refresh()" />
		<div v-if="loading" class="work-order-editor__loading" role="status" aria-live="polite" aria-label="Loading Work Order editor"><Skeleton height="170px" /><Skeleton height="420px" /></div>
		<section v-else-if="loadFailed" class="work-order-editor__recovery" role="alert"><i class="pi pi-cloud-times" aria-hidden="true" /><div><strong>Work Order could not be loaded</strong><span>{{ error || "Try loading the Work Order again." }}</span></div><Button label="Retry" icon="pi pi-refresh" severity="secondary" outlined @click="load" /></section>
		<div v-else class="work-order-editor__body">
			<section class="work-order-editor__section work-order-editor__document-setup">
				<header><div><span>Document setup</span><h2>Series & Work Order date</h2></div><small>Control how this Work Order is identified and dated.</small></header>
				<div class="work-order-editor__document-fields">
					<label class="work-order-editor__control" for="wo-naming-series"><span>{{ fieldLabel('naming_series', 'WO Series') }}</span><Select v-model="form.naming_series" input-id="wo-naming-series" :aria-label="fieldLabel('naming_series', 'WO Series')" :aria-required="isRequired('naming_series') ? 'true' : undefined" :pt="{ label: { 'aria-required': isRequired('naming_series') ? 'true' : undefined } }" :options="fieldOptions('naming_series')" :disabled="busy || isReadOnly('naming_series')" fluid @change="markDirty" /></label>
					<label class="work-order-editor__check work-order-editor__date-control"><Checkbox v-model="editWoDate" binary input-id="wo-edit-date" :disabled="busy || isReadOnly('edit_wo_date')" @change="markDirty" /><span>{{ fieldLabel('edit_wo_date', 'Edit WO Date', false) }}</span></label>
					<DateField v-model="form.wo_date" class="work-order-editor__date-field" :label="fieldLabel('wo_date', 'WO Date', false)" :required="isRequired('wo_date')" :disabled="busy || isReadOnly('wo_date')" @update:model-value="markDirty" />
					<div class="work-order-editor__identity"><span>Work Order type</span><strong><i class="pi" :class="isRework ? 'pi-replay' : 'pi-file'" aria-hidden="true" />{{ isRework ? "Rework Work Order" : "Standard Work Order" }}</strong></div>
				</div>
			</section>

			<div class="work-order-editor__card-grid">
				<section class="work-order-editor__section work-order-editor__entry-card">
					<header><div><span>Source</span><h2>Production source</h2></div><small>These fields define the calculation source.</small></header>
					<div class="work-order-editor__fields">
						<LinkField input-id="field-process_name-value" :reset-version="sourceRevision" :model-value="form.process_name" :label="fieldLabel('process_name', 'Process')" doctype="YRP Process" :required="isRequired('process_name')" show-clear :disabled="loading || (Boolean(saving) && saving !== 'source') || isReadOnly('process_name')" @update:model-value="changeSource('process_name', $event)" />
						<LinkField input-id="field-lot-value" :reset-version="sourceRevision" :model-value="form.lot" :label="fieldLabel('lot', 'Lot')" doctype="SD YRP Lot" :required="isRequired('lot')" show-clear :disabled="loading || (Boolean(saving) && saving !== 'source') || isReadOnly('lot')" @update:model-value="changeSource('lot', $event)" />
						<div v-if="foldingLot" class="work-order-editor__identity"><span>Folding Lot</span><strong><i class="pi pi-clone" aria-hidden="true" />Rows are entered manually</strong></div>
						<LinkField v-if="!foldingLot" input-id="field-item-value" :reset-version="sourceRevision" :model-value="form.item" :label="fieldLabel('item', 'Item')" doctype="Item" :required="isRequired('item')" :search-handler="searchAllowedItems" show-clear :disabled="busy || isReadOnly('item') || !selectionContext.options?.length" @update:model-value="changeItem" />
						<LinkField v-if="!foldingLot" v-model="form.production_detail" :label="fieldLabel('production_detail', 'Production detail')" doctype="YRP Item Production Detail" :required="isRequired('production_detail')" :disabled="true" />
					</div>
				</section>

				<section class="work-order-editor__section work-order-editor__entry-card">
					<header><div><span>Route</span><h2>Supplier & delivery</h2></div><small>Choose the job worker and both addresses.</small></header>
					<div class="work-order-editor__fields">
						<LinkField :model-value="form.supplier" :label="fieldLabel('supplier', 'Supplier')" doctype="Supplier" apply-supplier-preference :required="isRequired('supplier')" show-clear :disabled="busy || isReadOnly('supplier')" @update:model-value="changeSupplier" />
						<LinkField v-model="form.supplier_address" :label="fieldLabel('supplier_address', 'Supplier address')" doctype="Address" :required="isRequired('supplier_address')" :search-handler="searchSupplierAddresses" show-clear :disabled="busy || isReadOnly('supplier_address') || !form.supplier" @update:model-value="markDirty" />
						<LinkField :model-value="form.delivery_location" :value-label="form.delivery_location_name" :label="fieldLabel('delivery_location', 'Delivery location')" doctype="Supplier" :required="isRequired('delivery_location')" show-clear :disabled="busy || isReadOnly('delivery_location')" @update:model-value="changeDeliveryLocation" />
						<LinkField v-model="form.delivery_address" :label="fieldLabel('delivery_address', 'Delivery address')" doctype="Address" :required="isRequired('delivery_address')" :search-handler="searchDeliveryAddresses" show-clear :disabled="busy || isReadOnly('delivery_address') || !form.delivery_location" @update:model-value="markDirty" />
					</div>
				</section>

				<section class="work-order-editor__section work-order-editor__entry-card">
					<header><div><span>Schedule</span><h2>Planning dates & quantity</h2></div><small>Set the planned window and expected delivery.</small></header>
					<div class="work-order-editor__fields work-order-editor__planning-fields">
						<DateField v-model="form.planned_start_date" class="work-order-editor__schedule-field" :label="fieldLabel('planned_start_date', 'Planned start', false)" :required="isRequired('planned_start_date')" :disabled="busy || isReadOnly('planned_start_date')" @update:model-value="markDirty" />
						<DateField :model-value="form.planned_end_date" class="work-order-editor__schedule-field" :label="fieldLabel('planned_end_date', 'Planned end', false)" :required="isRequired('planned_end_date')" :disabled="busy || isReadOnly('planned_end_date')" @update:model-value="changePlannedEndDate" />
						<DateField v-model="form.expected_delivery_date" class="work-order-editor__schedule-field" :label="fieldLabel('expected_delivery_date', 'Expected delivery', false)" :required="isRequired('expected_delivery_date')" :disabled="busy || isReadOnly('expected_delivery_date')" @update:model-value="markDirty" />
						<div class="work-order-editor__identity work-order-editor__quantity"><span>{{ fieldLabel('planned_quantity', 'Planned quantity', false) }}</span><strong>{{ numberText(form.planned_quantity) }}</strong><small>Calculated from the item setup</small></div>
					</div>
				</section>

				<section class="work-order-editor__section work-order-editor__entry-card">
					<header><div><span>Controls</span><h2>Terms & notes</h2></div><small>Capture receipt rules and operational notes.</small></header>
					<div class="work-order-editor__fields work-order-editor__notes-fields">
						<LinkField v-model="form.terms_and_condition" :label="fieldLabel('terms_and_condition', 'Terms and condition')" doctype="YRP Terms and Condition" :required="isRequired('terms_and_condition')" show-clear :disabled="busy || isReadOnly('terms_and_condition')" @update:model-value="markDirty" />
						<label class="work-order-editor__check"><Checkbox v-model="noReceivables" binary input-id="wo-no-receivables" :disabled="busy || isReadOnly('no_receivables')" @change="markDirty" /><span>{{ fieldLabel('no_receivables', 'No receivables expected', false) }}</span></label>
						<label class="work-order-editor__comments"><span>{{ fieldLabel('comments', 'Comments', false) }}</span><Textarea v-model="form.comments" rows="3" auto-resize fluid :disabled="busy || isReadOnly('comments')" @input="markDirty" /></label>
					</div>
				</section>

				<section v-if="isRework" class="work-order-editor__section work-order-editor__entry-card work-order-editor__rework-card">
					<header><div><span>Source-owned</span><h2>Rework details</h2></div><small>Created from the approved rework flow.</small></header>
					<div class="work-order-editor__facts">
						<div><span>Parent Work Order</span><strong><DocumentLink doctype="YRP Work Order" :name="form.parent_wo" :label="form.parent_wo || '—'" /></strong></div>
						<div><span>Supplier type</span><strong>{{ form.supplier_type || "—" }}</strong></div>
						<div><span>Rework type</span><strong>{{ form.rework_type || "—" }}</strong></div>
					</div>
				</section>

				<section v-if="dynamicDimensions.length" class="work-order-editor__section work-order-editor__entry-card work-order-editor__dimensions-card">
					<header><div><span>Stock context</span><h2>Stock dimensions</h2></div><small>Additional inventory dimensions for this Work Order.</small></header>
					<div class="work-order-editor__dimensions"><LinkField v-for="dimension in dynamicDimensions" :key="dimension.fieldname" v-model="form[dimension.fieldname]" :label="`${dimension.label || dimension.fieldname}${dimension.mandatory ? ' *' : ''}`" :doctype="dimension.options" :required="Boolean(dimension.mandatory)" show-clear :disabled="busy || Boolean(dimension.read_only)" @update:model-value="markDirty" /></div>
				</section>
			</div>

			<template v-if="foldingLot">
				<section class="work-order-editor__section work-order-editor__matrix-section"><header><div><span>Inputs</span><h2>Deliverables</h2></div><small>Items sent to the supplier for this process.</small></header><StockItemComposer v-model="deliverableDetails" operation="work_order" :editor="FOLDING_ROW_EDITOR" :schema-loader="loadFoldingItemSchema" :disabled="busy" row-comments natural-table-flow @dirty="markDirty" /></section>
				<section v-if="!noReceivables" class="work-order-editor__section work-order-editor__matrix-section"><header><div><span>Outputs</span><h2>Receivables</h2></div><small>Items expected back from the supplier.</small></header><StockItemComposer v-model="receivableDetails" operation="work_order" :editor="FOLDING_ROW_EDITOR" :schema-loader="loadFoldingItemSchema" :disabled="busy" row-comments natural-table-flow @dirty="markDirty" /></section>
			</template>
			<template v-else-if="showMatrices">
				<section class="work-order-editor__section work-order-editor__matrix-section"><header><div><span>Inputs</span><h2>Deliverables</h2></div><small>Calculated rows remain grouped through the Work Order controller.</small></header><WorkOrderItemMatrix :groups="deliverableDetails" /></section>
				<section v-if="!noReceivables" class="work-order-editor__section work-order-editor__matrix-section"><header><div><span>Outputs</span><h2>Receivables</h2></div></header><WorkOrderItemMatrix :groups="receivableDetails" /></section>
			</template>
			<section v-else class="work-order-editor__matrix-prompt">
				<i class="pi pi-calculator" aria-hidden="true"></i>
				<div><strong>Item rows will appear after setup</strong><span>Select the process, lot and item to prepare the Work Order quantities.</span></div>
			</section>
			<section v-if="editor.calculated_items?.length" class="work-order-editor__section"><header><div><span>Source-owned</span><h2>Calculated items</h2></div><small>{{ editor.calculated_items.length }} rows</small></header><div class="work-order-editor__calculated"><div v-for="(row, index) in editor.calculated_items" :key="row.name || index"><strong>{{ row.item_variant || row.item || row.name }}</strong><span>{{ calculatedRowText(row) }}</span></div></div></section>
		</div>

		<WorkOrderActionPanel v-model:visible="actionVisible" :mode="calculationMode" :work-order="{ name, modified: editor.modified }" :editor="editor" @changed="calculationChanged" />
		<DocumentConfirmationDialog v-model:visible="sourceConfirmVisible" :title="sourceConfirmTitle" :message="sourceConfirmMessage" cancel-label="Keep Current Value" confirm-label="Clear Rows & Continue" :busy="saving === 'source'" :return-focus-selector="sourceReturnFocusSelector" @update:visible="sourceConfirmationVisibilityChanged" @confirm="confirmSourceChange" />
		<Dialog v-model:visible="discardVisible" class="erp-dialog--sm" header="Discard unsaved changes?" modal :closable="false"><p class="work-order-editor__discard-copy">Your unsaved Work Order changes will be lost.</p><template #footer><Button label="Keep Editing" severity="secondary" text @click="keepEditing" /><Button label="Discard Changes" severity="danger" @click="discardChanges" /></template></Dialog>
	</section>
</template>

<script setup>
import DocumentLink from "../../components/common/DocumentLink.vue"
import Button from "primevue/button"
import Checkbox from "primevue/checkbox"
import Dialog from "primevue/dialog"
import Select from "primevue/select"
import Skeleton from "primevue/skeleton"
import Textarea from "primevue/textarea"
import { useToast } from "primevue/usetoast"
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue"
import { onBeforeRouteLeave } from "vue-router"

import { getWorkOrderEditor, getWorkOrderItemSchema, getWorkOrderSelectionContext, saveWorkOrder } from "../../api/fabricStore.js"
import { getDoc, searchLinkedDocument } from "../../api/frappe.js"
import { forgetAutofill } from "../../composables/useSingleOptionAutofill.js"
import { defaultOption } from "../../utils/supplierDefaults.js"
import { getDefaultFromSupplier } from "../../utils/supplierPreference.js"
import DateField from "../../components/common/DateField.vue"
import LinkField from "../../components/common/LinkField.vue"
import DocumentConfirmationDialog from "../../components/documents/DocumentConfirmationDialog.vue"
import DocumentErrorDialog from "../../components/documents/DocumentErrorDialog.vue"
import DocumentLiveBar from "../../components/documents/DocumentLiveBar.vue"
import DocumentSaveState from "../../components/documents/DocumentSaveState.vue"
import InlinePageNavigation from "../../components/navigation/InlinePageNavigation.vue"
import { useLiveDocument } from "../../composables/useLiveDocument.js"
import WorkOrderActionPanel from "./WorkOrderActionPanel.vue"
import WorkOrderItemMatrix from "./WorkOrderItemMatrix.vue"
import StockItemComposer from "../../components/stock/StockItemComposer.vue"
import { FOLDING_ROW_EDITOR, isFoldingContext, workOrderRequiredFields } from "./workOrderFolding.js"
import { applyPlannedEndDate } from "./workOrderDates.js"
import { changeWorkOrderParty, prefillProcessDeliveryLocation } from "./workOrderAddresses.js"
import { withNewDocumentDefaults } from "../../utils/newDocumentDefaults.js"

const props = defineProps({ name: { type: String, default: "" }, source: { type: Object, default: () => ({}) }, newDefaults: { type: Object, default: () => ({}) }, isSimpleCutting: { type: Boolean, default: false } })
const emit = defineEmits(["saved", "cancel"])
const toast = useToast()
const loading = ref(true)
const saving = ref("")
const error = ref("")
const loadFailed = ref(false)
const editor = ref({})
const form = reactive({})
const deliverableDetails = ref([])
const receivableDetails = ref([])
const selectionContext = ref({})
const foldingLot = ref(false)
const dirty = ref(false)
const sourceRevision = ref(0)
const discardVisible = ref(false)
const actionVisible = ref(false)
const pendingCancel = ref(false)
const sourceConfirmVisible = ref(false)
const pendingSourceChange = ref(null)
const queuedSourceChanges = new Map()
let allowNavigation = false
let pendingNavigation = null
let loadSequence = 0
let saveGeneration = 0
let unmounted = false

const busy = computed(() => loading.value || Boolean(saving.value))
const live = useLiveDocument({
	doctype: "YRP Work Order",
	name: () => props.name,
	localModified: () => editor.value.modified,
	isDirty: dirty,
	isBusy: busy,
	reload: refreshEditor,
})
const noReceivables = computed({ get: () => Boolean(Number(form.no_receivables)), set: (value) => { form.no_receivables = value ? 1 : 0 } })
const editWoDate = computed({ get: () => Boolean(Number(form.edit_wo_date)), set: (value) => { form.edit_wo_date = value ? 1 : 0 } })
const isRework = computed(() => Boolean(Number(form.is_rework)))
const canDraft = computed(() => props.name ? Boolean(editor.value.permissions?.can_write) : Boolean(editor.value.permissions?.can_create))
const standardFieldnames = new Set(["naming_series", "edit_wo_date", "wo_date", "supplier", "process_name", "lot", "item", "production_detail", "planned_quantity", "planned_start_date", "planned_end_date", "expected_delivery_date", "delivery_location", "supplier_address", "delivery_address", "terms_and_condition", "no_receivables", "comments", "is_rework", "parent_wo", "supplier_type", "rework_type"])
const fieldMetadata = computed(() => new Map((editor.value.fields || []).map((field) => [field.fieldname, field])))
const dynamicDimensions = computed(() => (editor.value.dimensions || []).filter((field) => field?.fieldname && !standardFieldnames.has(field.fieldname)))
const canSave = computed(() => {
	const fallbackRequired = ["naming_series", "supplier", "process_name", "lot", "item", "production_detail", "wo_date"]
	const requiredFields = editor.value.fields?.length
		? editor.value.fields.filter((field) => isRequired(field.fieldname)).map((field) => field.fieldname)
		: fallbackRequired
	const requiredDimensions = dynamicDimensions.value.filter((field) => field.mandatory).map((field) => field.fieldname)
	return workOrderRequiredFields([...new Set([...requiredFields, ...requiredDimensions])], foldingLot.value).every((fieldname) => hasValue(form[fieldname]))
})
const hasRows = computed(() => deliverableDetails.value.some((group) => group.items?.length) && (noReceivables.value || receivableDetails.value.some((group) => group.items?.length)))
const calculationMode = computed(() => editor.value.calculation_contexts?.fabric ? "calculate_fabric" : editor.value.calculation_contexts?.garment ? "calculate_garment" : "")
const showMatrices = computed(() => hasRows.value || Boolean(calculationMode.value))
const calculationLabel = computed(() => calculationMode.value === "calculate_fabric" ? "Calculate Fabric Deliverables" : "Calculate Items")
const duplicateFrom = computed(() => String(props.source?.duplicate_from || ""))
const sourceConfirmTitle = computed(() => `Change ${pendingSourceChange.value?.label || "source"}?`)
const sourceConfirmMessage = computed(() => `Changing ${pendingSourceChange.value?.label || "this source"} will clear the calculated deliverable and receivable rows. This keeps the Work Order consistent with its new source.`)
const sourceReturnFocusSelector = computed(() => pendingSourceChange.value?.kind === "item" ? "#field-item-value" : pendingSourceChange.value?.fieldname ? `#field-${pendingSourceChange.value.fieldname}-value` : "")

function clone(value) { return JSON.parse(JSON.stringify(value ?? [])) }
function hasValue(value) { return value !== null && value !== undefined && String(value).trim() !== "" }
function evaluateCondition(condition, fallback = false) {
	if (!condition) return fallback
	const expression = String(condition).replace(/^eval:/, "").trim()
	const direct = expression.match(/^(!)?doc\.([A-Za-z0-9_]+)$/)
	if (!direct) return fallback
	const value = Boolean(form[direct[2]] ?? editor.value.condition_values?.[direct[2]])
	return direct[1] ? !value : value
}
function isRequired(fieldname) {
	const field = fieldMetadata.value.get(fieldname) || {}
	return Boolean(field.reqd) || evaluateCondition(field.mandatory_depends_on)
}
function isReadOnly(fieldname) {
	const field = fieldMetadata.value.get(fieldname) || {}
	return Boolean(field.read_only) || evaluateCondition(field.read_only_depends_on)
}
function fieldLabel(fieldname, fallback, showRequired = true) {
	const label = fieldMetadata.value.get(fieldname)?.label || fallback
	return `${label}${showRequired && isRequired(fieldname) ? " *" : ""}`
}
function fieldOptions(fieldname) {
	const options = fieldMetadata.value.get(fieldname)?.options
	if (Array.isArray(options)) return options
	return String(options || "").split("\n").map((value) => value.trim()).filter(Boolean)
}
function numberText(value) {
	if (value === null || value === undefined || value === "") return "—"
	const number = Number(value)
	return Number.isFinite(number) ? number.toLocaleString("en-IN") : String(value)
}
/** `background` (live updates) keeps the editor on screen and rethrows load errors. */
async function load() {
	const sequence = ++loadSequence
	loading.value = true; loadFailed.value = false; error.value = ""
	try {
		const loadedEditor = await getWorkOrderEditor(props.name, props.source) || {}
		if (sequence !== loadSequence) return
		await applyEditor(loadedEditor)
	} catch (reason) {
		if (sequence !== loadSequence) return
		loadFailed.value = true; error.value = reason?.message || "Unable to load the Work Order editor."
	}
	finally { if (sequence === loadSequence) loading.value = false }
}
/** Live update: refetches in place. Returns false, keeping the draft, if it was edited (unless `discard`), saved or busy meanwhile. */
async function refreshEditor({ discard = false } = {}) {
	const sequence = ++loadSequence
	const [requestedName, saves, draftAtStart] = [props.name, saveGeneration, draftFingerprint()]
	const loadedEditor = await getWorkOrderEditor(requestedName, props.source) || {}
	if (unmounted || sequence !== loadSequence || requestedName !== props.name) return true
	// Edits made after the request (even after a discard confirm) always win over its response.
	if (saves !== saveGeneration || busy.value || draftFingerprint() !== draftAtStart || (!discard && dirty.value)) return false
	await applyEditor(loadedEditor)
}
function draftFingerprint() { return JSON.stringify([form, deliverableDetails.value, receivableDetails.value]) }
async function applyEditor(loadedEditor) {
	editor.value = loadedEditor
	for (const key of Object.keys(form)) delete form[key]
	forgetAutofill(form)
	Object.assign(form, editor.value.values || {})
	for (const dimension of (editor.value.dimensions || [])) {
		if (dimension?.fieldname && !standardFieldnames.has(dimension.fieldname)) form[dimension.fieldname] = dimension.value ?? ""
	}
	deliverableDetails.value = clone(editor.value.deliverable_details)
	receivableDetails.value = clone(editor.value.receivable_details)
	selectionContext.value = clone(editor.value.selection_context || {})
	foldingLot.value = isFoldingContext(editor.value)
	if (!props.name && !duplicateFrom.value) await applyNewDefaults()
	dirty.value = false
}
/** Fills the list's filter values into an empty new Work Order, through the same source and party changes a user makes. */
async function applyNewDefaults() {
	const known = Object.fromEntries(Object.entries(props.newDefaults || {}).filter(([fieldname]) => fieldname in form))
	const { lot, process_name, item, production_detail: _productionDetail, supplier, delivery_location, ...plain } = known
	const isEmpty = (fieldname, value) => value && !hasValue(form[fieldname])
	Object.assign(form, withNewDocumentDefaults(form, plain))
	for (const [fieldname, value] of Object.entries({ process_name, lot })) if (isEmpty(fieldname, value)) await applySourceChange(fieldname, value)
	if (isEmpty("item", item) && (selectionContext.value.options || []).some((row) => row.item === item)) applyItemChange(item)
	const defaultDeliveryLocation = delivery_location || getDefaultFromSupplier()
	for (const [fieldname, value] of Object.entries({ supplier, delivery_location: defaultDeliveryLocation })) if (isEmpty(fieldname, value)) await changeParty(fieldname, value)
}
function markDirty() { if (!loading.value) dirty.value = true }
function changePlannedEndDate(value) { applyPlannedEndDate(form, value); markDirty() }
function changeSupplier(value) { return changeParty("supplier", value) }
function changeDeliveryLocation(value) { return changeParty("delivery_location", value) }
async function changeParty(partyField, value) {
	if ((value || "") === (form[partyField] || "")) return
	const change = changeWorkOrderParty(form, partyField, value)
	markDirty()
	try { await change }
	catch (reason) { error.value = reason?.message || "Unable to load supplier addresses." }
}
function searchSupplierAddresses(text) { return searchLinkedDocument("Address", "Supplier", form.supplier, text) }
function searchDeliveryAddresses(text) { return searchLinkedDocument("Address", "Supplier", form.delivery_location, text) }
function hasCalculatedWork() { return Boolean(editor.value.calculated_items?.length || deliverableDetails.value.some((group) => group.items?.length) || receivableDetails.value.some((group) => group.items?.length)) }
async function changeSource(fieldname, value) {
	if (saving.value === "source") { queuedSourceChanges.set(fieldname, value); return }
	if ((value || "") === (form[fieldname] || "")) return
	if (hasCalculatedWork()) {
		pendingSourceChange.value = { kind: "source", fieldname, value, label: fieldname === "lot" ? "Lot" : "Process" }
		sourceConfirmVisible.value = true
		return
	}
	await applySourceChange(fieldname, value)
}
async function applySourceChange(fieldname, value) {
	const candidate = { lot: form.lot, process_name: form.process_name, [fieldname]: value }
	saving.value = "source"; error.value = ""
	try {
		let context = { options: [], item_options: [] }
		let folding = false
		if (candidate.lot && candidate.process_name) {
			context = await getWorkOrderSelectionContext(candidate.lot, candidate.process_name)
			folding = isFoldingContext(context)
		} else if (candidate.lot) {
			const lot = await getDoc("SD YRP Lot", candidate.lot)
			folding = isFoldingContext(lot)
			if (lot.item && !folding) context = { options: [{ item: lot.item, production_detail: lot.production_detail }], item_options: [lot.item] }
		}
		form[fieldname] = value
		foldingLot.value = folding
		selectionContext.value = context || {}
		if (!(context.options || []).some((row) => row.item === form.item && row.production_detail === form.production_detail)) { form.item = ""; form.production_detail = "" }
		const item = defaultOption(form.item, context.item_options || [])
		if (!form.item && item) {
			form.item = item
			form.production_detail = (context.options || []).find((option) => option.item === item)?.production_detail || ""
		}
		clearCalculatedRows(); markDirty(); sourceRevision.value += 1
		if (fieldname === "process_name") await prefillProcessDeliveryLocation(form, value, changeDeliveryLocation)
	} catch (reason) { error.value = reason?.message || "Unable to validate this Work Order source."; sourceRevision.value += 1 }
	finally { saving.value = ""; await applyNextSourceChange() }
}
async function applyNextSourceChange() {
	const next = queuedSourceChanges.entries().next().value
	if (!next) return
	queuedSourceChanges.delete(next[0])
	await changeSource(...next)
	if (saving.value !== "source") await applyNextSourceChange()
}
function changeItem(value) {
	if ((value || "") === (form.item || "")) return
	if (hasCalculatedWork()) {
		pendingSourceChange.value = { kind: "item", value, label: "Item" }
		sourceConfirmVisible.value = true
		return
	}
	applyItemChange(value)
}
function applyItemChange(value) {
	const option = (selectionContext.value.options || []).find((row) => row.item === value)
	form.item = option?.item || ""
	form.production_detail = option?.production_detail || ""
	clearCalculatedRows(); markDirty(); sourceRevision.value += 1
}
async function confirmSourceChange() {
	const change = pendingSourceChange.value
	const returnFocusSelector = change?.kind === "item" ? "#field-item-value" : change?.fieldname ? `#field-${change.fieldname}-value` : ""
	pendingSourceChange.value = null
	sourceConfirmVisible.value = false
	if (!change) return
	if (change.kind === "item") applyItemChange(change.value)
	else await applySourceChange(change.fieldname, change.value)
	await restoreSourceFocus(returnFocusSelector)
}
async function restoreSourceFocus(selector) {
	if (!selector || typeof document === "undefined") return
	await nextTick()
	window.requestAnimationFrame(() => window.requestAnimationFrame(() => document.querySelector(selector)?.focus?.()))
}
function sourceConfirmationVisibilityChanged(visible) {
	sourceConfirmVisible.value = visible
	if (visible || !pendingSourceChange.value) return
	pendingSourceChange.value = null
	sourceRevision.value += 1
}
function clearCalculatedRows() { deliverableDetails.value = []; receivableDetails.value = []; editor.value.calculated_items = []; editor.value.calculation_contexts = {} }
function loadFoldingItemSchema(_operation, item) { return getWorkOrderItemSchema(item) }
function searchAllowedItems(text) {
	const needle = String(text || "").toLowerCase()
	return Promise.resolve((selectionContext.value.item_options || []).filter((item) => String(item).toLowerCase().includes(needle)).map((item) => ({ name: item, label: item })))
}
function openCalculation() {
	if (dirty.value) { error.value = "Save the Work Order changes before calculating items."; return }
	actionVisible.value = true
}
async function calculationChanged() { await load() }
async function save(submit) {
	saving.value = submit ? "submit" : "draft"; error.value = ""; saveGeneration += 1
	try {
		const payload = await saveWorkOrder({ ...form, ...(props.isSimpleCutting && !props.name ? { sd_is_simple_cutting: 1 } : {}), deliverable_details: clone(deliverableDetails.value), receivable_details: clone(receivableDetails.value) }, { name: props.name, submit, expectedModified: editor.value.modified })
		const record = payload?.record || {}
		dirty.value = false; allowNavigation = true
		toast.add({ severity: "success", summary: submit ? "Work Order submitted" : "Work Order saved", detail: record.name || "Your changes are saved.", life: 3500 })
		emit("saved", record)
	} catch (reason) { if (!live.handleSaveError(reason)) error.value = reason?.message || "Unable to save this Work Order." }
	finally { saving.value = "" }
}
function requestCancel() { if (!dirty.value) return emit("cancel"); pendingCancel.value = true; discardVisible.value = true }
function keepEditing() { discardVisible.value = false; pendingCancel.value = false; if (pendingNavigation) { pendingNavigation(false); pendingNavigation = null } }
function discardChanges() { discardVisible.value = false; allowNavigation = true; if (pendingCancel.value) { pendingCancel.value = false; emit("cancel"); return } const next = pendingNavigation; pendingNavigation = null; next?.() }
function beforeUnload(event) { if (!dirty.value) return; event.preventDefault(); event.returnValue = "" }
function calculatedRowText(row) { return [row.quantity ?? row.qty, row.uom, row.source_process].filter((value) => value !== undefined && value !== null && value !== "").join(" · ") || "Calculated row" }

onBeforeRouteLeave((_to, _from, next) => { if (allowNavigation || !dirty.value) return next(); pendingNavigation = next; discardVisible.value = true })
onMounted(() => { window.addEventListener("beforeunload", beforeUnload); load() })
onBeforeUnmount(() => { unmounted = true; loadSequence += 1; window.removeEventListener("beforeunload", beforeUnload) })
watch(() => props.name, load)
</script>

<style scoped>
.work-order-editor__header > .work-order-editor__leading { display: flex; min-width: 0; align-items: center; gap: 10px; }
.work-order-editor__identity { display: grid; min-width: 0; gap: 2px; }
.work-order-editor__identity > span { color: var(--erp-text-muted); font-size: var(--erp-font-size-min); font-weight: var(--erp-font-weight-semibold); letter-spacing: .06em; text-transform: uppercase; }
.work-order-editor {
	display: flex;
	width: 100%;
	min-height: calc(100dvh - var(--erp-shell-header-height) - 78px);
	flex-direction: column;
	gap: var(--erp-space-3);
	padding: 0 0 var(--erp-space-4);
	border-color: color-mix(in srgb, var(--erp-border) 84%, var(--erp-surface));
	background: var(--erp-bg);
}
.work-order-editor__section > header span { color: var(--erp-text-muted); font-size: var(--erp-font-size-min); font-weight: 600; letter-spacing: .04em; text-transform: uppercase; }
.work-order-editor__loading, .work-order-editor__body { display: grid; min-width: 0; gap: var(--erp-space-3); }
.work-order-editor__recovery { display: grid; min-height: 220px; place-content: center; justify-items: center; gap: 10px; padding: var(--erp-space-6); color: var(--erp-text-muted); text-align: center; border: 1px dashed var(--erp-border-strong); border-radius: var(--erp-panel-radius); background: var(--erp-surface); }
.work-order-editor__recovery > i { color: var(--erp-danger); font-size: var(--erp-font-size-title); }.work-order-editor__recovery > div { display: grid; gap: 4px; }.work-order-editor__recovery strong { color: var(--erp-text); }.work-order-editor__recovery span { max-width: 520px; font-size: var(--erp-font-size-caption); }
.work-order-editor__section { display: grid; gap: var(--erp-space-3); padding: clamp(14px, 1.4vw, 22px); border: 1px solid var(--erp-border); border-radius: var(--erp-panel-radius); background: var(--erp-surface); box-shadow: var(--erp-shadow-card); }
.work-order-editor__section > header { display: flex; align-items: end; justify-content: space-between; gap: 12px; }
.work-order-editor__section h2 { margin: 0; color: var(--erp-text); font-size: var(--erp-font-size-section); }
.work-order-editor__section small { color: var(--erp-text-muted); font-size: var(--erp-font-size-min); }
.work-order-editor__document-fields { display: grid; grid-template-columns: minmax(180px, 1.15fr) minmax(150px, .8fr) minmax(190px, 1fr) minmax(180px, .9fr); align-items: end; gap: 12px 16px; }
.work-order-editor__card-grid { display: grid; min-width: 0; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--erp-space-3); }
.work-order-editor__entry-card { min-width: 0; align-content: start; box-shadow: var(--erp-shadow-card); }
.work-order-editor__rework-card, .work-order-editor__dimensions-card { grid-column: 1 / -1; }
.work-order-editor__fields, .work-order-editor__dimensions { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); align-items: end; gap: 12px 14px; }
.work-order-editor__control { display: grid; min-width: 0; gap: 6px; color: var(--erp-text); font-size: var(--erp-font-size-caption); font-weight: 600; }
.work-order-editor__control > span, .work-order-editor__identity > span, .work-order-editor__facts span { color: var(--erp-text-muted); font-size: var(--erp-font-size-min); font-weight: 600; letter-spacing: .035em; text-transform: uppercase; }
.work-order-editor__identity { display: grid; min-height: var(--erp-control-height); align-content: center; gap: 4px; padding: 7px 11px; border: 1px solid var(--erp-border); border-radius: var(--erp-control-radius); background: var(--erp-surface-soft); }
.work-order-editor__identity strong { display: flex; min-width: 0; align-items: center; gap: 7px; color: var(--erp-text); font-size: var(--erp-font-size-caption); }
.work-order-editor__identity strong i { color: var(--erp-accent); font-size: var(--erp-font-size-table); }
.work-order-editor__quantity strong { color: var(--erp-accent-dark); font-size: var(--erp-font-size-section); font-variant-numeric: tabular-nums; }
.work-order-editor__quantity small { line-height: 1.2; }
.work-order-editor__facts { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 1px; overflow: hidden; border: 1px solid var(--erp-border); border-radius: var(--erp-control-radius); background: var(--erp-border); }
.work-order-editor__facts > div { display: grid; min-width: 0; gap: 5px; padding: 12px 14px; background: var(--erp-surface-soft); }
.work-order-editor__facts strong { overflow: hidden; color: var(--erp-text); font-size: var(--erp-font-size-caption); text-overflow: ellipsis; white-space: nowrap; }
.work-order-editor__dimensions { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.work-order-editor__check { display: flex; min-height: var(--erp-control-height); align-items: center; gap: 8px; color: var(--erp-text); font-size: var(--erp-font-size-caption); font-weight: 600; }
.work-order-editor__date-control { min-height: 42px; padding: 0 11px; border: 1px solid var(--erp-border); border-radius: var(--erp-control-radius); background: var(--erp-surface-soft); }
.work-order-editor__comments { display: grid; grid-column: span 2; gap: 6px; color: var(--erp-text); font-size: var(--erp-font-size-caption); font-weight: 600; }
.work-order-editor__calculated { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; }
.work-order-editor__calculated > div { display: grid; gap: 3px; padding: 9px 11px; border-left: 3px solid color-mix(in srgb, var(--erp-accent) 58%, var(--erp-surface)); background: var(--erp-surface-soft); border-radius: 0 var(--erp-control-radius) var(--erp-control-radius) 0; }
.work-order-editor__calculated strong { overflow: hidden; font-size: var(--erp-font-size-caption); text-overflow: ellipsis; white-space: nowrap; }
.work-order-editor__calculated span { color: var(--erp-text-muted); font-size: var(--erp-font-size-min); }
.work-order-editor__matrix-prompt { display: flex; min-height: 82px; align-items: center; gap: 12px; padding: 14px 16px; color: var(--erp-text-muted); border: 1px dashed var(--erp-border-strong); border-radius: var(--erp-panel-radius); background: color-mix(in srgb, var(--erp-surface-soft) 78%, var(--erp-surface)); }
.work-order-editor__matrix-prompt > i { display: grid; width: 38px; height: 38px; flex: 0 0 auto; color: var(--erp-accent); background: var(--erp-accent-soft); border-radius: var(--erp-control-radius); place-items: center; }
.work-order-editor__matrix-prompt > div { display: grid; gap: 3px; }
.work-order-editor__matrix-prompt strong { color: var(--erp-text); font-size: var(--erp-font-size-body); }
.work-order-editor__matrix-prompt span { font-size: var(--erp-font-size-caption); }
.work-order-editor__discard-copy { margin: 0; color: var(--erp-text-muted); line-height: 1.5; }
@media (max-width: 1180px) { .work-order-editor__document-fields { grid-template-columns: repeat(2, minmax(0, 1fr)); } .work-order-editor__card-grid { grid-template-columns: 1fr; } .work-order-editor__rework-card, .work-order-editor__dimensions-card { grid-column: auto; } }
@media (max-width: 900px) { .work-order-editor__dimensions { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 620px) { .work-order-editor__identity > span { display: none; } .work-order-editor__section { padding: var(--erp-space-3); } .work-order-editor__section > header small { display: none; } .work-order-editor__document-fields { grid-template-columns: 1fr 1fr; gap: 10px; } .work-order-editor__document-fields > .work-order-editor__control, .work-order-editor__document-fields > .work-order-editor__date-field { grid-column: 1 / -1; } .work-order-editor__fields { grid-template-columns: repeat(2, minmax(0, 1fr)); } .work-order-editor__fields > :not(.work-order-editor__schedule-field) { grid-column: 1 / -1; } .work-order-editor__schedule-field :deep(.p-datepicker-input) { min-width: 0; padding-inline: 8px; } .work-order-editor__schedule-field :deep(.p-datepicker-dropdown) { width: 40px; min-width: 40px; } .work-order-editor__dimensions, .work-order-editor__calculated, .work-order-editor__facts { grid-template-columns: 1fr; } .work-order-editor__comments { grid-column: auto; } }
</style>
