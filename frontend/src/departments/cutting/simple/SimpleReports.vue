<template>
	<DepartmentPage
		title="Simple Report"
		back-to="/cutting"
		back-label="Cutting"
		:show-title="false"
		flat
		full-width
		inline-navigation
	>
		<section class="cutting-reports erp-workspace" aria-label="Simple Cutting Reports">
			<div class="simple-reports-nav">
				<InlinePageNavigation title-target="simple-reports-title" />
				<h1 id="simple-reports-title" class="simple-reports-title">Simple Report</h1>
			</div>
			<div v-if="loadingPermissions" class="report-permission-loading"><Skeleton height="3rem" /><Skeleton height="14rem" /></div>
			<WorkspaceLoadError v-else-if="permissionError" title="Reports could not be loaded" :message="permissionError" :loading="loadingPermissions" @retry="load" />
			<ReportWorkspace v-else-if="visibleTabs.length" :reports="visibleTabs" label="Simple Cutting reports" storage-key="simple-cutting" keep-alive />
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
import InlinePageNavigation from "../../../components/navigation/InlinePageNavigation.vue"
import WorkspaceLoadError from "../../../components/common/WorkspaceLoadError.vue"
import DeskBackedReport from "../../../components/reports/DeskBackedReport.vue"
import ReportWorkspace from "../../../components/reports/ReportWorkspace.vue"
import { cuttingReportTabs } from "../../departmentReports.js"
import CuttingDetailReport from "../reports/CuttingDetailReport.vue"
import DailyCutSheetReport from "../reports/DailyCutSheetReport.vue"
import DailyProductionReport from "../reports/DailyProductionReport.vue"
import MultiCCRReport from "../reports/MultiCCRReport.vue"
import SimpleCutterSalaryReport from "./SimpleCutterSalaryReport.vue"
import SimpleProcessPendingReport from "./SimpleProcessPendingReport.vue"
import SimpleStockBalanceReport from "./SimpleStockBalanceReport.vue"

const loadingPermissions = ref(true)
const permissionError = ref("")
const reportPermissions = ref({})
const COMPONENTS = {
	"stock-balance": SimpleStockBalanceReport,
	"process-pending": SimpleProcessPendingReport,
	"cutter-salary": SimpleCutterSalaryReport,
	"daily-production": DailyProductionReport,
	"daily-cut-sheet": DailyCutSheetReport,
	"multi-ccr": MultiCCRReport,
	"cutting-detail": CuttingDetailReport,
}
const visibleTabs = computed(() => {
	const tabs = cuttingReportTabs(reportPermissions.value).map((tab) => ({ ...tab, component: COMPONENTS[tab.value] || DeskBackedReport }))
	// Place Stock Balance, Process Pending and Cutter Salary first in Simple Report.
	const priority = ["stock-balance", "process-pending", "cutter-salary"]
	const primary = priority.flatMap((key) => tabs.filter((tab) => tab.value === key))
	const rest = tabs.filter((tab) => !priority.includes(tab.value))
	return [...primary, ...rest]
})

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

.simple-reports-nav {
	display: flex;
	align-items: center;
	gap: 12px;
	margin-bottom: var(--erp-space-2);
}

.simple-reports-title {
	margin: 0;
	font-size: 18px;
}
</style>
