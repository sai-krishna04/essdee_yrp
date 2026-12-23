<template>
	<DepartmentPage title="Bulk Work Order" :back-to="listPath" back-label="Bulk Work Orders" :show-title="false" flat full-width inline-navigation>
		<section class="bulk-editor erp-workspace" aria-label="Bulk Work Order" :aria-busy="loading">
			<header class="bulk-editor__header">
				<div class="bulk-editor__identity">
					<InlinePageNavigation title-target="bulk-editor-title" />
					<div><span class="bulk-editor__eyebrow">Bulk Work Order · {{ name || "New" }}</span><h1 id="bulk-editor-title" class="erp-doc-title">{{ heading }}</h1></div>
					<DocumentStatusBadge v-if="!loading" :label="editor.status || 'Draft'" />
				</div>
				<div v-if="!loading && !loadError" class="bulk-editor__actions">
					<template v-if="name && editor.docstatus !== 2">
						<HoverCard v-for="kind in ['deliverables', 'receivables']" :key="kind" :focusable="false" align="right">
							<Button :label="kind === 'deliverables' ? 'Print Deliverables' : 'Print Receivables'" icon="pi pi-print" severity="secondary" outlined :disabled="busy || dirty" @click="print(kind)" />
							<template #card>{{ dirty ? "Save the Bulk Work Order to print it." : kind === "deliverables" ? "Items sent to the supplier, lot by lot." : "Items expected back, lot by lot." }}</template>
						</HoverCard>
					</template>
					<Button v-if="editor.docstatus === 1" label="Common DC Print" icon="pi pi-print" severity="secondary" outlined :disabled="busy" @click="print('challans')" />
					<template v-if="isDraft">
						<DocumentSaveState :saving="saving === 'draft'" :dirty="dirty" :saved-at="savedAt" />
						<Button label="Cancel" icon="pi pi-times" severity="secondary" text :disabled="busy" @click="leave" />
						<Button v-if="canEdit" label="Save Draft" icon="pi pi-save" severity="secondary" outlined :loading="saving === 'draft'" :disabled="busy" @click="save()" />
						<Button v-if="canSubmit" label="Submit" icon="pi pi-check" :loading="saving === 'submit'" :disabled="busy" @click="requestSubmit" />
					</template>
					<Button v-if="editor.permissions?.can_cancel" label="Cancel Document" icon="pi pi-ban" severity="danger" outlined :disabled="busy" @click="confirm = 'cancel'" />
					<Button v-if="editor.permissions?.can_amend" label="Amend" icon="pi pi-copy" severity="secondary" outlined :disabled="busy" @click="confirm = 'amend'" />
				</div>
			</header>

			<WorkspaceLoadError v-if="loadError" :message="loadError" :loading="loading" @retry="load" />
			<div v-else-if="loading" class="bulk-editor__body" role="status" aria-label="Loading Bulk Work Order"><Skeleton height="180px" /><Skeleton height="320px" /></div>
			<div v-else class="bulk-editor__body">
				<BulkSubmitCheck v-if="precheck && isDraft" ref="checkPanel" :problems="problems" :busy="busy" @fix="fix" @submit="requestSubmit" />
				<section v-if="editor.docstatus === 1" class="bulk-editor__banner" role="status"><i class="pi pi-check-circle" aria-hidden="true" /><strong>Submitted · {{ resultSummary(lots) }}</strong><span>Links are on each lot below.</span></section>

				<div class="bulk-editor__grid">
					<section class="bulk-card">
						<header><div><span>Route</span><h2>Supplier</h2></div><small>One job worker receives every lot.</small></header>
						<div class="bulk-card__fields">
							<LinkField :model-value="form.supplier" :value-label="savedTitle('supplier', 'supplier_name')" label="Supplier *" doctype="Supplier" :disabled="locked" :allow-create="false" show-clear class="bulk-card__wide" @update:model-value="changeSupplier" />
							<LinkField v-model="form.supplier_address" label="Supplier Address" doctype="Address" :search-handler="searchSupplierAddresses" :disabled="locked || !form.supplier" show-clear class="bulk-card__wide" @update:model-value="markDirty" />
						</div>
					</section>
					<section class="bulk-card">
						<header><div><span>Source</span><h2>Process &amp; stock location</h2></div><small>Stock is checked and issued from here.</small></header>
						<div class="bulk-card__fields">
							<LinkField :model-value="form.process_name" label="Process *" doctype="YRP Process" :disabled="locked" :allow-create="false" show-clear @update:model-value="changeProcess" />
							<LinkField :model-value="form.source_location" :value-label="savedTitle('source_location', 'source_location_name')" label="Source Stock Location *" doctype="Supplier" :disabled="locked" :allow-create="false" show-clear @update:model-value="changeSource" />
							<LinkField v-model="form.source_warehouse" label="Warehouse" doctype="Warehouse" :filters="{ supplier: form.source_location || '', disabled: 0 }" :disabled="locked || !form.source_location" :allow-create="false" show-clear @update:model-value="markDirty" />
							<div class="bulk-card__readonly"><span>Location Address</span><strong>{{ addressTitle || "—" }}</strong><small v-if="addressLines">{{ addressLines }}</small></div>
						</div>
					</section>
					<section class="bulk-card">
						<header><div><span>Schedule</span><h2>Planning dates</h2></div><small>Copied to every Work Order created.</small></header>
						<div class="bulk-card__fields">
							<DateField v-model="form.wo_date" label="WO Date" required :disabled="locked" @update:model-value="changeWoDate" />
							<DateField v-model="form.planned_start_date" label="Planned Start" required :disabled="locked" @update:model-value="markDirty" />
							<DateField :model-value="form.planned_end_date" label="Planned End" required :disabled="locked" @update:model-value="changePlannedEnd" />
							<DateField v-model="form.expected_delivery_date" label="Expected Delivery" required :disabled="locked" @update:model-value="markDirty" />
						</div>
					</section>
					<section class="bulk-card">
						<header><div><span>Dispatch</span><h2>Delivery Challans</h2></div><small>DCs are created per Work Order on submit.</small></header>
						<div class="bulk-card__fields">
							<label class="bulk-card__toggle bulk-card__wide"><ToggleSwitch v-model="submitChallans" input-id="bulk-submit-dcs" :disabled="locked" /><strong>Submit DCs</strong><small>{{ submitChallans ? "DCs are submitted with the Work Orders" : "DCs stay in Draft" }}</small></label>
							<label class="bulk-card__text bulk-card__wide" for="bulk-vehicle-no"><span>Vehicle No</span><InputText id="bulk-vehicle-no" v-model="form.vehicle_no" :disabled="locked" fluid @input="markDirty" /></label>
							<label class="bulk-card__text bulk-card__wide" for="bulk-supplier-document-no"><span>Supplier Document No</span><InputText id="bulk-supplier-document-no" v-model="form.supplier_document_no" :disabled="locked" fluid @input="markDirty" /></label>
							<label class="bulk-card__text bulk-card__wide" for="bulk-comments"><span>Comments</span><Textarea id="bulk-comments" v-model="form.comments" :disabled="locked" rows="2" auto-resize fluid @input="markDirty" /></label>
						</div>
					</section>
				</div>

				<section class="bulk-card bulk-lots">
					<header>
						<div><span>Lots</span><h2>Lots in this Bulk Work Order</h2></div>
						<div class="bulk-lots__totals"><span>Lots <b>{{ totals.lots }}</b></span><span>Calculated <b>{{ totals.calculated }}/{{ totals.lots }}</b></span><span>Planned <b>{{ plannedText(totals.planned) }}</b></span></div>
					</header>
					<div class="bulk-lots__list">
						<BulkLotRow v-for="(row, index) in lots" :key="row.name || `${row.lot}-${row.production_detail}`" :row="row" :locked="locked" :busy="busy" :flagged="flaggedRows.has(row)" @calculate="openCalculate(row)" @details="openDetails(row)" :dirty="dirty" :printable="Boolean(name) && editor.docstatus !== 2" @print="printLot(row, $event)" @create-cost="openCost(row)" @send="runCostSteps(row, processCostSteps(row, 'Send for Approval'))" @approve="approveRow = row" @remove="removeRow(index)" />
						<Message v-if="!lots.length" severity="info" :closable="false">No lots yet. Add the lots that go to this supplier.</Message>
					</div>
					<HoverCard v-if="!locked" class="bulk-lots__add-wrap" :focusable="false">
						<button type="button" class="bulk-lots__add" :disabled="busy || Boolean(missingHeader.length)" @click="addVisible = true"><i class="pi pi-plus" aria-hidden="true" />Add Lot</button>
						<template #card>{{ missingHeader.length ? `Fill ${missingHeader.join(", ")} first.` : "Adds a row for each Item of the Lot and saves the draft." }}</template>
					</HoverCard>
				</section>
			</div>
		</section>

		<WorkOrderActionPanel v-model:visible="calculation.visible" :mode="calculation.mode" :editor="calculation.editor" :adapter="calculationAdapter" />
		<BulkAddLotDialog v-model:visible="addVisible" :lots="lots" :process-name="form.process_name || ''" @add="addRows" />
		<BulkProcessCostDialog v-model:visible="costVisible" :row="costRow" :header="form" :supplier-name="editor.display?.supplier_name || ''" @saved="costSaved" />
		<BulkLotDetailsDialog v-model:visible="detailsVisible" :bulk-name="name" :row="detailsRow" :process-name="form.process_name || ''" :supplier="editor.display?.supplier_name || form.supplier || ''" />
		<DocumentConfirmationDialog :visible="Boolean(approveRow)" title="Approve Process Cost?" :message="approveMessage" confirm-label="Approve" cancel-label="Keep Pending" severity="primary" :busy="saving === 'cost'" @update:visible="!$event && (approveRow = null)" @confirm="approve" />
		<DocumentConfirmationDialog :visible="confirm === 'submit'" title="Submit Bulk Work Order?" :message="submitSummary(lots, submitChallans)" confirm-label="Submit" cancel-label="Keep Draft" severity="primary" :busy="saving === 'submit'" @update:visible="!$event && (confirm = '')" @confirm="submit" />
		<DocumentConfirmationDialog :visible="confirm === 'cancel'" title="Cancel Bulk Work Order?" message="This cancels every Delivery Challan and Work Order it created. Draft Delivery Challans are deleted." confirm-label="Cancel Document" :busy="saving === 'cancel'" @update:visible="!$event && (confirm = '')" @confirm="cancelDocument" />
		<DocumentConfirmationDialog :visible="confirm === 'amend'" title="Amend Bulk Work Order?" :message="`Create a new draft from ${name}?`" confirm-label="Amend" severity="primary" :busy="saving === 'amend'" @update:visible="!$event && (confirm = '')" @confirm="amend" />
		<DocumentConfirmationDialog :visible="confirm === 'discard'" title="Discard unsaved changes?" message="Your unsaved Bulk Work Order changes will be lost." confirm-label="Discard Changes" cancel-label="Keep Editing" @update:visible="!$event && finishLeave(false)" @confirm="finishLeave(true)" />
		<DocumentErrorDialog :message="error.message" :title="error.title" @dismiss="error.message = ''" />
	</DepartmentPage>
