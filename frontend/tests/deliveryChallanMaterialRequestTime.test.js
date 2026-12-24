import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import test from "node:test"

const source = readFileSync(new URL("../src/departments/fabric-store/DeliveryChallanWorkspace.vue", import.meta.url), "utf8")

test("Material Request Time follows From Warehouse in the editor and the overview", () => {
	assert.match(source, /movement: \["from_location", "from_warehouse", "sd_yrp_material_request_time", "from_address",/)
	assert.match(source, /fields: \["from_location", "from_location_name", "from_warehouse", "sd_yrp_material_request_time", "from_address",/)
})

test("a new Delivery Challan leaves Material Request Time empty", () => {
	assert.doesNotMatch(source, /form\.sd_yrp_material_request_time\s*=/)
	assert.match(source, /if \(!form\.posting_time\) form\.posting_time = defaults\.time/)
})
