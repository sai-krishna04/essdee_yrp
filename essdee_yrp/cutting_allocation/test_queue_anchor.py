import json
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import frappe
from frappe.utils import getdate

from essdee_yrp.cutting_allocation import allocation
from essdee_yrp.time_and_action.holidays import HolidayCalendar

# yrp.essdee.fit queues on 07-12-2026 after the bad reschedule; expected = the stored dates before that deploy.
PROD = json.loads((Path(__file__).parent / "test_queue_anchor_prod.json").read_text())
DATE_FIELDS = ("planned_cutting_start_date", "planned_cutting_end_date", "planned_cutting_dispatch_date")


def make_rows(cutting_type):
	return [
		frappe._dict(
			name=name,
			cutting_priority=priority,
			qty=qty,
			cutting_target=target,
			fixed_cutting_start_date=fixed,
			planned_cutting_start_date=start,
			planned_cutting_end_date=end,
		)
		for name, priority, qty, target, fixed, start, end, _closed in PROD[cutting_type]["rows"]
	]


def schedule(cutting_type):
	"""Run schedule_cutting_type on the prod rows without a database."""
	rows = make_rows(cutting_type)
	closed = {row[0] for row in PROD[cutting_type]["rows"] if row[7]}
	calendar = HolidayCalendar(
		frozenset(getdate(day) for day in PROD["holidays"]), getdate("2026-04-01"), getdate("2027-03-31")
	)
	database = SimpleNamespace(set_value=lambda *args, **kwargs: None)
	with (
		patch.object(allocation, "get_cutting_rows", return_value=rows),
		patch.object(allocation, "get_closed_names", return_value=closed),
		patch.object(allocation, "get_cutting_calendar", return_value=calendar),
		patch.object(allocation, "frappe", SimpleNamespace(db=database)),
	):
		allocation.schedule_cutting_type(cutting_type)
	return {row.name: row for row in rows}


def get_dates(row):
	return [str(row[field]) if row[field] else None for field in DATE_FIELDS]


class TestQueueAnchor(TestCase):
	def test_machine_start_skips_the_target_zero_row_and_restores_every_date(self):
		rows = schedule("Machine")
		expected = PROD["Machine"]["expected"]
		self.assertEqual(len(expected), 21)
		self.assertEqual({name: get_dates(rows[name]) for name in expected}, expected)
		starts = {
			name: str(row.fixed_cutting_start_date)
			for name, row in rows.items()
			if row.fixed_cutting_start_date
		}
		self.assertEqual(starts, {"TA-2026-00009": "2026-07-08"})

	def test_closed_rows_keep_their_dates(self):
		rows = schedule("Machine")
		for name, *_values, end, closed in PROD["Machine"]["rows"]:
			if closed:
				self.assertEqual(str(rows[name].planned_cutting_end_date), str(end))

	def test_manual_queue_is_unchanged(self):
		rows = schedule("Manual")
		expected = PROD["Manual"]["expected"]
		self.assertEqual({name: get_dates(rows[name]) for name in expected}, expected)
		self.assertEqual(str(rows["TA-2026-00157"].fixed_cutting_start_date), "2026-11-25")
