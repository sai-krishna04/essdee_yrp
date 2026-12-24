import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"
import test from "node:test"
import { Vue, findNodes, loadComponent, mountComponent } from "../../scripts/helpers/vue_renderer.mjs"

const hrViews = await import("../src/departments/hr/hrViews.js")
const duplicate = await import("../src/composables/useDuplicateAction.js")
const tick = async () => { for (let index = 0; index < 4; index += 1) { await new Promise((done) => setImmediate(done)); await Vue.nextTick() } }
const stub = (tag) => (props, { slots }) => Vue.h(tag, props, slots?.default?.())
const helpers = new Proxy({}, { get: () => () => ({}) })
const workspaceStub = (props, { slots }) => Vue.h("workspace", props, props.loading ? [] : [slots.header?.({ record: props.workspace.record, headingId: "h" }), slots.fields?.()])

async function mountBill(capabilities, api = {}) {
	const filename = resolve("frontend/src/departments/hr/BillTracking.vue")
	const specifiers = [...readFileSync(filename, "utf8").matchAll(/from\s+["']([^"']+)["']/g)].map((match) => match[1])
	const modules = Object.fromEntries(specifiers.map((specifier) => [specifier, specifier.endsWith(".vue") || specifier.startsWith("primevue/") ? stub(specifier.split("/").pop().replace(".vue", "").toLowerCase()) : helpers]))
	const route = Vue.reactive({ params: { billTrackingId: "BT-1" }, query: {}, fullPath: "/view" })
	const workspace = { record: { name: "BT-1", sd_yrp_supplier_bill: "/private/files/old.pdf" }, permissions: {}, capabilities }
	const component = loadComponent(filename, {
		...modules,
		vue: Vue,
		"../fabric-store/FabricDocumentWorkspace.vue": workspaceStub,
		"../../composables/useDuplicateAction.js": duplicate,
		"./hrViews.js": hrViews,
		"../../api/hr.js": { getBillTrackingWorkspace: async () => workspace, ...api },
		"vue-router": { useRoute: () => route, useRouter: () => ({ push: async () => {}, replace: async () => {} }) },
	})
	const root = mountComponent(component, { billTrackingId: "BT-1" })
	await tick()
	return findNodes(root, (node) => node.type === "supplierbillupload")[0]
}

async function mountBillRoot() {
	const upload = await mountBill({})
	let root = upload
	while (root.parent) root = root.parent
	return root
}

test("the supplier bill card shows the uploaded bill and saves a new upload on the bill", async () => {
	const saved = []
	const upload = await mountBill({ upload_supplier_bill: { allowed: true } }, { setSupplierBill: async (...args) => { saved.push(args) } })
	assert.equal(upload.props["model-value"], "/private/files/old.pdf")
	assert.equal(upload.props["can-upload"], true)
	await upload.props.onUploaded("/private/files/new.pdf")
	assert.deepEqual(saved, [["BT-1", "/private/files/new.pdf"]])
})

test("the supplier bill card is read-only without upload permission", async () => {
	const upload = await mountBill({ upload_supplier_bill: { allowed: false } })
	assert.equal(upload.props["can-upload"], false)
})

test("removing the supplier bill calls the remove method for the bill", async () => {
	const removed = []
	const upload = await mountBill({ upload_supplier_bill: { allowed: true } }, { removeSupplierBill: async (name) => { removed.push(name) } })
	await upload.props.onRemoved()
	assert.deepEqual(removed, ["BT-1"])
})

test("View Scanned Documents in the header opens the scans popup for the bill", async () => {
	const root = await mountBillRoot()
	const dialog = () => findNodes(root, (node) => node.type === "billtrackingscansdialog")[0]
	assert.equal(dialog().props.visible, false)
	assert.equal(dialog().props.docname, "BT-1")
	findNodes(root, (node) => node.props?.label === "View Scanned Documents")[0].props.onClick()
	await Vue.nextTick()
	assert.equal(dialog().props.visible, true)
})

test("returning to the tab reloads the bill so a new scan shows on the card", async () => {
	const listeners = {}
	globalThis.document = { visibilityState: "visible", addEventListener: (event, handler) => { listeners[event] = handler }, removeEventListener: () => {} }
	let loads = 0
	await mountBill({}, { getBillTrackingWorkspace: async () => { loads += 1; return { record: { name: "BT-1" }, permissions: {}, capabilities: {} } } })
	const before = loads
	listeners.visibilitychange()
	await tick()
	delete globalThis.document
	assert.equal(loads, before + 1)
})
