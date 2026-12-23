from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe
from frappe.tests import UnitTestCase

from essdee_yrp.grn_fg_stock import (
	can_create_fg_stock,
	cancel_fg_stock_entry_for_grn,
	create_fg_stock_entry_for_grn,
	normalize_and_validate_fg_stock_payload,
	serialize_fg_stock_payload,
)


class TestGrnFgStock(UnitTestCase):
	def test_can_create_fg_stock_only_on_regular_draft_work_order_grn(self):
		with patch("essdee_yrp.grn_fg_stock.has_fg_stock_fields", return_value=True):
			self.assertTrue(can_create_fg_stock(frappe._dict(docstatus=0, against="YRP Work Order", against_id="WO-1")))
			self.assertFalse(can_create_fg_stock(frappe._dict(docstatus=1, against="YRP Work Order", against_id="WO-1")))
			self.assertFalse(can_create_fg_stock(frappe._dict(docstatus=0, against="Purchase Order", against_id="PO-1")))
			self.assertFalse(can_create_fg_stock(frappe._dict(docstatus=0, against="YRP Work Order", against_id="WO-1", is_return=1)))

	def test_normalize_and_validate_fg_stock_payload(self):
		raw = {
			"warehouse": "WH-FG",
			"posting_date": "2026-12-22",
			"posting_time": "11:30:00",
			"supplier": "SUP-1",
			"lot": "LOT-1",
			"items": [
				{"item": "Tee", "attributes": {"Size": "M"}, "qty": 5, "uom": "Nos", "received_type": "Accepted"},
				{"item": "Tee", "attributes": {"Size": "L"}, "qty": 0, "uom": "Nos", "received_type": "Accepted"},
			],
		}
		with patch.object(frappe.db, "exists", return_value="WH-FG"):
			normalized = normalize_and_validate_fg_stock_payload(raw)

		self.assertEqual(normalized["warehouse"], "WH-FG")
		self.assertEqual(len(normalized["items"]), 1)
		self.assertEqual(normalized["items"][0]["qty"], 5.0)
		self.assertIsNone(normalize_and_validate_fg_stock_payload(None))

		with patch.object(frappe.db, "exists", return_value="WH-FG"):
			with self.assertRaises(frappe.ValidationError):
				normalize_and_validate_fg_stock_payload({**raw, "items": [{"item": "Tee", "qty": 0}]})

	def test_create_fg_stock_entry_for_grn_inserts_submits_and_links_fg_doc(self):
		payload = {
			"warehouse": "WH-FG",
			"posting_date": "2026-12-22",
			"posting_time": "11:30:00",
			"supplier": "SUP-1",
			"lot": "LOT-1",
			"dc_number": "DC-1",
			"received_by": "Operator",
			"comments": "Auto FG",
			"items": [
				{"item": "Tee", "attributes": {"Size": "M"}, "qty": 8, "uom": "Nos", "received_type": "Accepted", "lot": "LOT-1"}
			],
		}
		grn = frappe._dict(
			name="GRN-1",
			supplier="SUP-1",
			lot="LOT-1",
			sd_fg_stock_entry_payload=serialize_fg_stock_payload(payload),
			sd_fg_stock_entry=None,
		)
		grn.db_set = MagicMock()
		appended = []
		fg_doc = SimpleNamespace(
			name="FG-STE-0001",
			lot="LOT-1",
			flags=frappe._dict(),
			update=lambda d: None,
			append=lambda _t, row: appended.append(row),
			insert=MagicMock(),
			submit=MagicMock(),
		)
		with (
			patch("essdee_yrp.grn_fg_stock.has_fg_stock_fields", return_value=True),
			patch.object(frappe.db, "exists", side_effect=lambda dt, name: name if dt == "Warehouse" else None),
			patch("essdee_yrp.grn_fg_stock._resolve_or_create_variant", return_value="Tee-M"),
			patch.object(frappe, "new_doc", return_value=fg_doc),
		):
			created = create_fg_stock_entry_for_grn(grn)

		self.assertEqual(created, "FG-STE-0001")
		self.assertTrue(fg_doc.flags.ignore_permissions)
		fg_doc.insert.assert_called_once_with(ignore_permissions=True)
		fg_doc.submit.assert_called_once_with()
		grn.db_set.assert_called_once_with("sd_fg_stock_entry", "FG-STE-0001", update_modified=False)
		self.assertEqual(len(appended), 1)
		self.assertEqual((appended[0]["item_variant"], appended[0]["qty"], appended[0]["received_type"]), ("Tee-M", 8.0, "Accepted"))

	def test_cancel_fg_stock_entry_for_grn_cancels_submitted_fg_doc(self):
		grn = frappe._dict(name="GRN-1", sd_fg_stock_entry="FG-STE-0001")
		fg_doc = SimpleNamespace(
			name="FG-STE-0001",
			docstatus=1,
			flags=frappe._dict(),
			ignore_linked_doctypes=(),
			cancel=MagicMock(),
		)
		with (
			patch("essdee_yrp.grn_fg_stock.has_fg_stock_fields", return_value=True),
			patch.object(frappe.db, "exists", return_value="FG-STE-0001"),
			patch.object(frappe, "get_doc", return_value=fg_doc),
		):
			cancel_fg_stock_entry_for_grn(grn)

		self.assertTrue(fg_doc.flags.ignore_permissions)
		self.assertIn("YRP Goods Received Note", fg_doc.ignore_linked_doctypes)
		fg_doc.cancel.assert_called_once_with()

	def test_duplicate_grn_workspace_omits_loose_piece_and_fg_stock(self):
		from essdee_yrp.fabric_store.documents.goods_received_note import (
			get_goods_received_note_workspace,
		)

		original = frappe._dict(
			name="YRP-GRN-0001",
			against="YRP Work Order",
			against_id="WO-1",
			delivery_challan="DC-1",
			supplier="SUP-1",
			sd_fg_stock_entry="FG-STE-0001",
			sd_fg_stock_entry_payload=serialize_fg_stock_payload(
				{
					"warehouse": "WH-FG",
					"posting_date": "2026-12-22",
					"posting_time": "11:30:00",
					"items": [{"item": "Tee", "qty": 5}],
				}
			),
			sd_loose_piece_items=[
				frappe._dict(item_variant="ITEM-V1", lot="LOT-1", received_type="Accepted", quantity=3)
			],
		)
		duplicate_doc = frappe._dict()
		duplicate_doc.set = lambda field, value: duplicate_doc.__setitem__(field, value)
		captured = {}

		def fake_new_workspace(doc, defaults, can_submit):
			captured["doc"] = doc
			return {
				"record": {"sd_fg_stock_entry": doc.get("sd_fg_stock_entry")},
				"values": {"sd_fg_stock_entry": doc.get("sd_fg_stock_entry")},
				"loose_piece_items": doc.get("sd_loose_piece_items") or [],
				"fg_stock_payload": doc.get("sd_fg_stock_entry_payload"),
			}

		with (
			patch.object(frappe, "has_permission", return_value=True),
			patch(
				"essdee_yrp.fabric_store.documents.goods_received_note._get_grn",
				return_value=original,
			),
			patch(
				"essdee_yrp.fabric_store.documents.goods_received_note._special_source_context",
				return_value={"active": False},
			),
			patch(
				"essdee_yrp.fabric_store.documents.goods_received_note._onload_matrices",
				return_value=([], []),
			),
			patch(
				"essdee_yrp.fabric_store.documents.goods_received_note._purchase_order_lot_context",
				return_value={},
			),
			patch(
				"essdee_yrp.fabric_store.documents.goods_received_note.has_loose_piece_table",
				return_value=True,
			),
			patch(
				"essdee_yrp.fabric_store.documents.goods_received_note.has_fg_stock_fields",
				return_value=True,
			),
			patch.object(frappe, "new_doc", return_value=duplicate_doc),
			patch(
				"essdee_yrp.fabric_store.documents.goods_received_note._new_workspace",
				side_effect=fake_new_workspace,
			),
		):
			workspace = get_goods_received_note_workspace(source={"duplicate_from": "YRP-GRN-0001"})

		self.assertEqual(captured["doc"].get("sd_loose_piece_items"), [])
		self.assertIsNone(captured["doc"].get("sd_fg_stock_entry"))
		self.assertIsNone(captured["doc"].get("sd_fg_stock_entry_payload"))
		self.assertEqual(workspace["loose_piece_items"], [])
		self.assertIsNone(workspace["fg_stock_payload"])
		self.assertIsNone(workspace["record"]["sd_fg_stock_entry"])
		self.assertIsNone(workspace["values"]["sd_fg_stock_entry"])
