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

	def test_simple_work_orders_includes_downstream_and_mapped_supplier_work_orders(self):
		from datetime import datetime

		cut_wo = frappe._dict(
			name="WO-CUT-1",
			lot="DEMO-LOT-001",
			item="RGB Tee",
			process_name="Cutting",
			supplier="Chengapalli Cutting Unit",
			supplier_name="Chengapalli Cutting Unit",
			open_status="Open",
			total_quantity=408,
			docstatus=1,
			creation=datetime(2026, 12, 25, 12, 0, 0),
		)
		iron_wo = frappe._dict(
			name="WO-IRON-1",
			lot="DEMO-LOT-001",
			item="RGB Tee",
			process_name="Ironing",
			supplier="Chengapalli Ironing Unit",
			supplier_name="Chengapalli Ironing Unit",
			open_status="Open",
			total_quantity=408,
			docstatus=1,
			creation=datetime(2026, 12, 25, 14, 0, 0),
		)
		with (
			patch.object(lot_workspace, "check_simple_user"),
			patch.object(lot_workspace, "get_unit_work_orders", side_effect=[[], [cut_wo]]),
			patch.object(lot_workspace, "get_stitching_work_orders", return_value=[]),
			patch.object(lot_workspace, "get_downstream_simple_work_orders", return_value=[iron_wo]),
			patch.object(lot_workspace, "get_user_mapped_supplier_work_orders", return_value=[iron_wo]),
			patch.object(lot_workspace, "get_user_units", return_value=[]),
		):
			result = lot_workspace.get_simple_work_orders()

		self.assertEqual([row["name"] for row in result["work_orders"]], ["WO-IRON-1", "WO-CUT-1"])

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

	def test_location_available_pieces_uses_minimum_complete_sets_at_location(self):
		lot = frappe._dict(
			name="LOT-1",
			lot_order_details=[
				frappe._dict(name="R1", item_variant="Tee-S"),
				frappe._dict(name="R2", item_variant="Tee-M"),
			],
		)
		ipd = frappe._dict(item="Tee")
		stock = {
			"Tee-Cut-S-Front": 10.0,
			"Tee-Cut-S-Back": 8.0,
			"Tee-Cut-S-Sleeve": 14.0,
			"Tee-Cut-M-Front": 5.0,
			"Tee-Cut-M-Back": 0.0,
		}

		def fake_deliverables(_lot, _ipd, _proc, rows):
			if rows[0]["source_row"] == "R1":
				return [
					{"item_variant": "Tee-Cut-S-Front", "qty": 1},
					{"item_variant": "Tee-Cut-S-Back", "qty": 1},
					{"item_variant": "Tee-Cut-S-Sleeve", "qty": 2},
					{"item_variant": "Elastic-S", "qty": 1},
				]
			return [
				{"item_variant": "Tee-Cut-M-Front", "qty": 1},
				{"item_variant": "Tee-Cut-M-Back", "qty": 1},
			]

		with (
			patch.object(pwo, "get_location_stock", return_value=stock),
			patch.object(pwo, "get_process_deliverables", side_effect=fake_deliverables),
			patch.object(pwo, "is_panel", side_effect=lambda row, _ipd: row["item_variant"].startswith("Tee-")),
		):
			rows = pwo.get_location_available_pieces(lot, ipd, "Stitching", FROM_SUPPLIER)
		# R1 limited by 14 sleeves / 2 = 7 complete pieces; R2 has 0 Back panels.
		self.assertEqual(rows, [{"source_row": "R1", "qty": 7.0}])

	def test_create_process_work_order_uses_full_location_qty_and_omits_zero_rows(self):
		available = [
			{"source_row": "R1", "qty": 10.0},
			{"source_row": "R2", "qty": 8.0},
			{"source_row": "R3", "qty": 6.0},
		]
		entered_payload = [
			{"source_row": "R1", "qty": 3.0},
			{"source_row": "R2", "qty": 0.0},
			{"source_row": "R3", "qty": 2.0},
		]
		fake_wo = frappe._dict(name="WO-1", process_cost="PC-1", deliverables=[])
		with (
			patch.object(pwo, "check_simple_user"),
			patch.object(pwo, "get_valid_process", return_value="Stitching"),
			patch.object(pwo.frappe.db, "exists", return_value=True),
			patch.object(pwo.frappe.db, "get_value", return_value="LOT-1"),
			patch.object(pwo, "get_lot_and_ipd", return_value=(frappe._dict(name="LOT-1"), frappe._dict(item="Tee"))),
			patch.object(pwo, "get_location_available_pieces", return_value=available),
			patch.object(pwo, "make_process_work_order", return_value=fake_wo) as make_wo,
			patch.object(pwo, "get_dc_quantities", return_value={("Tee-Cut-S-Front", "{}"): 3.0}) as dc_qty,
			patch.object(pwo, "make_delivery_challan", return_value="DC-1") as make_dc,
		):
			result = pwo.create_process_work_order(
				"LOT-1", "Stitching", FROM_SUPPLIER, TO_SUPPLIER, 8, add_days(nowdate(), 2), json.dumps(entered_payload), make_dc=1
			)
		# Work Order gets full location qty for non-zero rows only (R2 with qty 0 is omitted); DC gets entered qty.
		self.assertEqual(make_wo.call_args.args[6], [{"source_row": "R1", "qty": 10.0}, {"source_row": "R3", "qty": 6.0}])
		self.assertEqual(dc_qty.call_args.args[4], [{"source_row": "R1", "qty": 3.0}, {"source_row": "R3", "qty": 2.0}])
		make_dc.assert_called_once()
		self.assertEqual(result["work_order"], "WO-1")
		self.assertEqual(result["delivery_challan"], "DC-1")


