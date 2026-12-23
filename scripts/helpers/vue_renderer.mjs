import { createRequire } from "node:module"
import { readFileSync } from "node:fs"
import { dirname, resolve } from "node:path"

const require = createRequire(new URL("../../frontend/package.json", import.meta.url))
export const Vue = require("vue")
const { parse, compileScript } = require("@vue/compiler-sfc")
// Pure display helpers every component may import; resolved to the real module by default.
const { resolveGridColumns } = await import("../../frontend/src/components/common/childGrid/childGridColumns.js")
const sharedModules = {
	"attributeDisplay.js": await import("../../frontend/src/utils/attributeDisplay.js"),
	"dateFormat.js": await import("../../frontend/src/utils/dateFormat.js"),
	"supplierPreference.js": await import("../../frontend/src/utils/supplierPreference.js"),
	"listBulkActions.js": await import("../../frontend/src/components/common/listBulkActions.js"),
	"listClickFilters.js": await import("../../frontend/src/components/common/listClickFilters.js"),
	"listDateRangeFilters.js": await import("../../frontend/src/components/common/listDateRangeFilters.js"),
	"listScrollState.js": await import("../../frontend/src/components/common/listScrollState.js"),
	// Lists run without a socket: a requested live refresh refetches right away; tests that cover it pass the real module.
	"listLiveRefresh.js": {
		...await import("../../frontend/src/components/common/listLiveRefresh.js"),
		useListLiveRefresh: ({ refetch }) => ({ request: (change) => refetch(change, { canApply: () => true }), discardPending() {} }),
	},
	// Components render without a socket; live behaviour is covered by the live*.test files.
	"useDocRealtime.js": { useDocRealtime: () => ({ stop() {} }) },
	"useRefetchOnReturn.js": { useRefetchOnReturn: () => ({ stop() {} }) },
	"useRelatedDocumentsRealtime.js": { useRelatedDocumentsRealtime: () => ({ stop() {} }) },
	"useTrackedJob.js": {
		LAYSHEET_JOB_RESULTS: (await import("../../frontend/src/composables/useTrackedJob.js")).LAYSHEET_JOB_RESULTS,
		useTrackedJob: () => ({ isRunning: Vue.ref(false), run: (queue) => queue() }),
	},
	"useRelativeTime.js": { useRelativeTime: () => Vue.computed(() => "") },
	"documentNameCopy.js": await import("../../frontend/src/components/common/documentNameCopy.js"),
	// Copy feedback needs the PrimeVue toast service; DocumentNameCopy is covered by documentNameCopy.test.js.
	"useCopyFeedback.js": { useCopyFeedback: () => ({ copying: Vue.ref(false), copied: Vue.ref(false), runCopy: async (copy) => { await copy(); return true } }) },
	"useLiveDocument.js": {
		useLiveDocument: () => ({ state: Vue.ref(""), remoteModified: Vue.ref(""), reloading: Vue.ref(false), refresh: async () => {}, handleSaveError: () => false, clear() {} }),
	},
	"documentLiveState.js": await import("../../frontend/src/utils/documentLiveState.js"),
	"useBackgroundData.js": await import("../../frontend/src/composables/live/useBackgroundData.js"),
	"newDocumentDefaults.js": await import("../../frontend/src/utils/newDocumentDefaults.js"),
	"reportColumns.js": await import("../../frontend/src/composables/reportColumns.js"),
	// Tab titles need the app router; components under test only report them.
	"usePageTitle.js": { usePageTitle() {} },
	// The activity footer loads its own data; tests that cover it pass the real component explicitly.
	"DocumentActivity.vue": () => null,
	// The Links dialog loads its own data; showLinks.test.js covers it.
	"LinkedDocumentsDialog.vue": () => null,
	// Rename loads DocType meta and permissions; documentRename.test.js covers it.
	"DocumentRenameDialog.vue": () => null,
	"useRenameAction.js": { useRenameAction: () => ({ action: Vue.computed(() => null), visible: Vue.ref(false) }) },
	// Live document chrome needs a socket and dialogs; liveDocument.test.js covers it.
	"DocumentLiveBar.vue": () => null,
	"DocumentSaveState.vue": () => null,
	// Template-only placeholder (no <script>); rendered as a marker node.
	"ListPageSkeleton.vue": () => Vue.h("list-page-skeleton"),
	"documentShortcuts.js": await import("../../frontend/src/utils/documentShortcuts.js"),
	// Keyboard shortcuts bind to window; tests that cover them pass the real composable explicitly.
	"useDocumentShortcuts.js": { useDocumentShortcuts() {} },
	"departmentReports.js": await import("../../frontend/src/departments/departmentReports.js"),
	"workspaceSearch.js": await import("../../frontend/src/components/common/workspaceSearch.js"),
	"launcherCards.js": await import("../../frontend/src/departments/launcherCards.js"),
	// The launcher search binds to window and the router; tests that cover it pass the real component explicitly.
	"WorkspaceSearch.vue": () => null,
	"childGridColumns.js": await import("../../frontend/src/components/common/childGrid/childGridColumns.js"),
	"rowSelection.js": await import("../../frontend/src/components/common/childGrid/rowSelection.js"),
	// Child grid keyboard and column settings touch the DOM and Frappe user settings; tables render default columns.
	"entryTable.js": { vEntryTable: {} },
	"syncedHorizontalScroll.js": { vSyncedHorizontalScroll: {} },
	"useGridColumns.js": {
		useGridColumns: (columns) => ({
			visibleColumns: Vue.computed(() => resolveGridColumns(Vue.toValue(columns) || [], null)),
			canConfigure: Vue.computed(() => false),
			save() {},
			reset() {},
		}),
		useContainerWidth: () => Vue.ref(0),
	},
	"ChildGridSettings.vue": () => null,
	"useColumnResize.js": {
		useColumnResize: () => ({ liveWidths: Vue.ref(null), isResizable: () => false, start() {}, fit() {} }),
	},
	// Column resize and move handles need a real DOM; tables render their columns in the given order.
	"useReportColumnLayout.js": {
		provideReportColumnLayout: () => ({ isCustomized: Vue.computed(() => false), reset() {} }),
		useOrderedColumns: (_layoutKey, columns) => Vue.computed(() => Vue.toValue(columns) || []),
	},
}
const sharedModule = (specifier) => sharedModules[specifier.split("/").pop()]

