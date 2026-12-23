from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe
from frappe.tests import UnitTestCase

from essdee_yrp.loose_piece_grn import (
	can_use_loose_piece_grn,
	get_loose_piece_editor,
	make_grn_completion,
	make_loose_piece_stock_ledger_entries,
	set_loose_piece_item_defaults,
	unpack_loose_piece_groups,
	validate_loose_piece_items,
)
from essdee_yrp.overrides.stock_entry import EssdeeYRPStockEntry


class TestLoosePieceGrn(UnitTestCase):
	def test_can_use_loose_piece_grn_only_for_regular_draft_work_order_grn(self):
		with patch("essdee_yrp.loose_piece_grn.has_loose_piece_table", return_value=True):
			self.assertTrue(can_use_loose_piece_grn(frappe._dict(docstatus=0, against="YRP Work Order", against_id="WO-1")))
			self.assertFalse(can_use_loose_piece_grn(frappe._dict(docstatus=1, against="YRP Work Order", against_id="WO-1")))
			self.assertFalse(can_use_loose_piece_grn(frappe._dict(docstatus=0, against="Purchase Order", against_id="PO-1")))
			self.assertFalse(can_use_loose_piece_grn(frappe._dict(docstatus=0, against="YRP Work Order", against_id="WO-1", is_return=1)))
			self.assertFalse(can_use_loose_piece_grn(frappe._dict(docstatus=0, against="YRP Work Order", against_id="WO-1", is_rework=1)))

	def test_get_loose_piece_editor_exposes_accepted_type_and_lot_defaults(self):
		doc = frappe._dict(against="YRP Work Order", against_id="WO-1", lot="LOT-1")
		dims = [
			{"fieldname": "lot", "label": "Lot", "options": "SD YRP Lot", "mandatory": 1},
			{"fieldname": "received_type", "label": "Received Type", "options": "YRP Received Type", "mandatory": 1},
		]
		with (
			patch("essdee_yrp.loose_piece_grn.get_stock_dimensions_for_ui", return_value=dims),
			patch("essdee_yrp.loose_piece_grn._default_received_type", return_value="Accepted"),
		):
			editor = get_loose_piece_editor(doc)

		self.assertEqual([d["fieldname"] for d in editor["dimensions"]], ["received_type", "lot"])
		self.assertEqual(editor["dimensions"][0]["label"], "Accepted Type")
		self.assertEqual(editor["default_dimensions"], {"received_type": "Accepted", "lot": "LOT-1"})

	def test_unpack_and_validate_loose_piece_rows(self):
		doc = frappe._dict(against="YRP Work Order", against_id="WO-1", lot="LOT-1")
		ungrouped = [
			{"item_variant": "ITEM-V1", "quantity": 5, "received_type": "Accepted", "uom": "Nos"},
			{"item_variant": "ITEM-V2", "quantity": 0, "received_type": "Accepted", "uom": "Nos"},
		]
		with (
			patch("essdee_yrp.loose_piece_grn.ungroup_items_from_ui", return_value=ungrouped),
			patch("essdee_yrp.loose_piece_grn._default_received_type", return_value="Accepted"),
			patch.object(frappe.db, "get_value", return_value="Nos"),
		):
			rows = unpack_loose_piece_groups([{"items": []}], doc)

		self.assertEqual(len(rows), 1)
		self.assertEqual(rows[0]["item_variant"], "ITEM-V1")
		self.assertEqual(rows[0]["lot"], "LOT-1")
		self.assertEqual(rows[0]["received_type"], "Accepted")
		self.assertEqual(rows[0]["quantity"], 5.0)
		self.assertEqual(rows[0]["stock_qty"], 5.0)

		doc.sd_loose_piece_items = [frappe._dict(rows[0])]
		set_loose_piece_item_defaults(doc)
		validate_loose_piece_items(doc)

		doc.sd_loose_piece_items = [frappe._dict(item_variant="ITEM-V1", received_type="", quantity=5)]
		with self.assertRaises(frappe.ValidationError):
			validate_loose_piece_items(doc)

	def test_make_loose_piece_stock_ledger_entries_posts_to_destination_or_transit(self):
		doc = frappe._dict(
			name="GRN-1",
			is_internal_unit=0,
			to_warehouse="WH-DEST",
			sd_loose_piece_items=[
				frappe._dict(item_variant="ITEM-V1", lot="LOT-1", received_type="Accepted", quantity=4, stock_qty=4, rate=10)
			],
		)
		with (
			patch("essdee_yrp.loose_piece_grn._sle_base", return_value={"item": "ITEM-V1", "lot": "LOT-1", "received_type": "Accepted"}),
			patch("essdee_yrp.loose_piece_grn.make_sl_entries") as mock_sle,
		):
			make_loose_piece_stock_ledger_entries(doc, cancel=False)

		entries = mock_sle.call_args.args[0]
		self.assertEqual(entries[0]["warehouse"], "WH-DEST")
		self.assertEqual(entries[0]["qty"], 4.0)

		doc.is_internal_unit = 1
		with (
			patch.object(frappe.db, "get_single_value", return_value="WH-TRANSIT"),
			patch("essdee_yrp.loose_piece_grn._sle_base", return_value={"item": "ITEM-V1", "lot": "LOT-1", "received_type": "Accepted"}),
			patch("essdee_yrp.loose_piece_grn.make_sl_entries") as mock_sle_transit,
		):
			make_loose_piece_stock_ledger_entries(doc, cancel=False)

		transit_entries = mock_sle_transit.call_args.args[0]
		self.assertEqual(transit_entries[0]["warehouse"], "WH-TRANSIT")
		self.assertEqual(transit_entries[0]["qty"], 4.0)

	def test_make_grn_completion_includes_main_and_loose_piece_items(self):
		meta_stub = SimpleNamespace(get_field=lambda fn: fn in {"lot", "received_type"})
		main_item = frappe._dict(
			name="GRN-ITEM-1",
			item_variant="MAIN-V1",
			quantity=10,
			ste_received_quantity=0,
			conversion_factor=1,
			uom="Nos",
			stock_uom="Nos",
			rate=5,
			table_index=0,
			row_index="0",
			comments="main",
			lot="LOT-1",
			received_type="Accepted",
			meta=meta_stub,
		)
		loose_item = frappe._dict(
			name="LP-ITEM-1",
			item_variant="LP-V1",
			quantity=3,
			ste_received_quantity=0,
			conversion_factor=1,
			uom="Nos",
			stock_uom="Nos",
			rate=0,
			table_index=0,
			row_index="0",
			comments="loose",
			lot="LOT-1",
			received_type="Accepted",
			meta=meta_stub,
		)
		grn = frappe._dict(
			name="GRN-1",
			docstatus=1,
			is_internal_unit=1,
			transfer_complete=0,
			to_warehouse="WH-DEST",
			items=[main_item],
			sd_loose_piece_items=[loose_item],
		)
		created_rows = []
		ste_stub = SimpleNamespace(
			name="STE-COMP-1",
			flags=frappe._dict(),
			append=lambda _t, row: created_rows.append(row),
			insert=MagicMock(),
		)
		with (
			patch.object(frappe, "has_permission", return_value=True),
			patch.object(frappe, "get_doc", return_value=grn),
			patch.object(frappe.db, "exists", return_value=None),
			patch.object(frappe.db, "get_single_value", return_value="WH-TRANSIT"),
			patch("yrp.stock.dimensions.get_dimension_fieldnames", return_value=["lot", "received_type"]),
			patch.object(frappe, "new_doc", return_value=ste_stub),
		):
			ste_name = make_grn_completion("GRN-1")

		self.assertEqual(ste_name, "STE-COMP-1")
		self.assertEqual([(r["against"], r["against_id_detail"], r["qty"]) for r in created_rows], [
			("YRP Goods Received Note Item", "GRN-ITEM-1", 10.0),
			("SD YRP GRN Loose Piece Item", "LP-ITEM-1", 3.0),
		])

	def test_stock_entry_grn_completion_validates_and_updates_loose_piece_rows(self):
		ste = object.__new__(EssdeeYRPStockEntry)
		ste.purpose = "GRN Completion"
		ste.against = "YRP Goods Received Note"
		ste.against_id = "GRN-1"
		ste.items = [
			frappe._dict(idx=1, against="YRP Goods Received Note Item", against_id_detail="GRN-ITEM-1", qty=10),
			frappe._dict(idx=2, against="SD YRP GRN Loose Piece Item", against_id_detail="LP-ITEM-1", qty=3),
		]
		with patch.object(frappe.db, "get_value", side_effect=[(10, 0), (3, 0)]):
			ste.validate_grn_completion_pending()

		with patch.object(frappe.db, "get_value", side_effect=[(10, 0), (2, 0)]):
			with self.assertRaises(frappe.ValidationError):
				ste.validate_grn_completion_pending()

		grn = frappe._dict(
			name="GRN-1",
			total_received_quantity=13,
			ste_transferred=0,
			items=[frappe._dict(name="GRN-ITEM-1", ste_received_quantity=0)],
			sd_loose_piece_items=[frappe._dict(name="LP-ITEM-1", ste_received_quantity=0)],
		)
		with (
			patch.object(frappe, "get_doc", return_value=grn),
			patch.object(frappe.db, "set_value") as mock_set,
		):
			ste.update_grn_completion(cancel=False)

		set_calls = [call.args for call in mock_set.call_args_list]
		self.assertIn(("YRP Goods Received Note Item", "GRN-ITEM-1", "ste_received_quantity", 10.0), set_calls)
		self.assertIn(("SD YRP GRN Loose Piece Item", "LP-ITEM-1", "ste_received_quantity", 3.0), set_calls)
		self.assertEqual(set_calls[-1][0], "YRP Goods Received Note")
		self.assertEqual(set_calls[-1][2]["transfer_complete"], 1)
		self.assertEqual(set_calls[-1][2]["ste_transferred"], 13.0)

	def test_unpack_empty_loose_piece_groups_clears_rows(self):
		doc = frappe._dict(against="YRP Work Order", against_id="WO-1", lot="LOT-1")
		self.assertEqual(unpack_loose_piece_groups([], doc), [])
