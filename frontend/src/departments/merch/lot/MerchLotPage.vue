<template>
	<DepartmentPage
		title="Lot"
		back-to="/merch/lots"
		back-label="Lots"
		:show-title="false"
		flat
		full-width
		inline-navigation
	>
		<section class="purchase-lot-frame merch-lot-frame">
			<FabricDocumentWorkspace
				doctype="SD YRP Lot"
				title="Lot"
				:workspace="shellWorkspace"
				:loading="loading"
				:error="loadError"
				:acting="acting"
				:show-lifecycle-actions="false"
				@reload="load"
			>
				<template #header="{ headingId }">
					<LotIdentity
						:name="workspace.name || lotId"
						:item="header.item"
						:delivery-date="header.expected_delivery_date"
						:status="workspace.status"
						:heading-id="headingId"
					/>
				</template>
				<template #header-actions>
					<DocumentActionStrip :actions="actions" doctype="SD YRP Lot" :docname="lotId" />
				</template>
				<template #matrix>
					<Message
						v-if="workspace.name && !workspace.permissions?.can_write"
						severity="secondary"
						:closable="false"
					>
						Read only. You can view this lot. Editing needs write permission on SD YRP
						Lot.
					</Message>
					<Tabs v-model:value="activeTab" scrollable class="lot-tabs erp-tabs">
						<TabList class="lot-tablist">
							<Tab v-for="tab in valuationTabs(timeAndAction.withTab(LOT_VIEW_TABS), isSystemManager)" :key="tab.key" :value="tab.key">
								{{ tab.label }}
								<span v-if="lotTabCount(workspace, tab.key) !== null">{{ lotTabCount(workspace, tab.key) }}</span>
							</Tab>
						</TabList>
						<TabPanels class="lot-panels">
							<TabPanel v-if="activeTab === 'lot'" value="lot">
								<LotViewMain v-model:expanded="expanded" :workspace="workspace" :scroll-to="scrollTo" include-empty>
									<template #quantities-actions>
										<Message v-if="workspace.locks?.order_details" severity="warn" :closable="false">Locked: the Lot was transferred.</Message>
										<Button v-if="workspace.permissions?.can_write" class="lot-main__action" label="Change box quantity" icon="pi pi-pencil" severity="secondary" text @click="openEditor('lot')" />
									</template>
									<template #order-details-actions>
										<Button v-if="workspace.permissions?.can_write" class="lot-main__action" label="Edit Lot Order Details" icon="pi pi-pencil" severity="secondary" text @click="openEditor('order-details')" />
									</template>
								</LotViewMain>
							</TabPanel>
							<TabPanel v-else-if="activeTab === 'fabric'" value="fabric">
								<div v-if="!workspace.fabrics?.length" class="lot-tab-stack">
									<LotEmptyState title="No cloth program yet." reason="Build Cloth Program picks colours and excess % to plan the demanded cloths." />
									<DocumentActionStrip :actions="actions.filter((action) => action.key === 'build_cloth_programs')" />
								</div>
								<LotFabricTab v-else :fabrics="workspace.fabrics" />
							</TabPanel>
							<TabPanel v-else-if="activeTab === 'dia-conversions'" value="dia-conversions">
								<LotDiaConversionsTab :fabrics="workspace.fabrics || []" :other-conversions="workspace.other_conversions || []" />
							</TabPanel>
							<TabPanel v-else-if="activeTab === 'bom'" value="bom">
								<LotBomPanel :workspace="workspace">
									<template #actions><DocumentActionStrip :actions="actions.filter((action) => action.key === 'calculate_bom')" /></template>
									<MerchLotBomTab :bom="workspace.bom" :additional-items="workspace.bom_additional_items" :can-edit="workspace.capabilities?.update_bom_additional_items?.allowed" :acting="Boolean(acting)" @save="execute('update_bom_additional_items', $event)" @error="actionError = $event" />
								</LotBomPanel>
							</TabPanel>
							<TabPanel v-else-if="activeTab === 'time-and-action' && timeAndAction.canRead" value="time-and-action">
								<LotTimeAndActionTab v-bind="timeAndAction.tabProps" @create="timeAndAction.createVisible = true" @reverted="timeAndAction.changed" />
							</TabPanel>
							<TabPanel v-else-if="activeTab === VALUATION_TAB.key && isSystemManager" :value="VALUATION_TAB.key">
								<LotValuationTab :lot="lotId" />
							</TabPanel>
						</TabPanels>
					</Tabs>
				</template>
				<template #rail>
					<MerchLotDocuments
						:lot-id="lotId"
						:key="workspace.modified"
					/>
				</template>
			</FabricDocumentWorkspace>
		</section>
		<MerchLotPpoPanel
			v-model:visible="ppoVisible"
			:item="header.item"
			:capability="workspace.capabilities?.change_ppo"
			:acting="Boolean(acting)"
			@link="execute('change_ppo', $event)"
		/>
		<ClothProgramBuildDialog
			v-model:visible="buildVisible"
			:lot="lotId"
			:modified="workspace.modified || ''"
			@saved="load"
		/>
		<MerchClothProgramDialog
			v-model:visible="clothVisible"
			:lot-id="lotId"
			:excess-percentage="Number(header.cloth_excess_percentage || 0)"
			:acting="Boolean(acting)"
			@build="execute('build_cloth_programs', $event)"
			@error="actionError = $event"
		/>
		<LotPurchaseOrderDialog
			v-model:visible="purchaseOrderVisible"
			:lot="lotId"
			:mode="purchaseOrderMode"
			@changed="load"
		/>
		<CreateTimeAndActionDialog v-model:visible="timeAndAction.createVisible" v-bind="timeAndAction.dialogProps" @created="timeAndAction.created" />
		<DocumentConfirmationDialog
			v-model:visible="confirmationVisible"
			:title="confirmationLabel"
			:message="`${confirmationLabel} for ${lotId}?`"
			:confirm-label="confirmationLabel"
			@confirm="confirmCommand"
		/>
		<DocumentErrorDialog
			:message="actionError"
			retry-label="Reload"
			@dismiss="actionError = ''"
			@retry="load"
		/>
	</DepartmentPage>