</template>

<script setup>
import Button from "primevue/button"
import InputText from "primevue/inputtext"
import Message from "primevue/message"
import Skeleton from "primevue/skeleton"
import Textarea from "primevue/textarea"
import ToggleSwitch from "primevue/toggleswitch"
import { useToast } from "primevue/usetoast"
import { computed, nextTick, reactive, ref, watch } from "vue"
import { onBeforeRouteLeave, useRoute, useRouter } from "vue-router"

import { amendBulkWorkOrder, getBulkCalculateContext, getBulkLocationDefaults, getBulkWorkOrderEditor, saveBulkWorkOrder } from "../../api/bulkWorkOrder.js"
import { getWorkOrderSelectionContext } from "../../api/fabricStore.js"
import { cancelDoc, searchLinkedDocument } from "../../api/frappe.js"
import { executeProcessCostCommand } from "../../api/merch.js"
import DepartmentPage from "../../components/DepartmentPage.vue"
import DateField from "../../components/common/DateField.vue"
import LinkField from "../../components/common/LinkField.vue"
import WorkspaceLoadError from "../../components/common/WorkspaceLoadError.vue"
import DocumentConfirmationDialog from "../../components/documents/DocumentConfirmationDialog.vue"
import DocumentErrorDialog from "../../components/documents/DocumentErrorDialog.vue"
import DocumentSaveState from "../../components/documents/DocumentSaveState.vue"
import DocumentStatusBadge from "../../components/documents/DocumentStatusBadge.vue"
import InlinePageNavigation from "../../components/navigation/InlinePageNavigation.vue"
import { openPrintUrl } from "../../utils/printUrl.js"
import { getDefaultFromSupplier } from "../../utils/supplierPreference.js"
import WorkOrderActionPanel from "../fabric-store/WorkOrderActionPanel.vue"
import { applyPlannedEndDate } from "../fabric-store/workOrderDates.js"
import BulkAddLotDialog from "./BulkAddLotDialog.vue"
import BulkLotDetailsDialog from "./BulkLotDetailsDialog.vue"
import BulkLotRow from "./BulkLotRow.vue"
import BulkProcessCostDialog from "./BulkProcessCostDialog.vue"
import BulkSubmitCheck from "./BulkSubmitCheck.vue"
import HoverCard from "./HoverCard.vue"
import {
	BULK_WORK_ORDER_DOCTYPE, bulkPrintUrl, lotPrintUrl, lotProblems, lotTotals, missingHeaderFields, newLotRows, plannedText,
	processCostSteps, resultSummary, rowInput, submitSummary, withStoredGarmentQuantities,
} from "./bulkWorkOrder.js"

