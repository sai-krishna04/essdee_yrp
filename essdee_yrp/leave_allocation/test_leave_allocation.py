import frappe

from essdee_yrp.cutting_allocation import test_allocation as cutting_tests
from essdee_yrp.finishing_allocation.test_allocation import UNITS, make_allocation, planned_lot, row_dates
from essdee_yrp.leave_allocation import web
from essdee_yrp.leave_allocation.holidays import get_work_station_calendar
from essdee_yrp.time_and_action.testing import TimeAndActionTestCase, make_action, use_company_holidays

WORK_STATION = "YRP Work Station"
SETTINGS = "SD YRP T and A Settings"


def make_work_station(holiday_list=None):
	return (
		frappe.get_doc(
			{
				"doctype": WORK_STATION,
				"workstation_name": f"LA-TEST-{frappe.generate_hash(length=6)}",
				"action": make_action("TA-TEST-CUT"),
				"holiday_list": holiday_list,
			}
		)
		.insert()
		.name
	)


def leave_days(payload):
	return [(str(row["holiday_date"]), row["description"]) for row in payload["holidays"]]


def save(work_station, days):
	rows = [{"holiday_date": day, "description": "Leave", "weekly_off": 0} for day in days]
	return web.save_work_station_holidays(work_station, frappe.as_json(rows))


class TestWorkStationHolidays(TimeAndActionTestCase):
	def setUp(self):
		self.company_list = use_company_holidays(["2026-12-06", "2026-12-13"])
		self.work_station = make_work_station()

	def test_new_work_station_shows_the_company_holidays_unsaved(self):
		payload = web.get_work_station_holidays(self.work_station)
		self.assertEqual(payload["holiday_list"], self.company_list)
		self.assertFalse(payload["has_custom_holidays"])
		self.assertEqual(leave_days(payload), [("2026-12-06", "Test"), ("2026-12-13", "Test")])
		self.assertFalse(frappe.get_doc(WORK_STATION, self.work_station).holidays)

	def test_work_station_holiday_list_is_the_default_over_the_company(self):
		own = use_company_holidays(["2026-12-25"])
		use_company_holidays([])
		frappe.db.set_value(WORK_STATION, self.work_station, "holiday_list", own)
		self.assertEqual(
			leave_days(web.get_work_station_holidays(self.work_station)), [("2026-12-25", "Test")]
		)

	def test_save_stores_the_leave_days_on_the_work_station(self):
		save(self.work_station, ["2026-12-13", "2026-12-02"])
		payload = web.get_work_station_holidays(self.work_station)
		self.assertTrue(payload["has_custom_holidays"])
		self.assertEqual(leave_days(payload), [("2026-12-02", "Leave"), ("2026-12-13", "Leave")])

	def test_saving_no_days_keeps_an_empty_custom_calendar(self):
		save(self.work_station, [])
		payload = web.get_work_station_holidays(self.work_station)
		self.assertTrue(payload["has_custom_holidays"])
		self.assertEqual(payload["holidays"], [])
		self.assertEqual(get_work_station_calendar(self.work_station).dates, frozenset())

	def test_default_work_station_saves_when_another_action_has_a_default(self):
		make_action("TA-TEST-SEW")
		other = make_work_station()
		frappe.db.set_value(WORK_STATION, other, {"action": "TA-TEST-SEW", "default": 1})
		frappe.db.set_value(WORK_STATION, self.work_station, "default", 1)
		save(self.work_station, ["2026-12-02"])
		self.assertTrue(web.get_work_station_holidays(self.work_station)["has_custom_holidays"])

	def test_duplicate_dates_are_refused(self):
		with self.assertRaises(frappe.ValidationError):
			save(self.work_station, ["2026-12-02", "2026-12-02"])

	def test_reset_stores_the_default_holidays(self):
		save(self.work_station, ["2026-12-02"])
		payload = web.reset_work_station_holidays(self.work_station)
		self.assertEqual(leave_days(payload), [("2026-12-06", "Test"), ("2026-12-13", "Test")])
		self.assertEqual(len(frappe.get_doc(WORK_STATION, self.work_station).holidays), 2)

	def test_calendar_uses_saved_days_within_the_default_list_range(self):
		default = get_work_station_calendar(self.work_station)
		self.assertEqual({str(day) for day in default.dates}, {"2026-12-06", "2026-12-13"})
		save(self.work_station, ["2026-12-02"])
		calendar = get_work_station_calendar(self.work_station)
		self.assertEqual({str(day) for day in calendar.dates}, {"2026-12-02"})
		self.assertEqual((calendar.from_date, calendar.to_date), (default.from_date, default.to_date))


class TestFinishingAllocationLeaveDays(TimeAndActionTestCase):
	def setUp(self):
		use_company_holidays([])
		self.work_station = make_work_station()
		self.lot = planned_lot(24000)

	def test_unit_work_station_leave_days_shift_and_reschedule_the_dates(self):
		doc = make_allocation(UNITS[0], "2026-12-01", [{"lot": self.lot, "target": 12000}])
		doc.work_station = self.work_station
		doc.save()
		self.assertEqual(row_dates(doc)[0], ("2026-12-01", "2026-12-03"))
		result = save(self.work_station, ["2026-12-02"])
		self.assertEqual(result["rescheduled"]["finishing_allocations"], [doc.name])
		doc.reload()
		self.assertEqual(row_dates(doc)[0], ("2026-12-01", "2026-12-04"))


class TestCuttingAllocationLeaveDays(TimeAndActionTestCase):
	setUp = cutting_tests.TestCuttingAllocation.setUp
	make_time_and_action = cutting_tests.TestCuttingAllocation.make_time_and_action
	stored = cutting_tests.TestCuttingAllocation.stored
	allocate_two = cutting_tests.TestCuttingAllocation.allocate_two

	def save(self, name, **values):
		return cutting_tests.web.save_cutting_allocation(name, frappe.as_json(values))

	def test_cutting_type_work_station_leave_days_shift_and_reschedule_the_dates(self):
		work_station = make_work_station()
		frappe.get_doc(SETTINGS).update({"machine_cutting_work_station": work_station}).save()
		self.allocate_two()
		self.assertEqual(self.stored(self.first), (2.0, "2026-12-01", "2026-12-03", "2026-12-04"))
		result = save(work_station, ["2026-12-02"])
		self.assertEqual(result["rescheduled"]["cutting_types"], ["Machine"])
		self.assertEqual(self.stored(self.first), (2.0, "2026-12-01", "2026-12-04", "2026-12-05"))

	def test_choosing_the_cutting_work_station_reschedules_the_type(self):
		work_station = make_work_station()
		save(work_station, ["2026-12-02"])
		self.allocate_two()
		frappe.get_doc(SETTINGS).update({"machine_cutting_work_station": work_station}).save()
		self.assertEqual(self.stored(self.first), (2.0, "2026-12-01", "2026-12-04", "2026-12-05"))


class TestLeaveAllocationPermissions(TimeAndActionTestCase):
	def test_production_planner_edits_work_station_leave_days_without_creating_stations(self):
		from essdee_yrp.mrp_role_permissions import ensure_mrp_role_permissions

		ensure_mrp_role_permissions()
		frappe.clear_cache(doctype=WORK_STATION)
		rows = [
			row
			for row in frappe.get_meta(WORK_STATION).permissions
			if row.role == "Production Planner" and not row.permlevel
		]
		self.assertTrue(any(row.read for row in rows) and any(row.write for row in rows))
		self.assertFalse(any(row.create or row.delete for row in rows))
