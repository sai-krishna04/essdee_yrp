<template>
	<DepartmentPage
		title="Reports"
		back-to="/cutting"
		back-label="Cutting"
		:show-title="false"
		flat
		full-width
		inline-navigation
	>
		<section class="cutting-reports erp-workspace" aria-label="Reports">
			<div class="compacting-reports-nav">
				<InlinePageNavigation title-target="compacting-reports-title" />
				<h1 id="compacting-reports-title" class="compacting-reports-title">Reports</h1>
			</div>
			<div v-if="loadingPermissions" class="report-permission-loading"><Skeleton height="3rem" /><Skeleton height="14rem" /></div>
			<WorkspaceLoadError v-else-if="permissionError" title="Reports could not be loaded" :message="permissionError" :loading="loadingPermissions" @retry="load" />
			<ReportWorkspace v-else-if="visibleTabs.length" :reports="visibleTabs" label="Compacting reports" storage-key="compacting-reports" keep-alive />
			<Message v-else severity="warn" :closable="false">You do not have permission to view these reports.</Message>
		</section>
	</DepartmentPage>
</template>

<script setup>
import Message from "primevue/message"
import Skeleton from "primevue/skeleton"
import { computed, onMounted, ref } from "vue"

import { getCuttingReportPermissions } from "../../../api/cuttingReports.js"
import DepartmentPage from "../../../components/DepartmentPage.vue"
import WorkspaceLoadError from "../../../components/common/WorkspaceLoadError.vue"
import InlinePageNavigation from "../../../components/navigation/InlinePageNavigation.vue"
import ReportWorkspace from "../../../components/reports/ReportWorkspace.vue"
import SimpleProcessPendingReport from "../simple/SimpleProcessPendingReport.vue"
import SimpleStockBalanceReport from "../simple/SimpleStockBalanceReport.vue"

const COMPACTING_REPORT_TABS = [
	{ value: "stock-balance", label: "Stock Balance", icon: "pi pi-warehouse", component: SimpleStockBalanceReport },
	{ value: "process-pending", label: "Process Pending", icon: "pi pi-clock", component: SimpleProcessPendingReport },
]

const loadingPermissions = ref(true)
const permissionError = ref("")
const reportPermissions = ref({})

const visibleTabs = computed(() => COMPACTING_REPORT_TABS.filter((tab) => reportPermissions.value[tab.value]))

async function load() {
	loadingPermissions.value = true
	permissionError.value = ""
	try {
		reportPermissions.value = await getCuttingReportPermissions() || {}
	} catch (reason) {
		reportPermissions.value = {}
		permissionError.value = reason?.message || "Unable to load report permissions."
	} finally {
		loadingPermissions.value = false
	}
}

onMounted(load)
</script>

<style scoped>
.cutting-reports {
	width: 100%;
	min-width: 0;
	padding: var(--erp-space-2) 0 var(--erp-space-5);
}

.report-permission-loading {
	display: grid;
	gap: 10px;
}

.compacting-reports-nav {
	display: flex;
	align-items: center;
	gap: 12px;
	margin-bottom: var(--erp-space-2);
}

.compacting-reports-title {
	margin: 0;
	font-size: 18px;
}
</style>
