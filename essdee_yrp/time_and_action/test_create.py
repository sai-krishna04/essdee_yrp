import frappe
from frappe.utils import getdate

from essdee_yrp.api.duplicate import get_duplicate_values
from essdee_yrp.leave_allocation.holidays import set_holidays
from essdee_yrp.time_and_action.create import create_time_and_action, get_schedule_preview
from essdee_yrp.time_and_action.holidays import get_company_holidays
from essdee_yrp.time_and_action.schedule import ScheduleRow, build_schedule
from essdee_yrp.time_and_action.testing import (
	TimeAndActionTestCase,
	make_action,
	make_lot,
	make_master,
	use_company_holidays,
)
from essdee_yrp.time_and_action.update import update_start_date

STEPS = [("TA-TEST-YARN", 2), ("TA-TEST-KNIT", 3), ("TA-TEST-TRIMS", 1), ("TA-TEST-CUT", 1)]
DEPENDENCIES = {"TA-TEST-KNIT": ["TA-TEST-YARN"], "TA-TEST-CUT": ["TA-TEST-KNIT", "TA-TEST-TRIMS"]}
START = "2026-11-02"


def submitted_production_order():
	"""A submitted Production Order with no linked Lot and no T&A, so a PO T&A can be created on it."""
	linked = set(frappe.get_all("SD YRP Lot", filters={"production_order": ["is", "set"]}, pluck="production_order"))
	planned = set(
		frappe.get_all("SD YRP Time and Action", filters={"against": "YRP Production Order"}, pluck="against_id")
	)
	for name in frappe.get_all("YRP Production Order", filters={"docstatus": 1}, pluck="name", order_by="creation desc"):
		if name not in linked | planned:
			return name
	raise AssertionError("erp-migration-test needs a submitted YRP Production Order without Lots or T&A")


def make_work_stations(action):
	"""A default and a second Work Station for a capacity-planned `action`."""
	frappe.db.set_value("SD YRP Action", action, "capacity_planning", 1)
	frappe.db.set_value("YRP Work Station", {"default": 1}, "default", 0)
	names = []
	for is_default in (1, 0):
		doc = frappe.get_doc(
			{
				"doctype": "YRP Work Station",
				"workstation_name": f"TA-TEST-{frappe.generate_hash(length=6)}",
				"action": action,
				"default": is_default,
			}
		).insert()
		names.append(doc.name)
	return names


def step_rows(master):
	return (
		[(row.action, row.lead_time, row.department) for row in master.details],
		[(row.action, row.dependent_action) for row in master.action_master_dependent_details],
	)


