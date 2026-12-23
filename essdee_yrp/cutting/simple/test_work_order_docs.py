import json
from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase

from essdee_yrp.cutting.simple import work_order_docs as docs


class TestSimpleWorkOrderDocs(UnitTestCase):
	def test_build_direct_quantities_validates_positive_and_non_negative(self):
		q = docs.build_direct_quantities(
			json.dumps(
				[
					{"item_variant": "Tee-S", "set_combination": "{}", "qty": 5},
					{"item_variant": "Tee-M", "set_combination": "{}", "qty": 0},
				]
			)
		)
		self.assertEqual(q, {("Tee-S", "{}"): 5.0, ("Tee-M", "{}"): 0.0})
		with self.assertRaisesRegex(frappe.ValidationError, "negative"):
			docs.build_direct_quantities(json.dumps([{"item_variant": "Tee-S", "qty": -1}]))
		with self.assertRaisesRegex(frappe.ValidationError, "greater than 0"):
			docs.build_direct_quantities(json.dumps([{"item_variant": "Tee-S", "qty": 0}]))

	def test_create_work_order_dc_combines_piece_panels_and_accessories(self):
		wo = frappe._dict(name="WO-1", lot="LOT-1", process_name="Stitching", docstatus=1, open_status="Open")
		deliverables = [
			{"item_variant": "Tee-Cut-S-Front", "set_combination": "{}", "qty": 4},
			{"item_variant": "Tee-Cut-S-Back", "set_combination": "{}", "qty": 4},
			{"item_variant": "Tape-S", "set_combination": "{}", "qty": 4},
		]
		with (
			patch.object(docs, "check_simple_user"),
			patch.object(docs.frappe, "has_permission", return_value=True),
			patch.object(docs.frappe.db, "exists", return_value=True),
			patch.object(docs, "_get_open_work_order", return_value=wo),
			patch.object(docs, "get_lot_and_ipd", return_value=(frappe._dict(name="LOT-1"), frappe._dict(item="Tee"))),
			patch.object(docs, "get_process_deliverables", return_value=deliverables),
			patch.object(docs, "is_panel", side_effect=lambda r, _ipd: r["item_variant"].startswith("Tee-")),
			patch.object(docs, "make_delivery_challan", return_value="DC-1") as make_dc,
		):
			result = docs.create_work_order_dc(
				"WO-1",
				"Unit A",
				pieces=json.dumps([{"source_row": "R1", "qty": 4}]),
				accessories=json.dumps([{"item_variant": "Tape-S", "set_combination": "{}", "qty": 2}]),
			)
		self.assertEqual(result, {"delivery_challan": "DC-1", "work_order": "WO-1", "lot": "LOT-1"})
		self.assertEqual(
			make_dc.call_args.args[2],
			{
				("Tee-Cut-S-Front", "{}"): 4.0,
				("Tee-Cut-S-Back", "{}"): 4.0,
				("Tape-S", "{}"): 2.0,
			},
		)

	def test_create_work_order_grn_creates_draft_with_entered_receivables(self):
		wo = frappe._dict(name="WO-1", lot="LOT-1", process_name="Stitching", docstatus=1, open_status="Open", is_rework=0)
		defaults = {
			"to_warehouse": "Unit A",
			"delivery_address": "Unit A-Billing",
			"items": [
				{"item_variant": "Tee-Piece-S", "set_combination": "{}", "quantity": 5, "pending_quantity": 5},
				{"item_variant": "Tee-Piece-M", "set_combination": "{}", "quantity": 5, "pending_quantity": 5},
			],
		}
		with (
			patch.object(docs, "check_simple_user"),
			patch.object(docs.frappe, "has_permission", return_value=True),
			patch.object(docs.frappe.db, "exists", return_value=True),
			patch.object(docs, "_get_open_work_order", return_value=wo),
			patch.object(docs, "get_goods_received_note_defaults", return_value=defaults),
			patch.object(docs, "get_single_location_options", return_value={"warehouse": "Unit A", "address": "Unit A-Billing"}),
			patch.object(docs, "group_items_for_ui", side_effect=lambda rows, _dt: rows),
			patch("essdee_yrp.fabric_store.documents.goods_received_note.save_goods_received_note", return_value={"record": {"name": "GRN-1"}}) as save_grn,
		):
			result = docs.create_work_order_grn(
				"WO-1",
				"Unit A",
				json.dumps([{"item_variant": "Tee-Piece-S", "set_combination": "{}", "qty": 3}, {"item_variant": "Tee-Piece-M", "set_combination": "{}", "qty": 0}]),
			)
		self.assertEqual(result, {"goods_received_note": "GRN-1", "work_order": "WO-1", "lot": "LOT-1"})
		saved_values = save_grn.call_args.args[0]
		self.assertEqual(save_grn.call_args.kwargs["submit"], False)
		self.assertEqual([(r["item_variant"], r["quantity"]) for r in saved_values["item_details"]], [("Tee-Piece-S", 3.0), ("Tee-Piece-M", 0.0)])