const props = defineProps({
	listPath: { type: String, required: true },
	routeNames: { type: Object, required: true },
})
const route = useRoute()
const router = useRouter()
const toast = useToast()
const name = computed(() => String(route.params.bulkWorkOrderId || ""))
const editor = ref({})
const form = reactive({})
const lots = ref([])
const sourceAddress = ref("")
const loading = ref(true)
const loadError = ref("")
const saving = ref("")
const savedAt = ref(null)
const dirty = ref(false)
const precheck = ref(false)
const confirm = ref("")
const error = reactive({ title: "", message: "" })
const addVisible = ref(false)
const costVisible = ref(false)
const costRow = ref(null)
const detailsVisible = ref(false)
const detailsRow = ref(null)
const approveRow = ref(null)
const checkPanel = ref(null)
const calculation = reactive({ visible: false, mode: "", editor: {}, row: null })
let leaveNext = null

const isDraft = computed(() => !editor.value.docstatus)
const canEdit = computed(() => Boolean(name.value ? editor.value.permissions?.can_write : editor.value.permissions?.can_create))
const canSubmit = computed(() => Boolean(name.value ? editor.value.permissions?.can_submit : editor.value.permissions?.can_create))
const locked = computed(() => !isDraft.value || !canEdit.value)
const busy = computed(() => loading.value || Boolean(saving.value))
const heading = computed(() => (!isDraft.value ? "Bulk Work Order" : name.value ? "Edit Bulk Work Order" : "New Bulk Work Order"))
const submitChallans = computed({ get: () => Boolean(Number(form.submit_delivery_challans)), set: (value) => { form.submit_delivery_challans = value ? 1 : 0; markDirty() } })
const missingHeader = computed(() => missingHeaderFields(form))
const totals = computed(() => lotTotals(lots.value))
const problems = computed(() => lotProblems(lots.value))
const flaggedRows = computed(() => new Set(precheck.value ? problems.value.map((problem) => problem.row) : []))
const addressTitle = computed(() => sourceAddress.value.split("\n")[0] || form.source_address || "")
const addressLines = computed(() => sourceAddress.value.split("\n").slice(1).filter(Boolean).join(", "))
/** Saved title of a link field while it still holds the saved value. */
function savedTitle(fieldname, displayKey) {
	return form[fieldname] && form[fieldname] === editor.value.values?.[fieldname] ? editor.value.display?.[displayKey] || "" : ""
}
const approveMessage = computed(() => approveRow.value ? `Process Cost ${approveRow.value.process_cost} for ${approveRow.value.lot} · ${form.process_name} · ${editor.value.display?.supplier_name || form.supplier}.` : "")
const calculationAdapter = {
	loadFabricContext: (sourceProcess) => getBulkCalculateContext(form, calculation.row, sourceProcess).then((result) => result?.context),
	submit: async (_mode, payload) => {
		calculation.row.calc_input = JSON.stringify(payload)
		await persist()
		toast.add({ severity: "success", summary: `${calculation.row.lot} calculated.`, life: 2600 })
	},
}