class TestCreateProcessWorkOrder(IntegrationTestCase):
	def setUp(self):
		if not frappe.db.exists("SD YRP Lot", LOT):
			self.skipTest(f"Seed lot {LOT} is not on this site")
		try:
			self.preview = pwo.get_process_preview(LOT, from_location=FROM_SUPPLIER)
		except frappe.ValidationError:
			self.skipTest(f"Lot {LOT} has no available stock at {FROM_SUPPLIER}")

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

	def test_work_order_is_made_for_full_location_available_qty_omitting_zero_rows(self):
		first = self.preview["pieces"][0]
		result = self.create([{"source_row": first["source_row"], "qty": min(5, first["balance"])}])
		self.assertIsNone(result["delivery_challan"])
		work_order = frappe.get_doc("YRP Work Order", result["work_order"])
		self.assertEqual((work_order.docstatus, work_order.process_name), (1, self.preview["process"]))
		self.assertEqual(sum(row.quantity for row in work_order.work_order_calculated_items), first["balance"])
		self.assertEqual({row.process_cost for row in work_order.receivables}, {result["process_cost"]})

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
			self.assertEqual(challan.transfer_complete, 0)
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


class TestRecentProcessRate(UnitTestCase):
	def test_get_recent_process_rate_matches_exact_process_item_supplier(self):
		from essdee_yrp.cutting.simple import add_lot

		rows = [
			frappe._dict(name="PC-NON-FLAT", lot="LOT-OLD", from_date="2026-12-20"),
			frappe._dict(name="PC-LATEST", lot="LOT-PREV", from_date="2026-12-21"),
		]
		with (
			patch.object(add_lot, "check_simple_user"),
			patch.object(frappe.db, "exists", return_value="LOT-NEW"),
			patch.object(
				frappe.db,
				"get_value",
				return_value=frappe._dict(item="Seed Round Neck Tee", production_detail="IPD-1"),
			),
			patch.object(add_lot, "get_cutting_process", return_value="Cutting"),
			patch.object(frappe, "get_all", return_value=rows) as get_all,
			patch.object(add_lot, "get_flat_rate", side_effect=[None, 18.5]),
		):
			result = add_lot.get_recent_process_rate("LOT-NEW", "Unit A")

		self.assertEqual(result["rate"], 18.5)
		self.assertEqual(result["process_cost"], "PC-LATEST")
		self.assertEqual(result["lot"], "LOT-PREV")
		self.assertEqual(result["process_name"], "Cutting")
		filters = get_all.call_args.kwargs["filters"]
		self.assertIn(["process_name", "=", "Cutting"], filters)
		self.assertIn(["item", "=", "Seed Round Neck Tee"], filters)
		self.assertIn(["supplier", "=", "Unit A"], filters)

	def test_ensure_process_cost_creates_new_lot_cost_when_current_is_other_or_lotless(self):
		from contextlib import nullcontext
		from essdee_yrp.cutting.simple import add_lot

		work_order = frappe._dict(
			lot="LOT-NEW",
			item="Seed Round Neck Tee",
			process_name="Stitching",
			supplier="Unit B",
			wo_date="2026-12-22",
			get_receivable_process_cost=lambda: "PC-LOTLESS",
		)
		with (
			patch.object(frappe.db, "get_value", return_value=None),
			patch.object(add_lot, "get_flat_rate", return_value=20.0),
			patch.object(add_lot, "as_system_user", return_value=nullcontext("cuttuser@gmail.com")),
			patch.object(add_lot, "expire_process_cost") as expire,
			patch.object(add_lot, "create_lot_process_cost", return_value="PC-NEW-LOT") as create_cost,
			patch.object(frappe, "get_doc", return_value=frappe._dict(name="PC-NEW-LOT")),
			patch.object(add_lot, "apply_workflow") as apply_wf,
			patch.object(frappe.db, "set_value"),
		):
			result = add_lot.ensure_process_cost(work_order, 20.0)

		self.assertEqual(result, {"process_cost": "PC-NEW-LOT", "expired_process_cost": None})
		expire.assert_not_called()
		create_cost.assert_called_once_with(work_order, 20.0, "PC-LOTLESS")
		self.assertEqual(apply_wf.call_count, 2)


class TestSimpleEntryProcessedDate(UnitTestCase):
	def test_post_entry_passes_processed_date_as_grn_actual_date(self):
		from essdee_yrp.cutting.simple import entry

		laysheet_mod = frappe._dict(
			post_laysheet_outputs=lambda cls_doc, wo_name, actual_date=None: ("GRN-1", actual_date),
			mark_labels_printed=lambda name, grn: None,
		)
		called = {}

		def fake_post(cls_doc, wo_name, actual_date=None):
			called["actual_date"] = actual_date
			return "GRN-1"

		laysheet_mod.post_laysheet_outputs = fake_post
		cls_doc = frappe._dict(name="LS-1", lot="LOT-1", cutting_marker="M-1")
		wo = frappe._dict(name="WO-1")
		with (
			patch.object(frappe, "get_module", return_value=laysheet_mod),
			patch.object(entry, "assert_cut_bundle_cancelled_lot"),
			patch.object(entry, "stamp_user"),
		):
			entry.post_entry(cls_doc, wo, "cuttuser@gmail.com", processed_date="2026-12-15")

		self.assertEqual(called["actual_date"], "2026-12-15")