class TestCreateTimeAndAction(TimeAndActionTestCase):
	def setUp(self):
		use_company_holidays(["2026-11-08", "2026-11-15"])
		self.master = make_master(STEPS, DEPENDENCIES)

	def test_create_lot_ta_builds_rows_from_master(self):
		lot = make_lot()
		doc = frappe.get_doc(
			"SD YRP Time and Action", create_time_and_action("SD YRP Lot", lot, self.master.name, START)
		)
		expected = build_schedule(
			[ScheduleRow(action, lead) for action, lead in STEPS], DEPENDENCIES, START, get_company_holidays()
		)
		self.assertEqual([row.action for row in doc.details], [action for action, _lead in STEPS])
		self.assertEqual({row.action: getdate(row.date) for row in doc.details}, expected)
		self.assertEqual({row.action: getdate(row.rescheduled_date) for row in doc.details}, expected)
		self.assertEqual(getdate(doc.end_date), expected["TA-TEST-CUT"])
		self.assertEqual(len(doc.dependent_details), 3)
		self.assertTrue(doc.name.startswith("TA-"))

	def test_preview_matches_created_rows(self):
		preview = get_schedule_preview(self.master.name, START)
		self.assertEqual([row["action"] for row in preview], [action for action, _lead in STEPS])
		self.assertEqual(str(preview[-1]["date"]), "2026-11-10")

	def test_preview_returns_default_work_station(self):
		default, _other = make_work_stations("TA-TEST-CUT")
		preview = {
			row["action"]: row["work_station"] for row in get_schedule_preview(self.master.name, START)
		}
		self.assertEqual(preview["TA-TEST-CUT"], default)
		self.assertIsNone(preview["TA-TEST-YARN"])

	def test_create_honours_chosen_work_station(self):
		default, other = make_work_stations("TA-TEST-CUT")
		name = create_time_and_action(
			"SD YRP Lot", make_lot(), self.master.name, START, {"TA-TEST-CUT": other, "TA-TEST-YARN": None}
		)
		stations = {
			row.action: row.work_station for row in frappe.get_doc("SD YRP Time and Action", name).details
		}
		self.assertEqual(stations["TA-TEST-CUT"], other)
		self.assertIsNone(stations["TA-TEST-YARN"])
		default_name = create_time_and_action("SD YRP Lot", make_lot(), self.master.name, START)
		self.assertEqual(
			frappe.get_doc("SD YRP Time and Action", default_name).details[3].work_station, default
		)

	def test_create_accepts_work_stations_as_json_from_desk(self):
		_default, other = make_work_stations("TA-TEST-CUT")
		name = frappe.call(
			"essdee_yrp.time_and_action.create.create_time_and_action",
			against="SD YRP Lot",
			against_id=make_lot(),
			master=self.master.name,
			start_date=START,
			work_stations=frappe.as_json({"TA-TEST-CUT": other}),
		)
		self.assertEqual(frappe.get_doc("SD YRP Time and Action", name).details[3].work_station, other)

	def use_work_station_leave(self, *days):
		default, _other = make_work_stations("TA-TEST-CUT")
		set_holidays(
			frappe.get_doc("YRP Work Station", default),
			[{"holiday_date": day, "description": "Leave"} for day in days],
		)
		return default

	def cut_dates(self, name):
		row = frappe.get_doc("SD YRP Time and Action", name).details[3]
		return str(row.date), str(row.rescheduled_date)

	def test_action_dates_skip_the_work_station_leave_days(self):
		self.use_work_station_leave("2026-11-10")
		preview = {row["action"]: str(row["date"]) for row in get_schedule_preview(self.master.name, START)}
		self.assertEqual((preview["TA-TEST-KNIT"], preview["TA-TEST-CUT"]), ("2026-11-07", "2026-11-11"))
		name = create_time_and_action("SD YRP Lot", make_lot(), self.master.name, START)
		self.assertEqual(self.cut_dates(name), ("2026-11-11", "2026-11-11"))

	def test_saving_reschedules_with_the_work_station_leave_days(self):
		name = create_time_and_action("SD YRP Lot", make_lot(), self.master.name, START)
		self.assertEqual(self.cut_dates(name), ("2026-11-10", "2026-11-10"))
		work_station = self.use_work_station_leave("2026-11-10", "2026-11-11")
		doc = frappe.get_doc("SD YRP Time and Action", name)
		doc.details[3].work_station = work_station
		doc.save()
		self.assertEqual(self.cut_dates(name), ("2026-11-10", "2026-11-12"))
		update_start_date(name, START)
		self.assertEqual(self.cut_dates(name), ("2026-11-12", "2026-11-12"))

	def test_second_ta_for_same_lot_is_refused(self):
		lot = make_lot()
		create_time_and_action("SD YRP Lot", lot, self.master.name, START)
		with self.assertRaisesRegex(frappe.ValidationError, "already has"):
			create_time_and_action("SD YRP Lot", lot, self.master.name, START)

	def test_lot_of_po_with_ta_cannot_create(self):
		order = submitted_production_order()
		create_time_and_action("YRP Production Order", order, self.master.name, START)
		lot = make_lot(production_order=order)
		with self.assertRaisesRegex(frappe.ValidationError, "Convert to Lot T&A"):
			create_time_and_action("SD YRP Lot", lot, self.master.name, START)

	def test_po_with_lot_ta_cannot_create(self):
		order = submitted_production_order()
		lot = make_lot(production_order=order)
		create_time_and_action("SD YRP Lot", lot, self.master.name, START)
		with self.assertRaisesRegex(frappe.ValidationError, lot):
			create_time_and_action("YRP Production Order", order, self.master.name, START)

	def test_po_with_linked_lot_cannot_create(self):
		order = submitted_production_order()
		lot = make_lot(production_order=order)
		with self.assertRaisesRegex(frappe.ValidationError, f"{lot}.*Create the T&A from the Lot"):
			create_time_and_action("YRP Production Order", order, self.master.name, START)

	def test_po_without_linked_lot_can_create(self):
		order = submitted_production_order()
		name = create_time_and_action("YRP Production Order", order, self.master.name, START)
		self.assertEqual(frappe.db.get_value("SD YRP Time and Action", name, "against_id"), order)

	def test_against_must_be_lot_or_production_order(self):
		with self.assertRaises(frappe.ValidationError):
			create_time_and_action("Item", frappe.db.get_value("Item", {}), self.master.name, START)

	def test_editing_master_does_not_change_existing_ta(self):
		lot = make_lot()
		name = create_time_and_action("SD YRP Lot", lot, self.master.name, START)
		self.master.cancel()
		amended = frappe.copy_doc(self.master)
		amended.amended_from = self.master.name
		amended.details[0].lead_time = 9
		amended.submit()
		doc = frappe.get_doc("SD YRP Time and Action", name)
		doc.save()
		self.assertEqual(doc.details[0].lead_time, 2)
		self.assertEqual(str(doc.details[0].rescheduled_date), "2026-11-04")

	def test_master_dependency_must_be_earlier_row(self):
		with self.assertRaisesRegex(frappe.ValidationError, "earlier"):
			make_master([("TA-TEST-A", 1), ("TA-TEST-B", 1)], {"TA-TEST-A": ["TA-TEST-B"]})

	def test_master_self_dependency_is_refused(self):
		with self.assertRaisesRegex(frappe.ValidationError, "itself"):
			make_master([("TA-TEST-A", 1)], {"TA-TEST-A": ["TA-TEST-A"]})

	def test_master_duplicate_action_is_refused(self):
		with self.assertRaisesRegex(frappe.ValidationError, "more than once"):
			make_master([("TA-TEST-A", 1), ("TA-TEST-A", 2)], {})

	def test_draft_master_is_refused_for_preview(self):
		draft = make_master(STEPS, DEPENDENCIES, submit=False)
		with self.assertRaisesRegex(frappe.ValidationError, "not submitted"):
			get_schedule_preview(draft.name, START)

	def test_draft_master_is_refused_for_create(self):
		draft = make_master(STEPS, DEPENDENCIES, submit=False)
		with self.assertRaisesRegex(frappe.ValidationError, "not submitted"):
			create_time_and_action("SD YRP Lot", make_lot(), draft.name, START)

	def test_submitted_master_is_accepted(self):
		self.assertEqual(self.master.docstatus, 1)
		name = create_time_and_action("SD YRP Lot", make_lot(), self.master.name, START)
		self.assertEqual(frappe.db.get_value("SD YRP Time and Action", name, "master"), self.master.name)

	def test_disabled_master_is_refused(self):
		frappe.db.set_value("SD YRP Action Master", self.master.name, "disable", 1)
		with self.assertRaisesRegex(frappe.ValidationError, "disabled"):
			get_schedule_preview(self.master.name, START)
		with self.assertRaisesRegex(frappe.ValidationError, "disabled"):
			create_time_and_action("SD YRP Lot", make_lot(), self.master.name, START)

	def test_master_lead_time_zero_is_refused(self):
		with self.assertRaisesRegex(frappe.ValidationError, "Lead Time"):
			make_master([("TA-TEST-A", 1), ("TA-TEST-B", 0)], {})

	def test_master_without_actions_is_refused(self):
		with self.assertRaisesRegex(frappe.ValidationError, "at least one"):
			make_master([], {})

	def test_master_dependency_without_action_is_refused(self):
		master = make_master([("TA-TEST-A", 1), ("TA-TEST-B", 1)], {}, submit=False)
		master.append("action_master_dependent_details", {"action": "TA-TEST-B"})
		with self.assertRaisesRegex(frappe.ValidationError, "Dependent Action"):
			master.save()

	def test_action_lead_time_zero_is_refused(self):
		action = frappe.get_doc("SD YRP Action", make_action("TA-TEST-A"))
		action.lead_time = 0
		with self.assertRaisesRegex(frappe.ValidationError, "Lead Time"):
			action.save()

	def test_master_duplicate_copies_steps_into_new_master(self):
		values = get_duplicate_values("SD YRP Action Master", self.master.name)
		self.assertEqual(values["docstatus"], 0)
		self.assertNotIn("amended_from", values)
		copy = frappe.get_doc(values).insert()
		self.assertNotEqual(copy.name, self.master.name)
		self.master.reload()
		self.assertEqual(step_rows(copy), step_rows(self.master))
		self.assertEqual(self.master.docstatus, 1)
		self.assertEqual(copy.lead_time, self.master.lead_time)
