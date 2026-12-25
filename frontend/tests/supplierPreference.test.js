import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import test from "node:test"

import {
	applySupplierPreferenceFilters,
	filterSupplierPreferenceRows,
	getAllowedSuppliersForField,
	getDefaultFromSupplier,
	getPreferredToSuppliers,
	getUserMappedSuppliers,
	isDeliveryLocationField,
	isToSupplierField,
	resolveDcFromLocation,
} from "../src/utils/supplierPreference.js"

const BOOT_WITH_PREFS = {
	essdee_yrp_supplier_preferences: {
		Supplier: ["SUP-1", "SUP-2"],
		Warehouse: ["WH-1"],
	},
}

test("getPreferredToSuppliers extracts unique Supplier mappings from boot", () => {
	assert.deepEqual(getPreferredToSuppliers(BOOT_WITH_PREFS), ["SUP-1", "SUP-2"])
	assert.deepEqual(getPreferredToSuppliers({}), [])
	assert.deepEqual(getPreferredToSuppliers(null), [])
})

test("getUserMappedSuppliers and getDefaultFromSupplier read Supplier Users mapping from boot", () => {
	const boot = { essdee_yrp_user_suppliers: ["Seed Cutting Unit", "Seed Cutting Unit", "Compact Unit"] }
	assert.deepEqual(getUserMappedSuppliers(boot), ["Seed Cutting Unit", "Compact Unit"])
	assert.equal(getDefaultFromSupplier(boot), "Seed Cutting Unit")
	assert.deepEqual(getUserMappedSuppliers({}), [])
	assert.equal(getDefaultFromSupplier({}), "")
})

test("resolveDcFromLocation uses Work Order delivery_location when receiver is the user's own unit", () => {
	// ironuser (Chengapalli Ironing Unit) opening Create DC on Ironing WO from Chengapalli Cutting Unit
	assert.equal(
		resolveDcFromLocation({
			currentFromLocation: "",
			workOrderDeliveryLocation: "Chengapalli Cutting Unit",
			receiverSupplier: "Chengapalli Ironing Unit",
			userDefaultFromSupplier: "Chengapalli Ironing Unit",
		}),
		"Chengapalli Cutting Unit",
	)
	// Even if a blank DC previously defaulted from_location to Ironing Unit before picking the Ironing WO
	assert.equal(
		resolveDcFromLocation({
			currentFromLocation: "Chengapalli Ironing Unit",
			workOrderDeliveryLocation: "Chengapalli Cutting Unit",
			receiverSupplier: "Chengapalli Ironing Unit",
			userDefaultFromSupplier: "Chengapalli Ironing Unit",
		}),
		"Chengapalli Cutting Unit",
	)
	// Standalone blank DC (no WO yet) defaults to user's own unit
	assert.equal(
		resolveDcFromLocation({
			currentFromLocation: "",
			workOrderDeliveryLocation: "",
			receiverSupplier: "",
			userDefaultFromSupplier: "Chengapalli Ironing Unit",
		}),
		"Chengapalli Ironing Unit",
	)
	// WO without delivery_location falls back to user's unit only when different from receiver
	assert.equal(
		resolveDcFromLocation({
			currentFromLocation: "",
			workOrderDeliveryLocation: "",
			receiverSupplier: "Chengapalli Stitching Unit",
			userDefaultFromSupplier: "Chengapalli Cutting Unit",
		}),
		"Chengapalli Cutting Unit",
	)
	// Never autofill sender == receiver
	assert.equal(
		resolveDcFromLocation({
			currentFromLocation: "",
			workOrderDeliveryLocation: "",
			receiverSupplier: "Chengapalli Ironing Unit",
			userDefaultFromSupplier: "Chengapalli Ironing Unit",
		}),
		"",
	)
})

