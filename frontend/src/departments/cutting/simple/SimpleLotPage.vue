<template>
	<DepartmentPage title="Lot" back-to="/cutting/simple-lots" back-label="Lots" :show-title="false" flat full-width inline-navigation>
		<section class="simple-page erp-workspace" aria-label="Simple cutting lot">
			<InlinePageNavigation v-if="!lot" show-document-navigation doctype="SD YRP Lot" navigation-scope="simple_lots" :current-name="String(route.params.lot || '')" document-label="Lot" title-target="simple-lot-title" />
			<ListPageSkeleton v-if="loading && !lot" />
			<WorkspaceLoadError v-else-if="error && !lot" :message="error" :loading="loading" @retry="load" />
			<template v-else-if="lot">
				<header class="simple-head">
					<div class="simple-head__leading">
						<InlinePageNavigation show-document-navigation doctype="SD YRP Lot" navigation-scope="simple_lots" :current-name="lot.lot" document-label="Lot" title-target="simple-lot-title" />
						<div>
							<p class="simple-head__eyebrow">Cutting · Lot</p>
							<h1 id="simple-lot-title">{{ lot.lot }}</h1>
							<p>{{ lot.item }}<template v-if="lot.production_detail"> · <code>{{ lot.production_detail }}</code></template></p>
						</div>
					</div>
					<div class="simple-head__actions">
						<Button v-if="permissions.can_create_work_order" label="Create Work Order" icon="pi pi-plus" size="small" @click="createVisible = true" />
						<DocumentStatusBadge :label="lot.status" :tone="lotStatusTone(lot.status)" />
					</div>
				</header>
				<Tabs v-model:value="activeTab" class="erp-tabs">
					<TabList>
						<Tab value="order">Order</Tab>
						<Tab v-if="permissions.can_entry" value="entry">Make Entry</Tab>
						<Tab value="entries">Entries <span class="simple-count">{{ activeEntries }}</span></Tab>
						<Tab value="summary">Summary</Tab>
						<Tab value="work-orders">Work Orders <span class="simple-count">{{ (lot.simple_work_orders || []).length }}</span></Tab>
					</TabList>
					<TabPanels>
						<TabPanel value="order">
							<div class="simple-info-cards">
								<div v-for="card in infoCards" :key="card.label" class="simple-info-card"><span>{{ card.label }}</span><strong>{{ card.value || "—" }}</strong></div>
							</div>
							<div class="simple-section-head"><h2>Piece order</h2><span>Pieces per colour × size, with cut qty (complete garments) beside</span></div>
							<SimpleQuantityGrid :sizes="lot.sizes" :rows="lot.order?.rows || []" :totals="lot.order?.totals" show-cut />
						</TabPanel>
						<TabPanel v-if="permissions.can_entry" value="entry">
							<section class="erp-card simple-entry-card">
								<div class="simple-entry-card__head"><h2>New cutting entry</h2><Button label="New Entry" icon="pi pi-plus" :disabled="!hasOpenWorkOrder" @click="entryVisible = true" /></div>
								<div class="simple-actions"><SimpleWorkOrderChip v-for="row in lot.work_orders || []" :key="row.name" :work-order="row" /></div>
							</section>
							<div class="simple-section-head"><h2>Balance to cut</h2></div>
							<SimpleQuantityGrid :sizes="lot.sizes" :rows="balanceRows" />
						</TabPanel>
						<TabPanel value="entries"><SimpleEntriesTable :entries="lot.entries || []" @changed="apply" /></TabPanel>
						<TabPanel value="work-orders"><SimpleLotWorkOrders :lot="lot.lot" :work-orders="lot.simple_work_orders || []" @changed="load" /></TabPanel>
						<TabPanel value="summary"><SimpleLotSummary :lot="lot" @transfer="transferVisible = true" @close="openClose" /></TabPanel>
					</TabPanels>
				</Tabs>
				<SimpleEntryDialog v-model:visible="entryVisible" :lot="lot" @saved="entrySaved" />
				<SimpleProcessWorkOrderDialog v-model:visible="createVisible" :lot="lot.lot" :default-from-location="defaultFromLocation" @created="workOrderCreated" />
				<SimpleLotTransferDialog v-model:visible="transferVisible" :lot="lot" @saved="apply" />
				<SimpleCloseDialog v-model:visible="closeVisible" :work-order="closeWorkOrder" :deliverables="lot.close?.[closeWorkOrder] || []" @saved="apply" />
			</template>
		</section>
	</DepartmentPage>
</template>

<script setup>
import Button from "primevue/button"
import Tab from "primevue/tab"
import TabList from "primevue/tablist"
import TabPanel from "primevue/tabpanel"
import TabPanels from "primevue/tabpanels"
import Tabs from "primevue/tabs"
import { useToast } from "primevue/usetoast"
import { computed, ref, watch } from "vue"
import { useRoute, useRouter } from "vue-router"