// Compile the real SFCs, substituting only platform controls and API calls.
export function loadComponent(filename, modules) {
	const path = resolve(filename)
	const { descriptor } = parse(readFileSync(path, "utf8"), { filename: path })
	const compiled = compileScript(descriptor, { id: path, inlineTemplate: true, templateOptions: { compilerOptions: { hoistStatic: false } } })
	const dependencies = { vue: Vue, ...modules }
	const source = compiled.content.replace(/^import\s+["'][^"']+\.css["'];?$/gm, "").replace(/import\s+([\s\S]*?)\s+from\s+["']([^"']+)["'];?/g, (_, names, specifier) => {
		if (!(specifier in dependencies) && sharedModule(specifier)) dependencies[specifier] = sharedModule(specifier)
		if (!(specifier in dependencies)) {
			if (!specifier.endsWith(".vue")) throw new Error(`Missing test module: ${specifier}`)
			dependencies[specifier] = loadComponent(resolve(dirname(path), specifier), modules)
		}
		const binding = names.startsWith("{") ? names.replace(/\bas\b/g, ":") : names.replace(/^\*\s+as\s+/, "")
		return `const ${binding} = modules[${JSON.stringify(specifier)}];`
	}).replace("export default", "return")
	return new Function("modules", source)(dependencies)
}

function node(type, text = "") {
	const listeners = {}
	return {
		type, text, props: {}, children: [], parent: null, listeners,
		getRootNode() { return this.parent ? this.parent.getRootNode() : this },
		addEventListener: (event, handler) => { (listeners[event] ||= []).push(handler) },
		removeEventListener: (event, handler) => { listeners[event] = (listeners[event] || []).filter(item => item !== handler) },
	}
}

export function typeInto(element, value) {
	element.value = String(value)
	for (const handler of element.listeners.input || []) handler({ target: element })
	element.props.onInput?.({ target: element })
}

export function createTestRenderer() {
	return Vue.createRenderer({
		createElement: node,
		createText: text => node("text", text),
		createComment: text => node("comment", text),
		setText: (element, text) => { element.text = text },
		setElementText: (element, text) => { element.text = text },
		parentNode: element => element.parent,
		nextSibling: element => element.parent?.children[element.parent.children.indexOf(element) + 1],
		patchProp: (element, key, previous, value) => { element.props[key] = value },
		insert(element, parent, anchor = null) {
			if (element.parent) element.parent.children.splice(element.parent.children.indexOf(element), 1)
			element.parent = parent
			const index = anchor ? parent.children.indexOf(anchor) : -1
			parent.children.splice(index < 0 ? parent.children.length : index, 0, element)
		},
		remove(element) {
			element.parent.children.splice(element.parent.children.indexOf(element), 1)
			element.parent = null
		},
	})
}

export function findNodes(root, predicate) {
	return [root, ...root.children.flatMap(child => findNodes(child, predicate))].filter(predicate)
}

export function mountComponent(component, props) {
	const root = node("root")
	const renderer = createTestRenderer()
	renderer.createApp({ render: () => Vue.h(component, props) }).mount(root)
	return root
}