test("isToSupplierField matches To Supplier, Delivery Location and mapped fieldnames only", () => {
	assert.equal(isToSupplierField({ doctype: "Supplier", fieldname: "to_supplier", label: "To Location" }), true)
	assert.equal(isToSupplierField({ doctype: "Supplier", fieldname: "delivery_location", label: "Location" }), true)
	assert.equal(isToSupplierField({ doctype: "Supplier", fieldname: "default_delivery_location", label: "Destination" }), true)
	assert.equal(isToSupplierField({ doctype: "Supplier", label: "To Supplier" }), true)
	assert.equal(isToSupplierField({ doctype: "Supplier", label: "Delivery Location" }), true)
	assert.equal(isToSupplierField({ doctype: "Supplier", label: "Delivery location *" }), true)
	assert.equal(isToSupplierField({ doctype: "Supplier", placeholder: "Delivery Location", ariaLabel: "Delivery Location" }), true)
	assert.equal(isToSupplierField({ doctype: "Supplier", placeholder: "To Supplier", ariaLabel: "To Supplier" }), true)
	assert.equal(isToSupplierField({ doctype: "Supplier", applySupplierPreference: true, placeholder: "Search To Location…" }), true)

	assert.equal(isToSupplierField({ doctype: "Supplier", fieldname: "from_supplier", label: "From Supplier" }), false)
	assert.equal(isToSupplierField({ doctype: "Supplier", fieldname: "supplier", label: "Supplier" }), false)
	assert.equal(isToSupplierField({ doctype: "Address", fieldname: "delivery_address", label: "Delivery Address" }), false)
	assert.equal(isToSupplierField({ doctype: "Warehouse", fieldname: "to_supplier", label: "To Supplier" }), false)
	assert.equal(isToSupplierField({ doctype: "Warehouse", fieldname: "delivery_location", label: "Delivery Location" }), false)
})

test("applySupplierPreferenceFilters scopes To Supplier filters without mutating input", () => {
	const original = { disabled: 0 }
	const scoped = applySupplierPreferenceFilters(
		original,
		{ doctype: "Supplier", label: "To Supplier" },
		BOOT_WITH_PREFS,
	)
	assert.deepEqual(original, { disabled: 0 })
	assert.deepEqual(scoped, { disabled: 0, name: ["in", ["SUP-1", "SUP-2"]] })

	// Unmapped users remain unrestricted
	assert.equal(
		applySupplierPreferenceFilters(original, { doctype: "Supplier", label: "To Supplier" }, {}),
		original,
	)

	// Non-To-Supplier fields remain untouched
	assert.equal(
		applySupplierPreferenceFilters(original, { doctype: "Supplier", label: "From Supplier" }, BOOT_WITH_PREFS),
		original,
	)

	// Existing name filters are intersected safely
	assert.deepEqual(
		applySupplierPreferenceFilters(
			{ name: ["in", ["SUP-2", "SUP-3"]] },
			{ doctype: "Supplier", fieldname: "to_supplier" },
			BOOT_WITH_PREFS,
		),
		{ name: ["in", ["SUP-2"]] },
	)
	assert.deepEqual(
		applySupplierPreferenceFilters(
			{ name: ["!=", "SUP-1"] },
			{ doctype: "Supplier", fieldname: "to_supplier" },
			BOOT_WITH_PREFS,
		),
		{ name: ["in", ["SUP-2"]] },
	)
})

test("filterSupplierPreferenceRows narrows custom searchHandler results for To Supplier fields", () => {
	const rows = [{ name: "SUP-1" }, { name: "SUP-2" }, { name: "SUP-3" }]
	assert.deepEqual(
		filterSupplierPreferenceRows(rows, { doctype: "Supplier", label: "To Supplier" }, BOOT_WITH_PREFS),
		[{ name: "SUP-1" }, { name: "SUP-2" }],
	)
	assert.deepEqual(
		filterSupplierPreferenceRows(rows, { doctype: "Supplier", label: "From Supplier" }, BOOT_WITH_PREFS),
		rows,
	)
})

test("Delivery Location fields include the user's own mapped supplier alongside preferred suppliers", () => {
	const boot = {
		essdee_yrp_supplier_preferences: { Supplier: ["Seed Knitting Works", "Seed Dyeing House"] },
		essdee_yrp_user_suppliers: ["Chengapalli Compacting Unit"],
	}
	assert.equal(isDeliveryLocationField({ doctype: "Supplier", fieldname: "delivery_location" }), true)
	assert.equal(isDeliveryLocationField({ doctype: "Supplier", fieldname: "default_delivery_location" }), true)
	assert.equal(isDeliveryLocationField({ doctype: "Supplier", label: "Delivery Location *" }), true)
	assert.equal(isDeliveryLocationField({ doctype: "Supplier", fieldname: "to_supplier", label: "To Supplier" }), false)

	assert.deepEqual(
		getAllowedSuppliersForField({ doctype: "Supplier", fieldname: "delivery_location" }, boot),
		["Seed Knitting Works", "Seed Dyeing House", "Chengapalli Compacting Unit"],
	)
	assert.deepEqual(
		getAllowedSuppliersForField({ doctype: "Supplier", fieldname: "to_supplier" }, boot),
		["Seed Knitting Works", "Seed Dyeing House"],
	)
	assert.deepEqual(
		applySupplierPreferenceFilters({}, { doctype: "Supplier", fieldname: "delivery_location" }, boot),
		{ name: ["in", ["Seed Knitting Works", "Seed Dyeing House", "Chengapalli Compacting Unit"]] },
	)
})