async function load() {
	loading.value = true; loadError.value = ""; precheck.value = false
	try {
		apply(await getBulkWorkOrderEditor(name.value))
		if (!name.value && !form.supplier) {
			const mapped = getDefaultFromSupplier()
			if (mapped) {
				form.supplier = mapped
				const defaults = await getBulkLocationDefaults(mapped).catch(() => null)
				if (form.supplier === mapped && !form.supplier_address && defaults?.address) form.supplier_address = defaults.address
			}
		}
		dirty.value = false
	}
	catch (reason) { loadError.value = reason?.message || "Unable to load the Bulk Work Order." }
	finally { loading.value = false }
}

function apply(payload) {
	editor.value = payload || {}
	for (const key of Object.keys(form)) delete form[key]
	Object.assign(form, editor.value.values || {})
	lots.value = JSON.parse(JSON.stringify(editor.value.lots || []))
	sourceAddress.value = editor.value.display?.source_address || ""
	dirty.value = false
}

function markDirty() { if (!loading.value) dirty.value = true }

/** Saves (and submits when asked) through the server; errors are thrown to the caller. */
async function persist({ submit = false } = {}) {
	const isNew = !name.value
	const payload = await saveBulkWorkOrder({ ...form, lots: lots.value.map(rowInput) }, { name: name.value, submit, expectedModified: editor.value.modified })
	apply(payload)
	savedAt.value = new Date()
	if (isNew) await router.replace({ name: props.routeNames.view, params: { bulkWorkOrderId: payload.name } })
}

