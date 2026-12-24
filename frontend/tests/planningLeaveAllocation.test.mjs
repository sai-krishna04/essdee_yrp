import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import test from "node:test"

import {
	dayCard, holidayPayload, holidaysInMonth, monthGrid, monthTitle, shiftMonth, toggleLeaveDay, updateHoliday,
} from "../src/departments/planning/time-and-action/leave-allocation/leaveAllocation.js"

const holidays = [
	{ holiday_date: "2026-12-06", description: "Sunday", weekly_off: 1 },
	{ holiday_date: "2026-12-25", description: "Christmas", weekly_off: 0 },
	{ holiday_date: "2027-01-03", description: "Sunday", weekly_off: 1 },
]

test("month grid starts on Monday, pads with blanks and marks leave days", () => {
	const weeks = monthGrid(2026, 11, holidays)
	assert.equal(weeks[0].length, 7)
	assert.deepEqual(weeks[0].slice(0, 2).map((day) => day?.date ?? null), [null, "2026-12-01"])
	const christmas = weeks.flat().find((day) => day?.date === "2026-12-25")
	assert.equal(christmas.day, 25)
	assert.equal(christmas.holiday.description, "Christmas")
	assert.equal(weeks.flat().filter((day) => day?.holiday).length, 2)
})

test("month title and navigation wrap across years", () => {
	assert.equal(monthTitle(2026, 11), "December 2026")
	assert.deepEqual(shiftMonth(2026, 11, 1), { year: 2027, month: 0 })
	assert.deepEqual(shiftMonth(2027, 0, -1), { year: 2026, month: 11 })
})

test("clicking a day adds a leave day in date order, clicking again removes it", () => {
	const added = toggleLeaveDay(holidays, "2026-12-10")
	assert.deepEqual(added.map((row) => row.holiday_date), ["2026-12-06", "2026-12-10", "2026-12-25", "2027-01-03"])
	assert.deepEqual(added[1], { holiday_date: "2026-12-10", description: "", weekly_off: 0 })
	assert.deepEqual(toggleLeaveDay(added, "2026-12-10"), holidays)
	assert.equal(holidays.length, 3)
})

test("editing a leave day changes only that row", () => {
	const next = updateHoliday(holidays, "2026-12-25", { description: "Xmas" })
	assert.equal(next[1].description, "Xmas")
	assert.equal(holidays[1].description, "Christmas")
})

test("month list and payload", () => {
	assert.deepEqual(holidaysInMonth(holidays, 2026, 11).map((row) => row.holiday_date), ["2026-12-06", "2026-12-25"])
	assert.deepEqual(holidayPayload([{ ...holidays[0], name: "x", idx: 1 }]), [{ holiday_date: "2026-12-06", description: "Sunday", weekly_off: 1 }])
})

test("hover card shows the date as DD-MM-YYYY", () => {
	assert.deepEqual(dayCard(holidays[0]), { title: "06-12-2026", lines: [{ label: "Leave", value: "Sunday" }, { label: "Type", value: "Weekly off" }] })
	assert.deepEqual(dayCard({ holiday_date: "2026-12-10", description: "", weekly_off: 0 }).lines, [{ label: "Leave", value: "—" }, { label: "Type", value: "Holiday" }])
})

test("Leave Allocation is a tab of the Time and Action page and uses styled hover cards only", () => {
	const sheet = readFileSync(new URL("../src/departments/planning/time-and-action/sheet/TimeAndActionSheet.vue", import.meta.url), "utf8")
	assert.match(sheet, /<Tab value="leave-allocation">Leave Allocation<\/Tab>/)
	assert.match(sheet, /<KeepAlive>\s*<FinishingAllocationTab v-if="tab === 'finishing-allocation'" ref="activeTab" @counts="finishingPending = pendingTotal\(\$event\)" \/>\s*<LeaveAllocationTab v-else-if="tab === 'leave-allocation'" ref="activeTab" \/>\s*<\/KeepAlive>/)
	assert.match(sheet, /await \(sheetTab\.value \? autosave\.settle\(\) : activeTab\.value\?\.settle\(\)\)/)
	assert.match(sheet, /watch\(sheetTab, \(next, previous\) => \{ if \(next && !previous\) load\(\) \}\)/)
	const tab = readFileSync(new URL("../src/departments/planning/time-and-action/leave-allocation/LeaveAllocationTab.vue", import.meta.url), "utf8")
	assert.match(tab, /doctype="YRP Work Station"/)
	assert.doesNotMatch(tab, /\stitle=|:title=/)
})