test("LinkField and LinkMultiSelectField wire supplier preference helpers into link search", () => {
	const linkSource = readFileSync(new URL("../src/components/common/LinkField.vue", import.meta.url), "utf8")
	assert.match(linkSource, /applySupplierPreferenceFilters/)
	assert.match(linkSource, /filterSupplierPreferenceRows/)
	assert.match(linkSource, /effectiveFilters\.value/)

	const multiSource = readFileSync(new URL("../src/components/common/LinkMultiSelectField.vue", import.meta.url), "utf8")
	assert.match(multiSource, /applySupplierPreferenceFilters/)
	assert.match(multiSource, /filterSupplierPreferenceRows/)
	assert.match(multiSource, /applySupplierPreference:\s*\{\s*type:\s*Boolean/)

	const pickerSource = readFileSync(new URL("../src/components/common/LinkMultiPickerField.vue", import.meta.url), "utf8")
	assert.match(pickerSource, /applySupplierPreferenceFilters/)
	assert.match(pickerSource, /filterSupplierPreferenceRows/)
	assert.match(pickerSource, /applySupplierPreference:\s*\{\s*type:\s*Boolean/)

	const asyncSource = readFileSync(new URL("../src/departments/cutting/reports/AsyncLinkMultiSelect.vue", import.meta.url), "utf8")
	assert.match(asyncSource, /applySupplierPreferenceFilters/)
	assert.match(asyncSource, /filterSupplierPreferenceRows/)
	assert.match(asyncSource, /applySupplierPreference:\s*\{\s*type:\s*Boolean/)

	for (const rel of [
		"../src/departments/cutting/simple/SimpleStockBalanceReport.vue",
		"../src/departments/cutting/simple/SimpleCutterSalaryReport.vue",
		"../src/departments/cutting/simple/SimpleProcessPendingReport.vue",
		"../src/components/reports/DeskBackedReport.vue",
		"../src/departments/cut-panel-store/CutBundleBalanceReport.vue",
		"../src/departments/planning/reports/InhouseQuantityReport.vue",
		"../src/departments/planning/reports/WorkOrderReport.vue",
		"../src/departments/planning/reports/SupplierPendingReport.vue",
		"../src/departments/planning/reports/WorkOrderPendingReport.vue",
		"../src/departments/planning/reports/WorkOrderBulkClose.vue",
		"../src/departments/ie/IeReports.vue",
	]) {
		const reportSource = readFileSync(new URL(rel, import.meta.url), "utf8")
		assert.match(reportSource, /apply-supplier-preference/, rel)
	}

	const woSource = readFileSync(new URL("../src/departments/fabric-store/WorkOrderEditor.vue", import.meta.url), "utf8")
	assert.match(woSource, /defaultDeliveryLocation = delivery_location \|\| getDefaultFromSupplier\(\)/)
	assert.doesNotMatch(woSource, /defaultSupplier = supplier \|\| getDefaultFromSupplier\(\)/)

	const bulkWoSource = readFileSync(new URL("../src/departments/bulk-work-order/BulkWorkOrderEditorPage.vue", import.meta.url), "utf8")
	assert.match(bulkWoSource, /!form\.source_location/)
	assert.match(bulkWoSource, /changeSource\(mapped\)/)

	for (const rel of [
		"../src/departments/fabric-store/PurchaseOrderEditor.vue",
		"../src/departments/fabric-store/GoodsReceivedNoteWorkspace.vue",
		"../src/departments/cutting/simple/SimpleGoodsReceivedNoteWorkspace.vue",
		"../src/departments/cutting/simple/SimpleAddLotDialog.vue",
	]) {
		const source = readFileSync(new URL(rel, import.meta.url), "utf8")
		assert.match(source, /getDefaultFromSupplier/, rel)
	}
})