async function save(mode = "draft") {
	if (saving.value) return false
	saving.value = mode
	try { await persist(); return true }
	catch (reason) { showError("Bulk Work Order could not be saved", reason); return false }
	finally { saving.value = "" }
}

function showError(title, reason) {
	error.title = title
	error.message = reason?.message || String(reason || title)
}

async function changeSupplier(value) {
	if ((value || "") === (form.supplier || "")) return
	form.supplier = value || ""
	form.supplier_address = ""
	for (const row of lots.value) row.calc_input = null
	markDirty()
	if (value) form.supplier_address = (await getBulkLocationDefaults(value))?.address || ""
}

async function changeSource(value) {
	if ((value || "") === (form.source_location || "")) return
	Object.assign(form, { source_location: value || "", source_warehouse: "", source_address: "" })
	sourceAddress.value = ""
	markDirty()
	if (!value) return
	const defaults = await getBulkLocationDefaults(value) || {}
	Object.assign(form, { source_warehouse: defaults.warehouse || "", source_address: defaults.address || "" })
	sourceAddress.value = defaults.address_display || ""
}

/** A new Process changes each Lot's Item choices, so the rows are rebuilt like the Desk form does. */
async function changeProcess(value) {
	if ((value || "") === (form.process_name || "")) return
	form.process_name = value || ""
	markDirty()
	const lotNames = [...new Set(lots.value.map((row) => row.lot))]
	const rows = []
	for (const lot of value ? lotNames : []) {
		try { rows.push(...newLotRows(rows, lot, (await getWorkOrderSelectionContext(lot, value))?.options || [])) }
		catch (reason) { showError(`Lot ${lot} was removed`, reason) }
	}
	lots.value = rows
}

