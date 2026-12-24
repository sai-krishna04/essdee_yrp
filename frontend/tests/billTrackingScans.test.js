import assert from "node:assert/strict"
import { resolve } from "node:path"
import test from "node:test"
import { Vue, findNodes, loadComponent, mountComponent } from "../../scripts/helpers/vue_renderer.mjs"

const tick = async () => { for (let index = 0; index < 4; index += 1) { await new Promise((done) => setImmediate(done)); await Vue.nextTick() } }
const stub = (tag) => (props, { slots }) => Vue.h(tag, props, [slots?.default?.(), slots?.footer?.()])
const textOf = (node) => (node?.text || "") + (node?.children || []).map(textOf).join("")

async function mountDialog(api, props = {}) {
	const component = loadComponent(resolve("frontend/src/departments/hr/components/BillTrackingScansDialog.vue"), {
		vue: Vue,
		"primevue/button": stub("button"),
		"primevue/dialog": stub("dialog"),
		"../../../api/hr.js": api,
		"../../../utils/dateFormat.js": { formatDisplayDatetime: (value) => `at ${value}` },
	})
	const root = mountComponent(component, { visible: true, docname: "BT-1", ...props })
	await tick()
	return root
}

test("the popup lists the bill's scans with a PDF view link", async () => {
	const root = await mountDialog({
		getBillTrackingScans: async (name) => [{ name: `DOC_SCAN-1 of ${name}`, scanner_layout: "Supplier Bill", pages: 3, creation: "09-12-2026" }],
	})
	assert.match(textOf(root), /DOC_SCAN-1 of BT-1/)
	assert.match(textOf(root), /Supplier Bill · 3 pages · at 09-12-2026/)
	const link = findNodes(root, (node) => node.type === "a")[0]
	assert.match(link.props.href, /get_scan_pdf\?name=DOC_SCAN-1/)
})

test("the popup says when there are no scans", async () => {
	const root = await mountDialog({ getBillTrackingScans: async () => [] })
	assert.match(textOf(root), /No scanned documents for this bill yet/)
})

test("Add New opens the scanner's new scan page for the bill in a new tab", async () => {
	const opened = []
	globalThis.window = { open: (...args) => opened.push(args) }
	const root = await mountDialog({ getBillTrackingScans: async () => [] }, { docname: "BT-00004" })
	findNodes(root, (node) => node.type === "button" && node.props?.label === "Add New")[0].props.onClick()
	assert.deepEqual(opened, [["/app/document-scanner/YRP%20Bill%20Tracking/BT-00004/new", "_blank", "noopener"]])
})

test("the open popup reloads the scans when the user returns to the tab", async () => {
	const listeners = {}
	globalThis.document = { visibilityState: "visible", addEventListener: (event, handler) => { listeners[event] = handler }, removeEventListener: () => {} }
	const replies = [[], [{ name: "DOC_SCAN-9", scanner_layout: "Supplier Bill", pages: 1, creation: "x" }]]
	const root = await mountDialog({ getBillTrackingScans: async () => replies.shift() })
	listeners.visibilitychange()
	await tick()
	delete globalThis.document
	assert.match(textOf(root), /DOC_SCAN-9/)
})

test("the popup does not load scans while closed", async () => {
	const calls = []
	await mountDialog({ getBillTrackingScans: async () => { calls.push(1); return [] } }, { visible: false })
	assert.equal(calls.length, 0)
})
