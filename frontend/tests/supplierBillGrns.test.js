import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"
import test from "node:test"
import { Vue, findNodes, loadComponent, mountComponent } from "../../scripts/helpers/vue_renderer.mjs"

const accountsViews = await import("../src/departments/accounts/accountsViews.js")
const tick = async () => { for (let index = 0; index < 6; index += 1) { await new Promise((done) => setImmediate(done)); await Vue.nextTick() } }
const stub = (tag) => (props, { slots }) => Vue.h(tag, props, slots?.default?.())
const helpers = new Proxy({}, { get: () => () => ({}) })

function editorPage(api) {
	const filename = resolve("frontend/src/departments/accounts/PurchaseInvoiceEditorPage.vue")
	const specifiers = [...readFileSync(filename, "utf8").matchAll(/from\s+["']([^"']+)["']/g)].map((match) => match[1])
	const modules = Object.fromEntries(specifiers.map((specifier) => [specifier, specifier.endsWith(".vue") || specifier.startsWith("primevue/") ? stub(specifier.split("/").pop().replace(".vue", "").toLowerCase()) : helpers]))
	const route = Vue.reactive({ params: {}, query: { bill_tracking: "BT-1" }, fullPath: "/new?bill_tracking=BT-1" })
	return loadComponent(filename, {
		...modules,
		vue: Vue,
		"vue-router": { useRoute: () => route, useRouter: () => ({ push: async () => {}, replace: async () => {} }), onBeforeRouteLeave() {}, onBeforeRouteUpdate() {} },
		"primevue/usetoast": { useToast: () => ({ add() {}, remove() {} }) },
		"./accountsViews.js": accountsViews,
		"../../api/accounts.js": { savePurchaseInvoice() {}, fetchExpenseHeads() {}, ...api },
		"./components/PurchaseInvoiceEditorBody.vue": (props) => Vue.h("body", props),
	})
}

async function mountEditor(api) {
	const previous = globalThis.window
	globalThis.window = { addEventListener() {}, removeEventListener() {}, history: { state: {} }, frappe: {} }
	try {
		const root = mountComponent(editorPage(api), {})
		await tick()
		return findNodes(root, (node) => node.type === "body")[0].props
	} finally { globalThis.window = previous }
}

test("a Bill Tracking with a supplier bill selects the bill's GRNs and fetches them", async () => {
	const fetched = []
	const body = await mountEditor({
		getPurchaseInvoiceEditor: async () => ({ values: { supplier: "SUP-1", bill_tracking: "BT-1" }, has_supplier_bill: true }),
		getSupplierBillGrns: async (name) => ({ supplier: "SUP-1", against: "YRP Work Order", grns: [`GRN-${name}`], unmatched: [] }),
		fetchGrnDetails: async (args) => { fetched.push(args); return { commercial_items: [{ item: "I-1" }] } },
	})
	assert.equal(body.form.against, "YRP Work Order")
	assert.deepEqual(body.grns, ["GRN-BT-1"])
	assert.equal(fetched.length, 1)
	assert.deepEqual(fetched[0].grns, ["GRN-BT-1"])
	assert.equal(fetched[0].against, "YRP Work Order")
	assert.deepEqual(body.items, [{ item: "I-1" }])
})

test("a Bill Tracking without a supplier bill does not read one", async () => {
	let read = 0
	const body = await mountEditor({
		getPurchaseInvoiceEditor: async () => ({ values: { supplier: "SUP-1", bill_tracking: "BT-1" }, has_supplier_bill: false }),
		getSupplierBillGrns: async () => { read += 1; return {} },
		fetchGrnDetails: async () => ({}),
	})
	assert.equal(read, 0)
	assert.deepEqual(body.grns, [])
})

test("the supplier bill notice names GRNs that were not selected", () => {
	assert.equal(
		accountsViews.supplierBillNotice({ grns: ["G-1"], unmatched: [{ grn: "G-2", reason: "Not found for supplier S." }] }),
		"Selected 1 GRN from the supplier bill. Not selected: G-2 (Not found for supplier S.)",
	)
	assert.equal(accountsViews.supplierBillNotice({ grns: [], unmatched: [] }), "No GRN numbers were found on the supplier bill.")
})
