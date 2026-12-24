from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase

from essdee_yrp.patches import renumber_open_cutting_queues as renumber


class TestRenumberOpenCuttingQueues(UnitTestCase):
	def test_a_queue_that_cannot_be_scheduled_is_skipped_and_logged(self):
		def schedule(cutting_type):
			if cutting_type == "Manual":
				frappe.throw("Holiday List X covers 01-04-2026 to 31-03-2027. Extend it to cover 01-04-2027.")

		with (
			patch.object(renumber, "resequence_priorities") as resequence,
			patch.object(renumber, "schedule_cutting_type", side_effect=schedule) as scheduled,
			patch.object(renumber.frappe, "log_error") as log_error,
		):
			renumber.execute()
		self.assertEqual([call.args[0] for call in scheduled.call_args_list], list(renumber.CUTTING_TYPES))
		self.assertEqual(resequence.call_count, len(renumber.CUTTING_TYPES))
		log_error.assert_called_once()
		self.assertIn("Manual", log_error.call_args.kwargs["title"])

	def test_a_schedulable_queue_is_kept(self):
		with patch.object(renumber, "resequence_priorities"), patch.object(renumber, "schedule_cutting_type"):
			self.assertTrue(renumber.renumber_queue("Machine"))
