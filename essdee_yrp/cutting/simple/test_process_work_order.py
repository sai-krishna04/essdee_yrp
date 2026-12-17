import json
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase, UnitTestCase
from frappe.utils import add_days, nowdate

from essdee_yrp.cutting.simple import lot_workspace
from essdee_yrp.cutting.simple import process_work_order as pwo

LOT = "SEED-LOT-002"
FROM_SUPPLIER = "Seed Cutting Unit"
TO_SUPPLIER = "Seed Stitching Unit"


class TestProcessQuantities(UnitTestCase):
	def test_cut_pieces_less_what_work_orders_of_the_process_take(self):
		lot = frappe._dict(
			name="LOT-1",
			lot_order_details=[
				frappe._dict(name="R1", item_variant="Tee-S", set_combination="{}", cut_qty=10),
				frappe._dict(name="R2", item_variant="Tee-M", set_combination="{}", cut_qty=8),
				frappe._dict(name="R3", item_variant="Tee-L", set_combination="{}", cut_qty=0),
			],
		)
		with patch.object(pwo, "get_process_taken", return_value={("Tee-S", "{}"): 4, ("Tee-M", "{}"): 8}):
			rows = pwo.get_uncommitted_cut_quantities(lot, "Stitching")
		self.assertEqual(rows, [{"source_row": "R1", "qty": 6}])

	def test_save_checks_rate_date_and_suppliers(self):
		with (
			patch.object(pwo, "check_simple_user"),
			patch.object(pwo.frappe.db, "exists", return_value=True),
		):
			for rate, date, message in (
				(0, add_days(nowdate(), 1), "Rate"),
				(5, add_days(nowdate(), -1), "before today"),
			):
				with self.assertRaisesRegex(frappe.ValidationError, message):
					pwo.create_process_work_order("LOT-1", "Stitching", "A", "B", rate, date, "[]")


class TestCreateProcessWorkOrder(IntegrationTestCase):
	def setUp(self):
		if not frappe.db.exists("SD YRP Lot", LOT):
			self.skipTest(f"Seed lot {LOT} is not on this site")
		try:
			self.preview = pwo.get_process_preview(LOT)
		except frappe.ValidationError:
			self.skipTest(f"Lot {LOT} has no cut pieces left")

	def create(self, pieces, make_dc=0, accessories=None):
		return pwo.create_process_work_order(
			LOT,
			self.preview["process"],
			FROM_SUPPLIER,
			TO_SUPPLIER,
			8,
			add_days(nowdate(), 5),
			json.dumps(pieces),
			make_dc,
			json.dumps(accessories or []),
		)

	def test_work_order_is_made_for_the_typed_pieces_only(self):
		first = self.preview["pieces"][0]
		result = self.create([{"source_row": first["source_row"], "qty": 5}])
		self.assertIsNone(result["delivery_challan"])
		work_order = frappe.get_doc("YRP Work Order", result["work_order"])
		self.assertEqual((work_order.docstatus, work_order.process_name), (1, self.preview["process"]))
		self.assertEqual(sum(row.quantity for row in work_order.work_order_calculated_items), 5)
		self.assertEqual({row.process_cost for row in work_order.receivables}, {result["process_cost"]})
		balance = {row["source_row"]: row["balance"] for row in pwo.get_process_preview(LOT)["pieces"]}
		self.assertEqual(balance[first["source_row"]], first["balance"] - 5)

	def test_pieces_above_their_balance_are_blocked(self):
		first = self.preview["pieces"][0]
		with self.assertRaisesRegex(frappe.ValidationError, "more than the balance"):
			self.create([{"source_row": first["source_row"], "qty": first["balance"] + 1}])

	def test_make_dc_sends_every_panel_and_the_typed_accessories(self):
		pieces = [{"source_row": row["source_row"], "qty": row["balance"]} for row in self.preview["pieces"]]
		accessories = [{**row, "qty": 0} for row in self.preview["accessories"]]
		result = self.create(pieces, 1, accessories)
		challan = frappe.get_doc("YRP Delivery Challan", result["delivery_challan"])
		self.assertEqual(challan.docstatus, 1)
		if challan.is_internal_unit:
			self.assertEqual(challan.transfer_complete, 1)
		work_order = frappe.get_doc("YRP Work Order", result["work_order"])
		ipd = frappe.get_cached_doc("YRP Item Production Detail", work_order.production_detail)
		panels = sum(row.qty for row in work_order.deliverables if pwo.is_panel(row, ipd))
		self.assertGreater(panels, 0)
		self.assertEqual(sum(row.delivered_quantity for row in challan.items), panels)


class TestLotWorkOrdersTab(IntegrationTestCase):
	def setUp(self):
		if not frappe.db.exists("SD YRP Lot", LOT):
			self.skipTest(f"Seed lot {LOT} is not on this site")

	def test_work_orders_tab_lists_every_work_order_of_the_lot(self):
		names = [row.name for row in pwo.get_lot_simple_work_orders(LOT)]
		existing = frappe.get_all("YRP Work Order", filters={"lot": LOT, "docstatus": ["<", 2]}, pluck="name")
		self.assertEqual(set(names), set(existing))


class TestLotStatus(UnitTestCase):
	def status(self, current, open_statuses, entries):
		cutting = [frappe._dict(name=f"WO-{i}", open_status=s) for i, s in enumerate(open_statuses)]
		with patch.object(lot_workspace, "get_current_process", return_value=current):
			return lot_workspace.get_lot_status("LOT-1", cutting, entries)

	def test_status_follows_the_current_work_order(self):
		self.assertEqual(self.status("Stitching", ["Close"], 3), "Stitching")
		self.assertEqual(self.status(None, ["Open"], 0), "Not Started")
		self.assertEqual(self.status(None, ["Open"], 2), "Cutting")
		self.assertEqual(self.status(None, ["Close"], 2), "Closed")