function changePlannedEnd(value) { applyPlannedEndDate(form, value); markDirty() }

function changeWoDate() { markDirty() }

function searchSupplierAddresses(text) { return searchLinkedDocument("Address", "Supplier", form.supplier, text) }

async function addRows(rows) {
	lots.value.push(...rows)
	markDirty()
	if (rows.length > 1) toast.add({ severity: "info", summary: `Added a row for each of the ${rows.length} Lot fabrics. Remove the ones you do not need.`, life: 4000 })
	await save()
}

function removeRow(index) {
	const [removed] = lots.value.splice(index, 1)
	markDirty()
	toast.add({ severity: "info", summary: `${removed.lot} removed. Save Draft to keep the change.`, life: 2600 })
}

async function openCalculate(row) {
	if (missingHeader.value.length) return showError("Fill the header first", `Fill ${missingHeader.value.join(", ")} before Calculate.`)
	saving.value = "calculate"
	try {
		const result = await getBulkCalculateContext(form, row)
		const fabric = result?.kind === "Fabric"
		const context = fabric ? result.context : withStoredGarmentQuantities(result?.context, row.calc_input)
		Object.assign(calculation, { row, mode: fabric ? "calculate_fabric" : "calculate_garment", editor: { calculation_contexts: { [fabric ? "fabric" : "garment"]: context } }, visible: true })
	} catch (reason) { showError(`Lot ${row.lot} could not be calculated`, reason) }
	finally { saving.value = "" }
}

/** Saved rows are needed by the server preview; the row is found again by Lot and IPD after a save. */
async function savedRow(row) {
	if (!dirty.value && name.value) return row
	const key = `${row.lot}|${row.production_detail}`
	if (!(await save())) return null
	return lots.value.find((other) => `${other.lot}|${other.production_detail}` === key) || null
}

async function openDetails(row) {
	const saved = await savedRow(row)
	if (!saved) return
	detailsRow.value = saved
	detailsVisible.value = true
}

function openCost(row) { costRow.value = row; costVisible.value = true }

async function costSaved(result) {
	toast.add({ severity: "success", summary: `Process Cost ${result.name} is ${result.state}.`, life: 3000 })
	if (result.sendBlocked) showError("Process Cost saved as a Draft", `Process Cost ${result.name} was saved as a Draft. You cannot send it for approval.`)
	await save()
	if (!result.approve) return
	const row = lots.value.find((lot) => lot.process_cost === result.name)
	const steps = row && processCostSteps(row, "Approve")
	if (steps) await runCostSteps(row, steps)
	else showError("Process Cost not approved", `Process Cost ${result.name} was saved as a Draft. You cannot approve it.`)
}

/** Runs the workflow steps the server allowed for this user, then saves so the row shows the new state. */
async function runCostSteps(row, steps) {
	if (!steps?.length || saving.value) return
	saving.value = "cost"
	try {
		let modified = row.process_cost_detail?.modified
		for (const step of steps) modified = (await executeProcessCostCommand(row.process_cost, step, modified))?.record?.modified
		await persist()
		toast.add({ severity: "success", summary: `Process Cost ${row.process_cost} updated.`, life: 2600 })
	} catch (reason) { showError(`Process Cost ${row.process_cost} could not be updated`, reason) }
	finally { saving.value = "" }
}

async function approve() {
	const row = approveRow.value
	await runCostSteps(row, processCostSteps(row, "Approve"))
	approveRow.value = null
}

