from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from yrp.yrp.doctype.yrp_goods_received_note import yrp_goods_received_note as grn_controller

from essdee_yrp import lot_packing_setup, packing_hooks, purchase_order_lots, work_order_hooks
from essdee_yrp.essdee_yrp.doctype.sd_yrp_lot import sd_yrp_lot as lot_controller


class FakePurchaseOrder(frappe._dict):
	def __init__(self, **values):
		super().__init__(values)
		self.setdefault("doctype", "Purchase Order")
		self.setdefault("docstatus", 0)
		self.setdefault("is_yrp_managed", 1)
		self.setdefault("sd_lot", [])
		self.meta = frappe._dict(get_field=lambda fieldname: True)

	def append(self, fieldname, value):
		row = frappe._dict(value)
		self[fieldname].append(row)
		return row

	def set(self, fieldname, value):
		self[fieldname] = value

	def check_permission(self, permission_type):
		return None


class FakeLot(frappe._dict):
	def __init__(self, **values):
		super().__init__(values)
		self.setdefault("docstatus", 0)
		self.setdefault("production_detail", "IPD-1")
		self.setdefault("lot_order_details", [])
		self.setdefault("items", [])
		self.setdefault("has_time_and_action", False)
		self.setdefault("allow_write", True)
		self.saved = False
		self.calculated = False

	def check_permission(self, permission_type):
		if permission_type == "write" and not self.allow_write:
			raise frappe.PermissionError

	def set(self, fieldname, value):
		self[fieldname] = value

	def calculate_order(self):
		self.calculated = True

	def save(self):
		self.saved = True


