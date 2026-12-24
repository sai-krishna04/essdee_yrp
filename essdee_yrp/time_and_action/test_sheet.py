from unittest.mock import patch

import frappe

from essdee_yrp.time_and_action import sheet
from essdee_yrp.time_and_action.create import create_time_and_action
from essdee_yrp.time_and_action.sheet import get_time_and_action_sheet
from essdee_yrp.time_and_action.test_create import submitted_production_order
from essdee_yrp.time_and_action.test_rules import DEPENDENCIES, STEPS, save_actuals, set_window
from essdee_yrp.time_and_action.testing import (
	TimeAndActionTestCase,
	add_cut_rows,
	make_lot,
	make_master,
	use_company_holidays,
)

TIME_AND_ACTION = "SD YRP Time and Action"


class TestTimeAndActionSheet(TimeAndActionTestCase):
	def setUp(self):
		use_company_holidays([], "2025-01-01", "2028-12-31")
		set_window(3650, 3650)
		self.master = make_master(STEPS, DEPENDENCIES)
		self.lot = make_lot()
		add_cut_rows(self.lot, 300, 180)
		self.name = create_time_and_action("SD YRP Lot", self.lot, self.master.name, "2026-11-02")

	def sheet_row(self, **filters):
		payload = get_time_and_action_sheet(masters=[self.master.name], **filters)
		return payload, {row["name"]: row for row in payload["rows"]}.get(self.name)

	def test_master_steps_are_the_columns_in_action_order(self):
		payload, _row = self.sheet_row()
		self.assertEqual([step["action"] for step in payload["steps"]], [action for action, _ in STEPS])
		self.assertEqual([row["name"] for row in payload["rows"]], [self.name])

	def test_row_carries_lot_item_qty_and_master(self):
		_, row = self.sheet_row()
		expected = frappe.db.get_value(TIME_AND_ACTION, self.name, ["item", "qty", "status"], as_dict=True)
		self.assertEqual(
			(row["against"], row["lot"], row["item"], row["qty"], row["status"]),
			("SD YRP Lot", self.lot, expected.item, expected.qty, expected.status),
		)
		self.assertEqual((row["master"], row["master_description"]), (self.master.name, "TA-TEST master"))
		self.assertEqual(row["cutting_qty"], 480)

	def test_step_cells_hold_planned_rescheduled_and_actual_dates(self):
		first = STEPS[0][0]
		save_actuals(self.name, {first: "2026-11-09"})
		_, row = self.sheet_row()
		detail = frappe.db.get_value(
			"SD YRP Time and Action Detail",
			{"parent": self.name, "action": first},
			["date", "rescheduled_date", "date_diff", "lead_time"],
			as_dict=True,
		)
		cell = row["steps"][first]
		self.assertEqual(str(cell["actual"]), "2026-11-09")
		self.assertEqual((cell["planned"], cell["rescheduled"]), (detail.date, detail.rescheduled_date))
		self.assertEqual((cell["diff"], cell["lead_time"]), (detail.date_diff, detail.lead_time))
		self.assertIsNone(row["steps"][STEPS[1][0]]["actual"])

	def test_stage_is_the_first_action_without_an_actual(self):
		self.assertEqual(self.sheet_row()[1]["stage"], f"Waiting for {STEPS[0][0]}")
		save_actuals(self.name, {STEPS[0][0]: "2026-11-09"})
		_, row = self.sheet_row()
		self.assertEqual((row["stage"], row["status"]), (f"Waiting for {STEPS[1][0]}", "In Progress"))

	def test_filters_status_and_search(self):
		self.assertIsNotNone(self.sheet_row(search=self.lot[-6:])[1])
		self.assertIsNone(self.sheet_row(search="TA-NO-SUCH-LOT")[1])
		self.assertIsNone(self.sheet_row(status="Completed")[1])
		self.assertIsNotNone(self.sheet_row(status="")[1])

	def test_masters_filter_accepts_a_json_list(self):
		names = [
			row["name"]
			for row in get_time_and_action_sheet(masters=frappe.as_json([self.master.name]))["rows"]
		]
		self.assertEqual(names, [self.name])

	def test_season_filter_follows_the_lot(self):
		self.assertIsNone(self.sheet_row(season="TA-NO-SUCH-SEASON")[1])

	def test_reads_with_one_query(self):
		with patch.object(sheet.frappe, "get_doc", side_effect=AssertionError("no per-row get_doc")):
			self.sheet_row()

	def test_needs_time_and_action_read(self):
		with patch.object(sheet.frappe, "has_permission", return_value=False):
			self.assertRaises(frappe.PermissionError, get_time_and_action_sheet)

	def test_steps_merge_masters_in_their_own_order(self):
		without = ["FABRIC", "CUTTING", "SEWING", "DISPATCH"]
		with_embellishment = ["FABRIC", "CUTTING", "EMBELLISHMENT", "SEWING", "DISPATCH"]
		self.assertEqual(
			sheet.merge_step_order([without, with_embellishment]),
			["FABRIC", "CUTTING", "EMBELLISHMENT", "SEWING", "DISPATCH"],
		)

	def test_stage_follows_the_delivery_plan_labels(self):
		def steps(*actions, done=()):
			return {action: {"actual": "2026-11-09" if action in done else None} for action in actions}

		flow = (
			"Fabric receiving",
			"FILE RECEIPT AND SAMPLE EVALUATION",
			"PPM",
			"CUTTING",
			"SEWING",
			"DISPATCH",
		)
		cases = [
			(steps(*flow), "Fabric not received"),
			(steps(*flow, done=flow[:1]), "File not received"),
			(steps(*flow, done=flow[:2]), "Waiting for PPM"),
			(steps(*flow, done=flow[:3]), "In cutting"),
			(steps(*flow, done=flow[:4]), "In sewing"),
			(steps(*flow, done=flow[:5]), "Ready for dispatch"),
			(steps(*flow, done=("Fabric receiving", "DISPATCH")), "Dispatched"),
			(steps("FABRIC RECEIPT  including collar", "IRONNING AND PACKING"), "Fabric not received"),
			(steps("EMBLISHMENT", "IRONNING AND PACKING", done=("EMBLISHMENT",)), "In ironing"),
			(steps("BUDGET", "P and L", done=("BUDGET", "P and L")), "Completed"),
		]
		for case, expected in cases:
			self.assertEqual(sheet.get_stage(case), expected)

	def test_row_is_completed_once_its_last_action_has_an_actual_date(self):
		def record(name, action, actual=None):
			return frappe._dict(name=name, action=action, actual=actual)

		payload = sheet.group_sheet_rows(
			[
				record("A", "CUTTING", "2026-11-01"),
				record("A", "DISPATCH", "2026-11-09"),
				record("A", "COMPLETED"),
				record("B", "CUTTING"),
				record("B", "DISPATCH", "2026-11-09"),
				record("B", "COMPLETED", "2026-11-10"),
			]
		)
		self.assertEqual(
			{row["name"]: row["is_completed"] for row in payload["rows"]}, {"A": False, "B": True}
		)

	def test_completed_lots_are_those_whose_time_and_action_last_action_is_done(self):
		self.assertEqual(sheet.get_completed_lots([self.lot]), set())
		save_actuals(self.name, {action: "2026-11-09" for action, _ in STEPS})
		self.assertEqual(sheet.get_completed_lots([self.lot]), {self.lot})
		self.assertEqual(sheet.get_completed_lots([]), set())

	def test_lot_stage_is_the_sheet_status_of_its_time_and_action(self):
		self.assertEqual(sheet.get_lot_stages([self.lot]), {self.lot: f"Waiting for {STEPS[0][0]}"})
		save_actuals(self.name, {STEPS[0][0]: "2026-11-09"})
		self.assertEqual(sheet.get_lot_stages([self.lot]), {self.lot: f"Waiting for {STEPS[1][0]}"})
		self.assertEqual(sheet.get_lot_stages([make_lot()]), {})
		self.assertEqual(sheet.get_lot_stages([]), {})

	def test_lot_and_production_order_rows_fill_their_own_column(self):
		order = submitted_production_order()
		order_name = create_time_and_action("YRP Production Order", order, self.master.name, "2026-11-02")
		rows = {row["name"]: row for row in get_time_and_action_sheet(masters=[self.master.name])["rows"]}
		self.assertEqual((rows[self.name]["lot"], rows[self.name]["ppo"]), (self.lot, None))
		self.assertEqual((rows[order_name]["lot"], rows[order_name]["ppo"]), (None, order))

	def test_pending_qty_is_the_qty_not_yet_dispatched(self):
		frappe.db.set_value(TIME_AND_ACTION, self.name, "qty", 104)
		with patch.object(sheet.LotProgress, "dispatched_pieces", {self.lot: 20}):
			_, row = self.sheet_row()
		self.assertEqual((row["qty"], row["dispatched_qty"], row["pending_qty"]), (104, 20, 84))

	def test_tab_rows_follow_the_machine_and_manual_tab_counts(self):
		manual_lot = make_lot()
		manual = create_time_and_action("SD YRP Lot", manual_lot, self.master.name, "2026-11-02")
		frappe.db.set_value(TIME_AND_ACTION, manual, {"cutting_type": "Manual", "qty": 50})
		frappe.db.set_value(TIME_AND_ACTION, self.name, "qty", 104)
		with patch.object(sheet.LotProgress, "dispatched_pieces", {self.lot: 20, manual_lot: 50}):
			rows = {row.name: row for row in sheet.get_sheet_tab_rows([self.lot, manual_lot])}
		self.assertEqual(
			(rows[self.name].tab, rows[self.name].lot, rows[self.name].pending_qty), ("Machine", self.lot, 84)
		)
		self.assertTrue(rows[self.name].is_pending)
		self.assertEqual(
			(rows[manual].tab, rows[manual].pending_qty, rows[manual].is_pending), ("Manual", 0, False)
		)

	def test_production_order_tab_row_is_pending_with_its_full_qty(self):
		order = submitted_production_order()
		name = create_time_and_action("YRP Production Order", order, self.master.name, "2026-11-02")
		row = next(row for row in sheet.get_sheet_tab_rows() if row.name == name)
		self.assertEqual((row.lot, row.ppo, row.tab, row.is_pending), (None, order, "Machine", True))
		self.assertEqual(row.pending_qty, frappe.db.get_value(TIME_AND_ACTION, name, "qty"))

	def test_time_and_action_with_its_last_action_done_is_not_pending(self):
		self.assertTrue(next(row for row in sheet.get_sheet_tab_rows([self.lot])).is_pending)
		save_actuals(self.name, {action: "2026-11-09" for action, _ in STEPS})
		self.assertEqual(sheet.get_completed_time_and_actions([self.name]), {self.name})
		self.assertFalse(next(row for row in sheet.get_sheet_tab_rows([self.lot])).is_pending)
		self.assertEqual(sheet.get_completed_time_and_actions([]), set())

	def test_tab_counts_match_the_sheet_tabs_with_show_completed_off(self):
		save_actuals(self.name, {action: "2026-11-09" for action, _ in STEPS})
		rows = get_time_and_action_sheet(status="In Progress")["rows"]
		expected = {"Machine": 0, "Manual": 0}
		for row in rows:
			fully_dispatched = (row["dispatched_qty"] or 0) > 0 and row["pending_qty"] <= 0
			if (
				not fully_dispatched
				and not row["is_completed"]
				and (row["cutting_type"] or "Machine") in expected
			):
				expected[row["cutting_type"] or "Machine"] += 1
		self.assertEqual(sheet.get_pending_counts(sheet.get_sheet_tab_rows()), expected)