function fix(problem) {
	const actions = {
		calculate: () => openCalculate(problem.row),
		create_cost: () => openCost(problem.row),
		approve: () => { approveRow.value = problem.row },
		send: () => runCostSteps(problem.row, processCostSteps(problem.row, "Send for Approval")),
	}
	actions[problem.action]?.()
}

async function requestSubmit() {
	if (missingHeader.value.length) return showError("Bulk Work Order is not ready to submit", `Fill ${missingHeader.value.join(", ")}.`)
	if ((dirty.value || !name.value) && !(await save())) return
	precheck.value = true
	if (problems.value.length) {
		await nextTick()
		checkPanel.value?.$el?.scrollIntoView({ behavior: "smooth", block: "start" })
		return
	}
	confirm.value = "submit"
}

async function submit() {
	saving.value = "submit"
	try {
		await persist({ submit: true })
		precheck.value = false
		toast.add({ severity: "success", summary: "Bulk Work Order submitted.", life: 3000 })
	} catch (reason) { showError("Could not submit", reason) }
	finally { saving.value = ""; confirm.value = "" }
}

async function cancelDocument() {
	saving.value = "cancel"
	try {
		await cancelDoc(BULK_WORK_ORDER_DOCTYPE, name.value, editor.value.modified)
		apply(await getBulkWorkOrderEditor(name.value))
		toast.add({ severity: "success", summary: "Bulk Work Order and its Work Orders cancelled.", life: 3000 })
	} catch (reason) { showError("Could not cancel", reason) }
	finally { saving.value = ""; confirm.value = "" }
}

async function amend() {
	saving.value = "amend"
	try {
		const result = await amendBulkWorkOrder(name.value)
		await router.push({ name: props.routeNames.view, params: { bulkWorkOrderId: result.name } })
	} catch (reason) { showError("Could not amend", reason) }
	finally { saving.value = ""; confirm.value = "" }
}

function print(kind) {
	if (!openPrintUrl(bulkPrintUrl(name.value, kind))) showError("Print blocked", "Please enable pop-ups to print.")
}

function printLot(row, kind) {
	if (!openPrintUrl(lotPrintUrl(name.value, row, kind))) showError("Print blocked", "Please enable pop-ups to print.")
}

function leave() { router.push(props.listPath) }

function finishLeave(allowed) {
	confirm.value = ""
	const next = leaveNext
	leaveNext = null
	if (allowed) dirty.value = false
	next?.(allowed)
}

onBeforeRouteLeave((to, _from, next) => {
	if (!dirty.value || to.name === props.routeNames.view) return next()
	leaveNext = next
	confirm.value = "discard"
})

watch(name, (value, previous) => { if (value !== previous && !(previous === "" && editor.value.name === value)) load() })
load()
</script>