class TestLotPackingBoundary(FrappeTestCase):
	def test_boundary_fields_are_essdee_custom_fields(self):
		expected = {
			("Purchase Order", "default_lot"): ("Link", "SD YRP Lot"),
			("Purchase Order", "sd_lot"): ("Table", "SD YRP Lot MultiSelect"),
			("YRP Process", "includes_packing"): ("Check", None),
			("YRP Work Order", "includes_packing"): ("Check", None),
		}
		for (doctype, fieldname), (fieldtype, options) in expected.items():
			custom_field = frappe.get_doc("Custom Field", f"{doctype}-{fieldname}")
			self.assertEqual(custom_field.module, "Essdee YRP")
			self.assertEqual(custom_field.fieldtype, fieldtype)
			if options:
				self.assertEqual(custom_field.options, options)

		for fieldname in ("lot_details_section", "default_lot", "sd_lot"):
			self.assertEqual(
				frappe.get_meta("Purchase Order").get_field(fieldname).hidden,
				1,
				fieldname,
			)

		self.assertEqual(frappe.get_meta("SD YRP Lot MultiSelect").module, "Essdee YRP")

	def test_linked_lots_are_deduplicated_and_defaulted(self):
		doc = FakePurchaseOrder(sd_lot=[frappe._dict(lot="LOT-A"), frappe._dict(lot="LOT-A")])
		with (
			patch.object(purchase_order_lots, "_lot_dimension_field", return_value=None),
			patch.object(purchase_order_lots, "_check_lot_permission"),
		):
			purchase_order_lots.sync_linked_lots(doc)
		self.assertEqual(doc.default_lot, "LOT-A")
		self.assertEqual([row.lot for row in doc.sd_lot], ["LOT-A"])

	def test_po_item_lots_sync_into_hidden_legacy_links(self):
		doc = FakePurchaseOrder(
			items=[
				frappe._dict(lot="LOT-A"),
				frappe._dict(lot="LOT-B"),
				frappe._dict(lot="LOT-A"),
			]
		)
		with (
			patch.object(purchase_order_lots, "_lot_dimension_field", return_value="lot"),
			patch.object(purchase_order_lots, "_check_lot_permission"),
		):
			purchase_order_lots.sync_linked_lots(doc)
		self.assertEqual([row.lot for row in doc.sd_lot], ["LOT-A", "LOT-B"])
		# Multiple row Lots have no unambiguous legacy header default.
		self.assertIsNone(doc.default_lot)

	def test_grn_rejects_unlinked_configured_lot(self):
		po = frappe._dict(items=[frappe._dict(name="ROW", lot="LOT-A")], sd_lot=[frappe._dict(lot="LOT-A")])
		grn = frappe._dict(
			against="Purchase Order",
			against_id="PO-TEST",
			items=[frappe._dict(ref_docname="ROW", lot="LOT-B")],
		)
		with (
			patch.object(grn_controller, "get_purchase_order_lot_fieldname", return_value="lot"),
			patch.object(
				frappe,
				"get_hooks",
				return_value=["essdee_yrp.purchase_order_lots.purchase_order_lot_options"],
			),
			patch.object(frappe.db, "get_value", return_value=1),
			patch.object(frappe, "get_doc", return_value=po),
			self.assertRaisesRegex(frappe.ValidationError, "LOT-B"),
		):
			purchase_order_lots.validate_grn_lots(grn)

	def test_grn_no_linked_lots_allows_only_own_lot(self):
		po = FakePurchaseOrder(items=[frappe._dict(name="ROW", lot="LOT-A")])
		grn = frappe._dict(
			against="Purchase Order",
			against_id="PO-TEST",
			items=[frappe._dict(ref_docname="ROW", lot="LOT-A")],
		)
		with (
			patch.object(grn_controller, "get_purchase_order_lot_fieldname", return_value="lot"),
			patch.object(frappe, "get_hooks", return_value=[]),
			patch.object(frappe.db, "get_value", return_value=1),
			patch.object(frappe, "get_doc", return_value=po),
		):
			purchase_order_lots.validate_grn_lots(grn)
			grn["items"][0].lot = "LOT-B"
			with self.assertRaisesRegex(frappe.ValidationError, "LOT-B"):
				purchase_order_lots.validate_grn_lots(grn)

	def test_grn_return_skips_lot_validation(self):
		grn = frappe._dict(against="Purchase Order", against_id="PO-TEST", is_return=1)
		with patch.object(frappe.db, "get_value") as get_value:
			purchase_order_lots.validate_grn_lots(grn)
		get_value.assert_not_called()

	def test_grn_validator_agrees_with_purchase_order_lot_options(self):
		po = FakePurchaseOrder(
			lot="HEADER",
			items=[frappe._dict(name="ROW", lot="ITEM"), frappe._dict(name="OTHER", lot="OTHER-LOT")],
			default_lot="DEFAULT",
			sd_lot=[frappe._dict(lot="LINKED")],
		)
		grn = frappe._dict(against="Purchase Order", against_id="PO-TEST", items=[])
		with (
			patch.object(grn_controller, "get_purchase_order_lot_fieldname", return_value="lot"),
			patch.object(
				frappe,
				"get_hooks",
				return_value=["essdee_yrp.purchase_order_lots.purchase_order_lot_options"],
			),
			patch.object(frappe.db, "get_value", return_value=1),
			patch.object(frappe, "get_doc", return_value=po),
		):
			lot_options = grn_controller.get_purchase_order_lot_options(po)
			self.assertEqual(lot_options, {"ROW": ["ITEM", "LINKED"], "OTHER": ["OTHER-LOT", "LINKED"]})
			for reference, options in lot_options.items():
				accepted = set()
				for lot in ["HEADER", "ITEM", "DEFAULT", "LINKED", "OTHER-LOT", "UNLINKED"]:
					grn["items"] = [frappe._dict(ref_docname=reference, lot=lot)]
					if lot in options:
						purchase_order_lots.validate_grn_lots(grn)
						grn_controller.validate_purchase_order_lot(
							grn["items"][0], "lot", lot_options, "PO-TEST", 1
						)
						accepted.add(lot)
					else:
						with self.assertRaisesRegex(frappe.ValidationError, lot):
							purchase_order_lots.validate_grn_lots(grn)
						with self.assertRaisesRegex(frappe.ValidationError, lot):
							grn_controller.validate_purchase_order_lot(
								grn["items"][0], "lot", lot_options, "PO-TEST", 1
							)
				self.assertEqual(accepted, set(options))

	def test_link_mutation_rejects_cancelled_po_and_missing_reason(self):
		cancelled = FakePurchaseOrder(docstatus=2)
		with (
			patch.object(frappe, "get_doc", return_value=cancelled),
			self.assertRaisesRegex(frappe.ValidationError, "cancelled"),
		):
			purchase_order_lots.update_po_lot_links("PO-1", add_lots=["LOT-A"], comment="x")

		draft = FakePurchaseOrder(sd_lot=[frappe._dict(lot="LOT-A")])
		with (
			patch.object(frappe, "get_doc", return_value=draft),
			self.assertRaisesRegex(frappe.ValidationError, "Reason is required"),
		):
			purchase_order_lots.update_po_lot_links("PO-1", add_lots=["LOT-B"])

	def test_legacy_child_copy_is_idempotent_with_duplicate_source_rows(self):
		legacy = [
			frappe._dict(parent="PO-1", lot="LOT-A", idx=1),
			frappe._dict(parent="PO-1", lot="LOT-A", idx=2),
		]
		with (
			patch.object(frappe.db, "table_exists", return_value=True),
			patch.object(frappe.db, "sql", side_effect=[legacy, [], None]) as sql,
			patch.object(frappe.db, "exists", return_value=True),
			patch.object(frappe, "log_error"),
		):
			result = lot_packing_setup.migrate_legacy_purchase_order_lot_rows()
		self.assertEqual(result, {"found": 2, "copied": 1, "skipped": 1})
		self.assertEqual(sql.call_count, 3)
		legacy_query = sql.call_args_list[0].args[0]
		self.assertIn("`tabPurchase Order Lot`", legacy_query)
		self.assertNotIn("`tabYRP Purchase Order Lot`", legacy_query)
		self.assertIn("'Purchase Order', 'YRP Purchase Order'", legacy_query)

	def test_work_order_packing_is_copied_by_essdee_hook(self):
		doc = frappe._dict(process_name="PACKING", includes_packing=0)
		doc.meta = frappe._dict(get_field=lambda fieldname: True)
		process_meta = frappe._dict(get_field=lambda fieldname: True)
		with (
			patch.object(frappe, "get_meta", return_value=process_meta),
			patch.object(frappe.db, "get_value", return_value=1),
		):
			work_order_hooks.set_includes_packing(doc)
		self.assertEqual(doc.includes_packing, 1)

	def test_grn_and_stock_entry_copy_packing_from_their_sources(self):
		meta = frappe._dict(get_field=lambda fieldname: True)
		grn = frappe._dict(process_name="PACKING", includes_packing=0, meta=meta)
		stock_entry = frappe._dict(
			against="YRP Goods Received Note",
			against_id="GRN-1",
			includes_packing=0,
			meta=meta,
		)
		with (
			patch.object(frappe, "get_meta", return_value=meta),
			patch.object(frappe.db, "get_value", return_value=1),
		):
			packing_hooks.set_grn_includes_packing(grn)
			packing_hooks.set_stock_entry_includes_packing(stock_entry)
		self.assertEqual(grn.includes_packing, 1)
		self.assertEqual(stock_entry.includes_packing, 1)

	def test_lot_bom_uses_permission_checked_saved_demands(self):
		lot = FakeLot(lot_order_details=[frappe._dict(item_variant="ITEM-SAVED", quantity=4)])
		bom = {
			"major_deliverables": [{"item_variant": "CLOTH-1", "required_qty": 2, "uom": "Kg"}],
			"accessories": [],
		}
		with (
			patch.object(frappe, "get_doc", return_value=lot),
			patch.object(
				lot_controller,
				"calculate_essdee_accessory_bom",
				return_value=[],
			),
			patch.object(
				lot_controller,
				"calculate_bom_for_variant_demands",
				return_value=bom,
			) as calculate,
			patch.object(
				lot_controller,
				"_build_lot_bom_rows",
				return_value=[{"item": "CLOTH-1"}],
			),
			patch.object(lot_controller, "_build_bom_summary_json", return_value={}),
			patch.object(lot_controller, "ensure_garment_bom_matrices") as ensure,
		):
			result = lot_controller.calculate_bom("LOT-1")

		ensure.assert_called_once_with("IPD-1", ["ITEM-SAVED"])
		calculate.assert_called_once_with(
			"IPD-1",
			[{"item_variant": "ITEM-SAVED", "qty": 4.0}],
		)
		self.assertTrue(lot.saved)
		self.assertEqual(result["bom_summary"], [{"item": "CLOTH-1"}])

	def test_lot_bom_requires_write_permission(self):
		lot = FakeLot(
			lot_order_details=[frappe._dict(item_variant="ITEM-1", quantity=1)],
			allow_write=False,
		)
		with (
			patch.object(frappe, "get_doc", return_value=lot),
			patch.object(
				lot_controller,
				"calculate_bom_for_variant_demands",
			) as calculate,
			self.assertRaises(frappe.PermissionError),
		):
			lot_controller.calculate_bom("LOT-1")

		calculate.assert_not_called()

	def test_order_items_recalculate_when_time_and_action_exists(self):
		lot = FakeLot(has_time_and_action=True)
		with patch.object(frappe, "get_doc", return_value=lot):
			lot_controller.update_order_details("LOT-1")

		self.assertTrue(lot.calculated)
		self.assertTrue(lot.saved)

	def test_order_item_recalculation_requires_write_permission(self):
		lot = FakeLot(allow_write=False)
		with (
			patch.object(frappe, "get_doc", return_value=lot),
			self.assertRaises(frappe.PermissionError),
		):
			lot_controller.update_order_details("LOT-1")

		self.assertFalse(lot.calculated)
		self.assertFalse(lot.saved)


