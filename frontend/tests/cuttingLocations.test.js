import assert from "node:assert/strict"
import test from "node:test"

import { cuttingLocationOptions } from "../src/departments/cutting/reports/cuttingLocations.js"

test("report location options come from the served cutting_locations", () => {
	assert.deepEqual(cuttingLocationOptions({ "daily-production": true, cutting_locations: ["Machine Cutting", "Manual Cutting", "Kunnathur Cutting"] }), ["Machine Cutting", "Manual Cutting", "Kunnathur Cutting"])
})

test("report location options fall back to Machine and Manual Cutting when the server sends none", () => {
	assert.deepEqual(cuttingLocationOptions({ "daily-production": true }), ["Machine Cutting", "Manual Cutting"])
	assert.deepEqual(cuttingLocationOptions({ cutting_locations: [] }), ["Machine Cutting", "Manual Cutting"])
	assert.deepEqual(cuttingLocationOptions(null), ["Machine Cutting", "Manual Cutting"])
})