import { getSimpleLot } from "../../../api/simpleCutting.js"
import DepartmentPage from "../../../components/DepartmentPage.vue"
import InlinePageNavigation from "../../../components/navigation/InlinePageNavigation.vue"
import ListPageSkeleton from "../../../components/common/ListPageSkeleton.vue"
import WorkspaceLoadError from "../../../components/common/WorkspaceLoadError.vue"
import DocumentStatusBadge from "../../../components/documents/DocumentStatusBadge.vue"
import SimpleCloseDialog from "./SimpleCloseDialog.vue"
import SimpleEntriesTable from "./SimpleEntriesTable.vue"
import SimpleEntryDialog from "./SimpleEntryDialog.vue"
import SimpleLotSummary from "./SimpleLotSummary.vue"
import SimpleLotWorkOrders from "./SimpleLotWorkOrders.vue"
import SimpleLotTransferDialog from "./SimpleLotTransferDialog.vue"
import SimpleQuantityGrid from "./SimpleQuantityGrid.vue"
import SimpleProcessWorkOrderDialog from "./SimpleProcessWorkOrderDialog.vue"
import SimpleWorkOrderChip from "./SimpleWorkOrderChip.vue"
import { balanceToCut, lotStatusTone } from "./simpleCutting.js"
import "./simple.css"

const route = useRoute()
const router = useRouter()
const toast = useToast()
const lot = ref(null)
const loading = ref(true)
const error = ref("")
const activeTab = ref(route.query.tab || "order")
const entryVisible = ref(false)
const transferVisible = ref(false)
const createVisible = ref(false)
const closeVisible = ref(false)
const closeWorkOrder = ref("")

const permissions = computed(() => lot.value?.permissions || {})
const defaultFromLocation = computed(() => (lot.value?.work_orders || []).find((row) => row.supplier)?.supplier || "")
const activeEntries = computed(() => (lot.value?.entries || []).filter((entry) => entry.status !== "Cancelled").length)
const hasOpenWorkOrder = computed(() => (lot.value?.work_orders || []).some((row) => (row.open_status || "Open") === "Open"))
const balanceRows = computed(() => balanceToCut(lot.value?.order))
const panelsText = computed(() => (lot.value?.panels || []).map((row) => (Number(row.quantity) > 1 ? `${row.panel} ×${row.quantity}` : row.panel)).join(", "))
const infoCards = computed(() => [
	{ label: "Item", value: lot.value?.item },
	{ label: "IPD", value: lot.value?.production_detail },
	{ label: "Panels", value: panelsText.value },
	{ label: "Cutting location", value: [...new Set((lot.value?.work_orders || []).map((row) => row.cutting_location).filter(Boolean))].join(", ") },
])

async function load() {
	loading.value = true
	error.value = ""
	try {
		lot.value = await getSimpleLot(route.params.lot)
	} catch (reason) {
		error.value = reason?.message || "Unable to load the lot."
	} finally {
		loading.value = false
	}
}

function apply(payload) {
	if (payload) lot.value = payload
	else load()
}

function entrySaved(payload, workOrder) {
	apply(payload)
	const latest = payload?.entries?.find((row) => row.work_order === workOrder)
	toast.add({ severity: "success", summary: latest ? `Lay ${latest.lay_no} saved` : "Entry saved", life: 4000 })
	activeTab.value = "entries"
}

async function workOrderCreated(result) {
	if (result?.delivery_challan) {
		return router.push({
			name: "cutting-delivery-challan",
			params: { deliveryChallanId: result.delivery_challan },
		})
	}
	await load()
	activeTab.value = "work-orders"
}

function openClose(workOrder) {
	closeWorkOrder.value = workOrder
	closeVisible.value = true
}

watch(() => route.params.lot, (value) => { if (value) load() }, { immediate: true })
</script>

<style scoped>
.simple-count { display: inline-flex; min-width: 20px; justify-content: center; margin-left: 6px; padding: 0 6px; background: var(--erp-surface-muted); border-radius: var(--erp-pill-radius); font-size: var(--erp-font-size-min); }
.simple-info-cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 12px; }
.simple-info-card { display: grid; gap: 4px; padding: 12px 14px; background: var(--erp-surface); border: 1px solid var(--erp-border); border-radius: var(--erp-panel-radius); }
.simple-info-card span { color: var(--erp-text-muted); font-size: var(--erp-font-size-min); font-weight: 700; text-transform: uppercase; }
.simple-entry-card { display: grid; gap: 12px; padding: 16px; }
.simple-entry-card__head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.simple-entry-card__head h2 { margin: 0; font-size: 16px; }
.simple-head__actions { display: flex; align-items: center; gap: 10px; }
:deep(.p-tabpanel) { display: grid; gap: var(--erp-space-3); }
</style>
