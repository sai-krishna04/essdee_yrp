<template>
	<DepartmentPage title="Work Order" back-to="/cutting" back-label="Cutting" :show-title="false" flat full-width inline-navigation>
		<section class="simple-page erp-workspace" aria-label="Cutting work orders">
			<InlinePageNavigation :show-document-navigation="false" />
			<ListPageSkeleton v-if="loading" />
			<WorkspaceLoadError v-else-if="error" :message="error" :loading="loading" @retry="load" />
			<ListView
				v-else
				doctype="YRP Work Order"
				title="Work Order"
				eyebrow="Cutting"
				:subtitle="subtitle"
				search-placeholder="Search Work Orders…"
				name-column-label="Work Order"
				row-mark="WO"
				min-table-width="1040px"
				status-field="status"
				:status-options="WORK_ORDER_STATUS_OPTIONS"
				:default-columns="WORK_ORDER_DEFAULT_COLUMNS"
				:column-labels="WORK_ORDER_COLUMN_LABELS"
				:filters="filters"
				viewport-bounded
				clickable
				@row-click="openWorkOrder"
			>
				<template #toolbar-actions>
					<Button label="New Work Order" icon="pi pi-plus" @click="newWorkOrder" />
				</template>
				<template #cell-status="{ value }">
					<DocumentStatusBadge :label="value || 'Draft'" />
				</template>
			</ListView>
		</section>
	</DepartmentPage>
</template>

<script setup>
import Button from "primevue/button"
import { computed, onMounted, ref } from "vue"
import { useRoute, useRouter } from "vue-router"

import { getSimpleWorkOrders } from "../../../api/simpleCutting.js"
import DepartmentPage from "../../../components/DepartmentPage.vue"
import ListPageSkeleton from "../../../components/common/ListPageSkeleton.vue"
import ListView from "../../../components/common/ListView.vue"
import WorkspaceLoadError from "../../../components/common/WorkspaceLoadError.vue"
import DocumentStatusBadge from "../../../components/documents/DocumentStatusBadge.vue"
import InlinePageNavigation from "../../../components/navigation/InlinePageNavigation.vue"
import { openListDocument } from "../../../router/listDocumentNavigation.js"
import { stageNewDocumentDefaults } from "../../../utils/newDocumentDefaults.js"
import { WORK_ORDER_COLUMN_LABELS, WORK_ORDER_DEFAULT_COLUMNS, WORK_ORDER_STATUS_OPTIONS } from "../../fabric-store/workOrderListColumns.js"
import { newWorkOrderDefaults, simpleWorkOrderFilters } from "./simpleCutting.js"
import "./simple.css"

const route = useRoute()
const router = useRouter()
const workOrders = ref([])
const units = ref([])
const loading = ref(true)
const error = ref("")

const unitNames = computed(() => units.value.map((unit) => unit.supplier_name || unit.name).join(", "))
const subtitle = computed(() => `Simple Cutting units${unitNames.value ? ` (${unitNames.value})` : ""}.`)
const filters = computed(() => simpleWorkOrderFilters(workOrders.value))

function openWorkOrder(row, snapshot) {
	return openListDocument(router, row, snapshot, { routeName: "cutting-work-order", paramName: "workOrderId" })
}

function newWorkOrder() {
	stageNewDocumentDefaults("YRP Work Order", newWorkOrderDefaults(units.value), route.fullPath)
	router.push({ name: "cutting-work-order-new" })
}

async function load() {
	loading.value = true
	error.value = ""
	try {
		const result = await getSimpleWorkOrders("")
		workOrders.value = result?.work_orders || []
		units.value = result?.suppliers || []
	} catch (reason) {
		error.value = reason?.message || "Unable to load work orders."
	} finally {
		loading.value = false
	}
}

onMounted(load)
</script>