</template>
<script setup>
import Button from "primevue/button"
import Message from "primevue/message"
import Tab from "primevue/tab"
import TabList from "primevue/tablist"
import TabPanel from "primevue/tabpanel"
import TabPanels from "primevue/tabpanels"
import Tabs from "primevue/tabs"
import { useToast } from "primevue/usetoast"
import { computed, defineAsyncComponent, onBeforeUnmount, ref, watch } from "vue"
import { useRoute, useRouter } from "vue-router"
import { executeMerchLotCommand, getMerchLotWorkspace } from "../../../api/merch.js"
import DepartmentPage from "../../../components/DepartmentPage.vue"
import DocumentActionStrip from "../../../components/documents/DocumentActionStrip.vue"
import DocumentConfirmationDialog from "../../../components/documents/DocumentConfirmationDialog.vue"
import DocumentErrorDialog from "../../../components/documents/DocumentErrorDialog.vue"
import { preserveListNavigationState } from "../../../router/listDocumentNavigation.js"
import FabricDocumentWorkspace from "../../fabric-store/FabricDocumentWorkspace.vue"
import LotIdentity from "./LotIdentity.vue"
import LotBomPanel from "./LotBomPanel.vue"
import LotViewMain from "./LotViewMain.vue"
import { editTabFor } from "./lotEditor.js"
import { LOT_TABS, LOT_VIEW_TABS } from "./lotLayout.js"
import { lotTabCount } from "./lotViews.js"
import { useLotLayout } from "./useLotLayout.js"
import ClothProgramBuildDialog from "./ClothProgramBuildDialog.vue"
import LotFabricTab from "./LotFabricTab.vue"
import LotDiaConversionsTab from "./LotDiaConversionsTab.vue"
import LotEmptyState from "./LotEmptyState.vue"
import LotPurchaseOrderDialog from "./LotPurchaseOrderDialog.vue"
import { purchaseOrderLinkActions } from "./lotPurchaseActions.js"
import { useDuplicateAction } from "../../../composables/useDuplicateAction.js"
import { MERCH_ROUTES } from "../merchViews.js"
import { merchLotCommandSuccess, merchLotActions } from "./merchLotViews.js"
import MerchClothProgramDialog from "./MerchClothProgramDialog.vue"
import MerchLotBomTab from "./MerchLotBomTab.vue"
import MerchLotDocuments from "./MerchLotDocuments.vue"
import MerchLotPpoPanel from "./MerchLotPpoPanel.vue"
import CreateTimeAndActionDialog from "../../planning/time-and-action/CreateTimeAndActionDialog.vue"
import LotTimeAndActionTab from "../../planning/time-and-action/LotTimeAndActionTab.vue"
import { TIME_AND_ACTION_TAB, useLotTimeAndActionTab } from "../../planning/time-and-action/useLotTimeAndActionTab.js"
import { hasSystemManagerRole } from "../../../components/navigation/sessionUser.js"
import { VALUATION_TAB, valuationTabs } from "./valuation/lotValuation.js"
import "./lot.css"
import "./merchLot.css"
const props = defineProps({ lotId: { type: String, required: true } })
const router = useRouter()
const toast = useToast()
const workspace = ref({})
const loading = ref(true)
const loadError = ref("")
const actionError = ref("")
const acting = ref("")
const ppoVisible = ref(false)
const clothVisible = ref(false)
const buildVisible = ref(false)
const purchaseOrderVisible = ref(false)
const purchaseOrderMode = ref("link")
const confirmationVisible = ref(false)
const pendingCommand = ref("")
let sequence = 0
const header = computed(() =>
	Object.fromEntries(
		(workspace.value.header || []).map((field) => [field.fieldname, field.value]),
	),
)
const shellWorkspace = computed(() =>
	workspace.value.name ? { record: { ...workspace.value, doctype: "SD YRP Lot" } } : {},
)
const isSystemManager = hasSystemManagerRole()
const LotValuationTab = defineAsyncComponent(() => import("./valuation/LotValuationTab.vue"))
const { activeTab, expanded, scrollTo } = useLotLayout(valuationTabs([...LOT_TABS, TIME_AND_ACTION_TAB], isSystemManager), useRoute(), router)
const timeAndAction = useLotTimeAndActionTab({ lotId: () => props.lotId, department: "merch", activeTab, onChanged: load })
if (!expanded.value.includes("process-flow")) expanded.value = [...expanded.value, "process-flow"]
const duplicateAction = useDuplicateAction({
	canCreate: () => workspace.value.permissions?.can_create,
	newRouteName: MERCH_ROUTES.lotNew,
	name: () => workspace.value.name,
	busy: acting,
	router,
})
const actions = computed(() => [
	...timeAndAction.actions(acting.value),
	...merchLotActions(workspace.value, selectAction, acting.value),
	...purchaseOrderLinkActions(workspace.value, selectAction, acting.value),
	...(duplicateAction.value ? [duplicateAction.value] : []),
])
const confirmationLabel = computed(
	() => workspace.value.capabilities?.[pendingCommand.value]?.label || "Confirm",
)
function openEditor(tab = activeTab.value) {
	return router.push({
		name: MERCH_ROUTES.lotEdit,
		params: { lotId: props.lotId },
		query: { tab: tab === "order-details" ? tab : editTabFor(tab) },
		state: preserveListNavigationState(props.lotId, workspace.value.modified),
	})
}
function selectAction(command) {
	if (command === "edit") return openEditor()
	if (command === "change_ppo") {
		ppoVisible.value = true
		return
	}
	if (command === "build_cloth_programs") {
		clothVisible.value = true
		return
	}
	if (["link_po", "unlink_po"].includes(command)) {
		purchaseOrderMode.value = command === "link_po" ? "link" : "unlink"
		purchaseOrderVisible.value = true
		return
	}
	pendingCommand.value = command
	confirmationVisible.value = true
}
function confirmCommand() {
	confirmationVisible.value = false
	execute(pendingCommand.value)
}
async function load() {
	const request = ++sequence
	loading.value = true
	loadError.value = ""
	actionError.value = ""
	workspace.value = {}
	try {
		const result = await getMerchLotWorkspace(props.lotId)
		if (request === sequence) workspace.value = result
	} catch (error) {
		if (request === sequence) loadError.value = error.message
	} finally {
		if (request === sequence) {
			loading.value = false
			acting.value = ""
		}
	}
}
async function execute(command, payload = {}) {
	if (acting.value) return
	const request = sequence
	acting.value = command
	actionError.value = ""
	try {
		const result = await executeMerchLotCommand(
			props.lotId,
			command,
			payload,
			workspace.value.modified,
		)
		if (request !== sequence) return
		workspace.value = result
		if (command === "build_cloth_programs") buildVisible.value = true
		ppoVisible.value = false
		clothVisible.value = false
		toast.add(merchLotCommandSuccess(command, props.lotId))
	} catch (error) {
		if (request === sequence) actionError.value = error.message
	} finally {
		if (request === sequence) acting.value = ""
	}
}
watch(
	() => props.lotId,
	() => {
		ppoVisible.value = false
		clothVisible.value = false
		buildVisible.value = false
		purchaseOrderVisible.value = false
		load()
	},
	{ immediate: true },
)
onBeforeUnmount(() => {
	++sequence
})
</script>