class TestPurchaseOrderLotOptions(FrappeTestCase):
	def test_hook_contributes_only_linked_lots(self):
		from yrp.yrp.doctype.yrp_goods_received_note.yrp_goods_received_note import (
			get_purchase_order_lot_options,
		)

		from essdee_yrp import hooks

		self.assertIn(
			"essdee_yrp.purchase_order_lots.purchase_order_lot_options",
			hooks.yrp_purchase_order_lot_options,
		)

		po = FakePurchaseOrder(
			lot="HEADER",
			items=[frappe._dict(name="ROW-1", lot="ROW")],
			default_lot="DEFAULT",
			sd_lot=[frappe._dict(lot="Open Lot"), frappe._dict(lot="ROW")],
		)
		with (
			patch(
				"yrp.yrp.doctype.yrp_goods_received_note.yrp_goods_received_note.get_purchase_order_lot_fieldname",
				return_value="lot",
			),
			patch.object(
				frappe,
				"get_hooks",
				return_value=["essdee_yrp.purchase_order_lots.purchase_order_lot_options"],
			),
		):
			self.assertEqual(purchase_order_lots.purchase_order_lot_options(po), ["Open Lot", "ROW"])
			self.assertEqual(get_purchase_order_lot_options(po), {"ROW-1": ["ROW", "Open Lot"]})
			po.sd_lot = []
			po.default_lot = None
			self.assertEqual(get_purchase_order_lot_options(po), {"ROW-1": ["ROW"]})
