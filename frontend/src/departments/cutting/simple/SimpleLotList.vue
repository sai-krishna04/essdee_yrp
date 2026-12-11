<template>
	<DepartmentPage title="Lot" back-to="/cutting" back-label="Cutting" :show-title="false" flat full-width inline-navigation>
		<section class="simple-page erp-workspace" aria-label="Simple cutting lots">
			<header class="simple-head">
				<div class="simple-head__title">
					<InlinePageNavigation title-target="simple-lots-title" />
					<div>
						<p class="simple-head__eyebrow">Cutting</p>
						<h1 id="simple-lots-title">Lot</h1>
						<p>Lots with a submitted cutting Work Order at a Simple Cutting unit.</p>
					</div>
				</div>
				<Button label="Add Lot" icon="pi pi-plus" size="small" @click="addLotVisible = true" />
			</header>
			<label class="simple-search">
				<i class="pi pi-search" aria-hidden="true" />
				<InputText v-model="search" placeholder="Search lot or item" aria-label="Search lot or item" />
			</label>
			<ListPageSkeleton v-if="loading && !lots.length" />
			<WorkspaceLoadError v-else-if="error" :message="error" :loading="loading" @retry="load" />
			<div v-else-if="!lots.length" class="erp-empty-state"><i class="pi pi-box" aria-hidden="true" /><strong>No lots</strong><span>No lot has a cutting Work Order at a Simple Cutting unit.</span></div>
			<div v-else class="erp-table-wrap">
				<table class="erp-data-table simple-table">
					<thead>
						<tr><th>Lot</th><th>Item</th><th>Cutting WO</th><th class="erp-number">Ordered pcs</th><th class="erp-number">Cut pcs</th><th>Last entry</th><th>Status</th></tr>
					</thead>
					<tbody>
						<tr v-for="(row, index) in lots" :key="row.lot" class="simple-row--link" @click="open(index)">
							<td><RouterLink :to="lotRoute(row.lot)" @click="follow($event, index)">{{ row.lot }}</RouterLink></td>
							<td>{{ row.item }}</td>
							<td>{{ (row.work_orders || []).join(", ") || "—" }}</td>
							<td class="erp-number">{{ formatNumber(row.order_qty) }}</td>
							<td class="erp-number">{{ formatNumber(row.cut_qty) }}</td>
							<td>{{ formatDisplayDate(row.last_entry_date) }}</td>
							<td><DocumentStatusBadge :label="row.status" :tone="lotStatusTone(row.status)" /></td>
						</tr>
					</tbody>
				</table>
			</div>
		</section>
		<SimpleAddLotDialog v-model:visible="addLotVisible" :units="units" @created="open" />
	</DepartmentPage>
</template>

<script setup>
import Button from "primevue/button"
import InputText from "primevue/inputtext"
import { onMounted, ref, watch } from "vue"
import { useRoute, useRouter } from "vue-router"

import { getSimpleLots } from "../../../api/simpleCutting.js"
import DepartmentPage from "../../../components/DepartmentPage.vue"
import InlinePageNavigation from "../../../components/navigation/InlinePageNavigation.vue"
import { openListDocument } from "../../../router/listDocumentNavigation.js"
import { LISTED_MODIFIED } from "../../../utils/listNavigation.js"
import ListPageSkeleton from "../../../components/common/ListPageSkeleton.vue"
import WorkspaceLoadError from "../../../components/common/WorkspaceLoadError.vue"
import DocumentStatusBadge from "../../../components/documents/DocumentStatusBadge.vue"
import { formatDisplayDate } from "../../../utils/dateFormat.js"
import SimpleAddLotDialog from "./SimpleAddLotDialog.vue"
import { followListLink, formatNumber, listedSnapshot, lotStatusTone } from "./simpleCutting.js"
import "./simple.css"

const route = useRoute()
const router = useRouter()
const lots = ref([])
const units = ref([])
const addLotVisible = ref(false)
const search = ref("")
const loading = ref(true)
const error = ref("")
let searchTimer = null

const lotRoute = (lot) => ({ name: "cutting-simple-lot", params: { lot } })
function open(index) {
	const names = lots.value.map((row) => row.lot)
	const snapshot = listedSnapshot(route, "SD YRP Lot", names, index)
	return openListDocument(router, { name: names[index], modified: LISTED_MODIFIED }, snapshot, { routeName: "cutting-simple-lot", paramName: "lot" })
}
const follow = (event, index) => followListLink(event, () => open(index))

async function load() {
	loading.value = true
	error.value = ""
	try {
		const result = await getSimpleLots(search.value.trim())
		lots.value = result?.lots || []
		units.value = result?.suppliers || []
	} catch (reason) {
		error.value = reason?.message || "Unable to load lots."
	} finally {
		loading.value = false
	}
}

watch(search, () => {
	clearTimeout(searchTimer)
	searchTimer = setTimeout(load, 250)
})
onMounted(load)
</script>
