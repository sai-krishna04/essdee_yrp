<template>
	<DepartmentPage title="Cutting DC" back-to="/cutting" back-label="Cutting" :show-title="false" flat full-width inline-navigation>
		<div class="cutting-list erp-workspace">
			<WorkspaceLoadError v-if="loadError" :message="loadError" :loading="loadingUsers" @retry="load" />
			<ListView
				v-else
				:key="listVersion"
				:can-read="!loadingUsers"
				doctype="YRP Work Order"
				title="Cutting DC"
				subtitle="Lots sent for cutting. Add Lot creates the Work Order and its DC together."
				search-placeholder="Search Work Orders…"
				name-column-label="Work Order"
				row-mark="WO"
				min-table-width="1040px"
				:filters="filters"
				:default-columns="defaultColumns"
				:extra-fields="['process_cost']"
				:column-labels="{ supplier: 'To', sd_process_cost_pending: 'Process Cost' }"
				default-order-by="creation desc"
				viewport-bounded
				clickable
				@row-click="openWorkOrder"
			>
				<template #toolbar-actions>
					<Button class="list-primary-action" label="Add Lot" icon="pi pi-plus" @click="adding = true" />
				</template>
				<template #cell-sd_process_cost_pending="{ value, row }">
					<DocumentStatusBadge v-if="Number(value)" label="Process Cost Pending" />
					<template v-else>{{ row.process_cost || "—" }}</template>
				</template>
			</ListView>
		</div>
		<CompactingAddLotDialog v-model:visible="adding" @created="handleCreated" />
	</DepartmentPage>
</template>

<script setup>
import Button from "primevue/button"
import { computed, onMounted, ref } from "vue"
import { useRouter } from "vue-router"

import { getCompactingUsers } from "../../../api/compacting.js"
import DepartmentPage from "../../../components/DepartmentPage.vue"
import ListView from "../../../components/common/ListView.vue"
import WorkspaceLoadError from "../../../components/common/WorkspaceLoadError.vue"
import DocumentStatusBadge from "../../../components/documents/DocumentStatusBadge.vue"
import { openListDocument } from "../../../router/listDocumentNavigation.js"
import CompactingAddLotDialog from "./CompactingAddLotDialog.vue"
import { compactingWorkOrderFilters } from "./compacting.js"

const router = useRouter()
const users = ref([])
const loadingUsers = ref(true)
const loadError = ref("")
const adding = ref(false)
const listVersion = ref(0)
const defaultColumns = ["wo_date", "lot", "item", "supplier", "sd_process_cost_pending"]
const filters = computed(() => compactingWorkOrderFilters(users.value))

function openWorkOrder(row, snapshot) {
	return openListDocument(router, row, snapshot, { routeName: "cutting-compacting-work-order", paramName: "workOrderId" })
}

function handleCreated(result) {
	listVersion.value += 1
	if (result?.delivery_challan) {
		return router.push({
			name: "cutting-compacting-delivery-challan",
			params: { deliveryChallanId: result.delivery_challan },
		})
	}
}

async function load() {
	loadingUsers.value = true
	loadError.value = ""
	try {
		users.value = (await getCompactingUsers()) || []
	} catch (reason) {
		loadError.value = reason?.message || "Unable to load the Cutting DC page."
	} finally {
		loadingUsers.value = false
	}
}

onMounted(load)
</script>