<style scoped>
.bulk-editor { display: grid; width: 100%; min-width: 0; gap: var(--erp-space-3); padding: 2px 0 var(--erp-space-5); }
.bulk-editor__header { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; padding-bottom: var(--erp-space-3); border-bottom: 1px solid var(--erp-border); }
.bulk-editor__identity { display: flex; min-width: 0; align-items: center; gap: 12px; }
.bulk-editor__identity > div { display: grid; min-width: 0; gap: 2px; }
.bulk-editor__eyebrow { color: var(--erp-text-muted); font-size: var(--erp-font-size-min); font-weight: var(--erp-font-weight-semibold); letter-spacing: .06em; text-transform: uppercase; }
.bulk-editor__identity h1 { margin: 0; }
.bulk-editor__actions { display: flex; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: 8px; }
.bulk-editor__body { display: grid; min-width: 0; gap: var(--erp-space-3); }
.bulk-editor__banner { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; padding: 12px 16px; color: var(--erp-success-text); border: 1px solid color-mix(in srgb, var(--erp-success) 35%, var(--erp-surface)); border-radius: var(--erp-panel-radius); background: var(--erp-success-soft); }
.bulk-editor__banner span { color: var(--erp-text-secondary); font-size: var(--erp-font-size-caption); }
.bulk-editor__grid { display: grid; min-width: 0; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--erp-space-3); }
.bulk-card { display: grid; min-width: 0; align-content: start; gap: var(--erp-space-3); padding: clamp(14px, 1.4vw, 22px); border: 1px solid var(--erp-border); border-radius: var(--erp-panel-radius); background: var(--erp-surface); box-shadow: var(--erp-shadow-card); }
.bulk-card > header { display: flex; flex-wrap: wrap; align-items: end; justify-content: space-between; gap: 8px 12px; }
.bulk-card > header span { color: var(--erp-text-muted); font-size: var(--erp-font-size-min); font-weight: var(--erp-font-weight-semibold); letter-spacing: .04em; text-transform: uppercase; }
.bulk-card h2 { margin: 0; color: var(--erp-text); font-size: var(--erp-font-size-section); }
.bulk-card > header small { color: var(--erp-text-muted); font-size: var(--erp-font-size-min); }
.bulk-card__fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); align-items: start; gap: 12px 14px; }
.bulk-card__wide { grid-column: 1 / -1; }
.bulk-card__readonly { display: grid; min-width: 0; min-height: var(--erp-control-height); align-content: center; gap: 3px; padding: 7px 11px; border: 1px solid var(--erp-border); border-radius: var(--erp-control-radius); background: var(--erp-surface-soft); }
.bulk-card__readonly > span, .bulk-card__text > span { color: var(--erp-text-muted); font-size: var(--erp-font-size-min); font-weight: var(--erp-font-weight-semibold); letter-spacing: .035em; text-transform: uppercase; }
.bulk-card__readonly strong { overflow: hidden; color: var(--erp-text); font-size: var(--erp-font-size-caption); text-overflow: ellipsis; white-space: nowrap; }
.bulk-card__readonly small { color: var(--erp-text-muted); font-size: var(--erp-font-size-min); }
.bulk-card__toggle { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; padding: 10px 12px; border: 1px solid var(--erp-border); border-radius: var(--erp-control-radius); background: var(--erp-surface-soft); }
.bulk-card__toggle small { margin-left: auto; color: var(--erp-text-muted); font-size: var(--erp-font-size-min); }
.bulk-card__text { display: grid; gap: 6px; }
.bulk-lots__totals { display: flex; flex-wrap: wrap; gap: 6px 18px; }
.bulk-lots__totals span { color: var(--erp-text-muted); font-size: var(--erp-font-size-min); font-weight: var(--erp-font-weight-semibold); letter-spacing: .04em; text-transform: uppercase; }
.bulk-lots__totals b { color: var(--erp-text); font-variant-numeric: tabular-nums; }
.bulk-lots__list { display: grid; min-width: 0; gap: 10px; }
.bulk-lots__add-wrap { display: flex; width: 100%; }
.bulk-lots__add-wrap :deep(.bulk-hover__trigger) { width: 100%; }
.bulk-lots__add { display: flex; width: 100%; min-height: 46px; align-items: center; justify-content: center; gap: 8px; color: var(--erp-accent-dark); font: inherit; font-weight: var(--erp-font-weight-semibold); border: 1px dashed var(--erp-border-strong); border-radius: var(--erp-control-radius); background: transparent; cursor: pointer; }
.bulk-lots__add:hover:not(:disabled) { background: var(--erp-accent-soft); }
.bulk-lots__add:disabled { color: var(--erp-text-muted); cursor: not-allowed; }
.bulk-lots__add:focus-visible { box-shadow: var(--erp-focus-ring); outline: none; }
@media (max-width: 1000px) { .bulk-editor__grid { grid-template-columns: 1fr; } }
@media (max-width: 620px) {
	.bulk-card__fields { grid-template-columns: 1fr; }
	.bulk-card > header small { display: none; }
	.bulk-editor__actions { justify-content: flex-start; }
	.bulk-editor__actions :deep(.p-button) { min-height: 40px; }
}
</style>
