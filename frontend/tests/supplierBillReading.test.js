import assert from "node:assert/strict"
import { resolve } from "node:path"
import test from "node:test"
import { Vue, findNodes, loadComponent, mountComponent } from "../../scripts/helpers/vue_renderer.mjs"

const tick = async () => { for (let index = 0; index < 4; index += 1) { await new Promise((done) => setImmediate(done)); await Vue.nextTick() } }
const stub = (tag) => (props, { slots }) => Vue.h(tag, props, slots?.default?.())
const textOf = (node) => (node?.text || "") + (node?.children || []).map(textOf).join("")
const confirmations = []

async function mountCard(api, props = {}) {
	const component = loadComponent(resolve("frontend/src/departments/hr/components/SupplierBillUpload.vue"), {
		vue: Vue,
		"primevue/button": stub("button"),
		"primevue/useconfirm": { useConfirm: () => ({ require: (options) => confirmations.push(options) }) },
		"../../../api/frappe.js": { uploadFile: async () => ({}) },
		"../../../api/hr.js": api,
		"../../../components/documents/DocumentErrorDialog.vue": stub("dialog"),
	})
	const root = mountComponent(component, { onRemoved: props.onRemoved, modelValue: "/private/files/bill.pdf", docname: "BT-1", canUpload: true, ...props })
	await tick()
	return root
}

const status = (root) => textOf(findNodes(root, (node) => node.props?.role === "status")[0])
const rereadButton = (root) => findNodes(root, (node) => node.type === "button" && node.props?.label === "Re-read")[0]

test("the card shows how many GRNs the background reading found", async () => {
	const root = await mountCard({ getSupplierBillReading: async () => ({ status: "Done", grn_numbers: ["A", "B"] }) })
	assert.match(status(root), /Read: 2 GRNs found/)
	assert.ok(rereadButton(root))
})

test("the card shows the reading error", async () => {
	const root = await mountCard({ getSupplierBillReading: async () => ({ status: "Failed", error: "Timed out" }) })
	assert.match(status(root), /Could not read the bill: Timed out/)
})

test("the card shows Reading while pending, hides Re-read and polls until done", async () => {
	const replies = [{ status: "Pending" }, { status: "Done", grn_numbers: ["A"] }]
	const root = await mountCard({ getSupplierBillReading: async () => replies.shift() })
	assert.match(status(root), /Reading…/)
	assert.equal(rereadButton(root), undefined)
	await new Promise((done) => setTimeout(done, 2100))
	await tick()
	assert.match(status(root), /Read: 1 GRN found/)
})

test("Re-read asks the server to read the bill again", async () => {
	const calls = []
	const root = await mountCard({
		getSupplierBillReading: async () => ({ status: "Done", grn_numbers: [] }),
		rereadSupplierBill: async (name) => { calls.push(name); return { status: "Pending" } },
	})
	await rereadButton(root).props.onClick()
	assert.deepEqual(calls, ["BT-1"])
})

test("the card does not ask for a reading without an uploaded bill", async () => {
	const calls = []
	await mountCard({ getSupplierBillReading: async () => { calls.push(1); return {} } }, { modelValue: "" })
	assert.equal(calls.length, 0)
})

test("Remove Bill asks for confirmation before removing", async () => {
	const removed = []
	const root = await mountCard(
		{ getSupplierBillReading: async () => ({ status: "Done", grn_numbers: [] }) },
		{ onRemoved: () => removed.push(true) },
	)
	const remove = findNodes(root, (node) => node.type === "button" && node.props?.label === "Remove Bill")[0]
	remove.props.onClick()
	assert.equal(removed.length, 0)
	assert.match(confirmations.at(-1).message, /bill\.pdf/)
	confirmations.at(-1).accept()
	assert.deepEqual(removed, [true])
})

test("Remove Bill is hidden without upload permission", async () => {
	const root = await mountCard({ getSupplierBillReading: async () => ({}) }, { canUpload: false })
	assert.equal(findNodes(root, (node) => node.props?.label === "Remove Bill").length, 0)
})
