from unittest.mock import MagicMock, patch

import frappe
from frappe.tests import UnitTestCase

from essdee_yrp.dc_weight_excess import (
	apply_dc_completion_weight_edits,
	validate_dc_completion_row_secondary,
)
from essdee_yrp.overrides.stock_entry import EssdeeYRPStockEntry
from essdee_yrp.secondary_uom.rule import SecondaryUOMs


class TestDcCompletionWeightAndRateAdjustment(UnitTestCase):
	def _dc_row(self, delivered=10.0, done=0.0, rolls=1):
		return frappe._dict(
			name="DCI-1",
			item_variant="FABRIC-22",
			delivered_quantity=delivered,
			ste_delivered_quantity=done,
			uom="Kg",
			stock_uom="Kg",
			conversion_factor=1.0,
			lot="LOT-1",
			received_type="Accepted",
			secondary_quantities=f'[{{"uom":"Roll","qty":{rolls}}}]',
		)

	def _completion_doc(self, qty=10.0, rolls=1, rate=1.0):
		row = frappe._dict(
			name="STED-1",
			idx=1,
			item="FABRIC-22",
			qty=qty,
			stock_qty=qty,
			uom="Kg",
			stock_uom="Kg",
			conversion_factor=1.0,
			rate=rate,
			stock_uom_rate=rate,
			amount=qty * rate,
			against="YRP Delivery Challan Item",
			against_id_detail="DCI-1",
			lot="LOT-1",
			received_type="Accepted",
			secondary_quantities=f'[{{"uom":"Roll","qty":{rolls}}}]',
		)
		doc = EssdeeYRPStockEntry(
			{
				"doctype": "YRP Stock Entry",
				"name": "STE-COMP-1",
				"purpose": "DC Completion",
				"against": "YRP Delivery Challan",
				"against_id": "DC-1",
				"from_warehouse": "Seed Transit",
				"to_warehouse": "Cutting Warehouse",
				"posting_date": "2026-12-25",
				"posting_time": "10:00:00",
			}
		)
		doc.items = [row]
		return doc

	def test_apply_dc_completion_weight_edits_allows_add_and_reduce_when_secondary_matches(self):
		rule = SecondaryUOMs([{"uom": "Roll", "is_mandatory": 1, "is_default": 0}])
		dc_doc = frappe._dict(name="DC-1", items=[self._dc_row(delivered=10.0, rolls=1)])
		doc = self._completion_doc(qty=10.0, rolls=1, rate=1.0)
		doc.item_details = "stale-ui-json"

		ungrouped = [
			{
				"item": "FABRIC-22",
				"qty": 11.0,
				"lot": "LOT-1",
				"received_type": "Accepted",
				"secondary_quantities": [{"uom": "Roll", "qty": 1}],
			}
		]
		with (
			patch("essdee_yrp.dc_weight_excess.get_dimension_fieldnames", return_value=["lot", "received_type"]),
			patch("essdee_yrp.dc_weight_excess.ungroup_items_from_ui", return_value=ungrouped),
			patch("essdee_yrp.dc_weight_excess.get_variant_secondary_uoms", return_value=rule),
			patch.object(frappe, "get_doc", return_value=dc_doc),
		):
			changed = apply_dc_completion_weight_edits(doc, [{"items": []}])

		self.assertTrue(changed)
		self.assertAlmostEqual(doc.items[0].qty, 11.0)
		self.assertIsNone(doc.item_details)

		# Reducing to 9 kg with the same 1 Roll is also allowed.
		ungrouped[0]["qty"] = 9.0
		with (
			patch("essdee_yrp.dc_weight_excess.get_dimension_fieldnames", return_value=["lot", "received_type"]),
			patch("essdee_yrp.dc_weight_excess.ungroup_items_from_ui", return_value=ungrouped),
			patch("essdee_yrp.dc_weight_excess.get_variant_secondary_uoms", return_value=rule),
			patch.object(frappe, "get_doc", return_value=dc_doc),
		):
			changed_reduce = apply_dc_completion_weight_edits(doc, [{"items": []}])

		self.assertTrue(changed_reduce)
		self.assertAlmostEqual(doc.items[0].qty, 9.0)

	def test_validate_secondary_rejects_extra_roll_and_missing_roll(self):
		rule = SecondaryUOMs([{"uom": "Roll", "is_mandatory": 1, "is_default": 0}])
		dc_row = self._dc_row(delivered=10.0, rolls=1)
		with (
			patch("essdee_yrp.dc_weight_excess.get_variant_secondary_uoms", return_value=rule),
			self.assertRaisesRegex(frappe.ValidationError, "second Delivery Challan"),
		):
			validate_dc_completion_row_secondary(dc_row, [{"uom": "Roll", "qty": 2}], item_variant="FABRIC-22")

		with (
			patch("essdee_yrp.dc_weight_excess.get_variant_secondary_uoms", return_value=rule),
			self.assertRaisesRegex(frappe.ValidationError, "secondary UOM quantity is unchanged"),
		):
			validate_dc_completion_row_secondary(dc_row, [{"uom": "Roll", "qty": 0}], item_variant="FABRIC-22")

	def test_zero_actual_qty_is_rejected_on_dc_completion(self):
		rule = SecondaryUOMs([{"uom": "Roll", "is_mandatory": 1, "is_default": 0}])
		dc_doc = frappe._dict(name="DC-1", items=[self._dc_row(delivered=10.0, rolls=1)])
		doc = self._completion_doc(qty=10.0, rolls=1)
		ungrouped = [
			{
				"item": "FABRIC-22",
				"qty": 0.0,
				"lot": "LOT-1",
				"received_type": "Accepted",
				"secondary_quantities": [{"uom": "Roll", "qty": 1}],
			}
		]
		with (
			patch("essdee_yrp.dc_weight_excess.get_dimension_fieldnames", return_value=["lot", "received_type"]),
			patch("essdee_yrp.dc_weight_excess.ungroup_items_from_ui", return_value=ungrouped),
			patch("essdee_yrp.dc_weight_excess.get_variant_secondary_uoms", return_value=rule),
			patch.object(frappe, "get_doc", return_value=dc_doc),
			self.assertRaisesRegex(frappe.ValidationError, "greater than zero"),
		):
			apply_dc_completion_weight_edits(doc, [{"items": []}])

	def test_on_submit_keeps_unit_rate_and_scales_total_amount_on_excess(self):
		# DC sent 10 Kg @ 1 (total = 10); received 11 Kg -> unit rate stays 1, total amount becomes 11.
		doc = self._completion_doc(qty=11.0, rolls=1, rate=1.0)
		sle_calls = []

		def fake_make_sl_entries(entries, return_details=False, force_inline=False, cancel=False):
			sle_calls.append(entries)
			if len(sle_calls) == 1:
				return {
					"entries": {
						"STED-1": {"sle": "SLE-OUT-1", "qty": 10.0, "value": 10.0, "rate": 1.0}
					}
				}
			return {"entries": {"STED-1": {"sle": "SLE-IN-1", "qty": 11.0, "value": 11.0, "rate": 1.0}}}

		dc_doc = frappe._dict(
			name="DC-1",
			total_delivered_qty=10.0,
			ste_transferred=0.0,
			items=[self._dc_row(delivered=10.0, done=0.0, rolls=1)],
		)
		dc_doc.add_comment = MagicMock()

		with (
			patch.object(frappe.db, "get_value", return_value=(10.0, 0.0)),
			patch.object(frappe.db, "get_single_value", return_value="Seed Transit"),
			patch.object(frappe.db, "set_value") as set_value_mock,
			patch.object(frappe, "get_doc", return_value=dc_doc),
			patch("yrp.stock.dimensions.get_stock_dimensions", return_value=[{"fieldname": "lot"}, {"fieldname": "received_type"}]),
			patch("essdee_yrp.overrides.stock_entry.get_job_worker_stock_variant", side_effect=lambda _doc, item: item),
			patch("yrp.stock.stock_ledger.make_sl_entries", side_effect=fake_make_sl_entries),
		):
			doc.on_submit()

		self.assertEqual(len(sle_calls), 2)
		outgoing_sle = sle_calls[0][0]
		incoming_sle = sle_calls[1][0]
		self.assertEqual(outgoing_sle["warehouse"], "Seed Transit")
		self.assertAlmostEqual(outgoing_sle["qty"], -10.0)
		self.assertEqual(incoming_sle["warehouse"], "Cutting Warehouse")
		self.assertAlmostEqual(incoming_sle["qty"], 11.0)
		self.assertAlmostEqual(incoming_sle["rate"], 1.0, places=6)
		self.assertAlmostEqual(doc.items[0].rate, 1.0, places=6)
		self.assertAlmostEqual(doc.items[0].amount, 11.0, places=6)
		self.assertAlmostEqual(doc.total_amount, 11.0, places=6)
		dc_updates = [call for call in set_value_mock.call_args_list if call.args[0] == "YRP Delivery Challan"]
		self.assertEqual(len(dc_updates), 1)
		self.assertAlmostEqual(dc_updates[0].args[2]["ste_transferred"], 10.0)
		self.assertEqual(dc_updates[0].args[2]["transfer_complete"], 1)
		dc_doc.add_comment.assert_called_once()

	def test_on_submit_keeps_unit_rate_and_scales_total_amount_on_shortage(self):
		# DC sent 10 Kg @ 1 (total = 10); received 9 Kg -> unit rate stays 1, total amount becomes 9.
		doc = self._completion_doc(qty=9.0, rolls=1, rate=1.0)
		sle_calls = []

		def fake_make_sl_entries(entries, return_details=False, force_inline=False, cancel=False):
			sle_calls.append(entries)
			if len(sle_calls) == 1:
				return {
					"entries": {
						"STED-1": {"sle": "SLE-OUT-2", "qty": 10.0, "value": 10.0, "rate": 1.0}
					}
				}
			return {"entries": {"STED-1": {"sle": "SLE-IN-2", "qty": 9.0, "value": 9.0, "rate": 1.0}}}

		dc_doc = frappe._dict(
			name="DC-1",
			total_delivered_qty=10.0,
			ste_transferred=0.0,
			items=[self._dc_row(delivered=10.0, done=0.0, rolls=1)],
		)
		dc_doc.add_comment = MagicMock()

		with (
			patch.object(frappe.db, "get_value", return_value=(10.0, 0.0)),
			patch.object(frappe.db, "get_single_value", return_value="Seed Transit"),
			patch.object(frappe.db, "set_value"),
			patch.object(frappe, "get_doc", return_value=dc_doc),
			patch("yrp.stock.dimensions.get_stock_dimensions", return_value=[{"fieldname": "lot"}, {"fieldname": "received_type"}]),
			patch("essdee_yrp.overrides.stock_entry.get_job_worker_stock_variant", side_effect=lambda _doc, item: item),
			patch("yrp.stock.stock_ledger.make_sl_entries", side_effect=fake_make_sl_entries),
		):
			doc.on_submit()

		self.assertAlmostEqual(sle_calls[0][0]["qty"], -10.0)
		self.assertAlmostEqual(sle_calls[1][0]["qty"], 9.0)
		self.assertAlmostEqual(sle_calls[1][0]["rate"], 1.0, places=6)
		self.assertAlmostEqual(doc.items[0].rate, 1.0, places=6)
		self.assertAlmostEqual(doc.items[0].amount, 9.0, places=6)
		self.assertAlmostEqual(doc.total_amount, 9.0, places=6)

	def test_on_submit_rejects_zero_valuation_transit_on_weight_adjustment(self):
		doc = self._completion_doc(qty=11.0, rolls=1, rate=0.0)
		with (
			patch.object(frappe.db, "get_value", return_value=(10.0, 0.0)),
			patch.object(frappe.db, "get_single_value", return_value="Seed Transit"),
			patch("yrp.stock.dimensions.get_stock_dimensions", return_value=[{"fieldname": "lot"}, {"fieldname": "received_type"}]),
			patch("essdee_yrp.overrides.stock_entry.get_job_worker_stock_variant", side_effect=lambda _doc, item: item),
			patch(
				"yrp.stock.stock_ledger.make_sl_entries",
				return_value={"entries": {"STED-1": {"sle": "SLE-OUT-0", "qty": 10.0, "value": 0.0, "rate": 0.0}}},
			),
			self.assertRaisesRegex(frappe.ValidationError, "Valuation rate"),
		):
			doc.on_submit()

	def test_on_cancel_reverses_asymmetric_transit_and_destination_sles_and_dc_progress(self):
		doc = self._completion_doc(qty=11.0, rolls=1, rate=1.0)
		live_sles = [
			frappe._dict(
				name="SLE-OUT-1",
				item="FABRIC-22",
				warehouse="Seed Transit",
				uom="Kg",
				voucher_type="YRP Stock Entry",
				voucher_no="STE-COMP-1",
				voucher_detail_no="STED-1",
				posting_date="2026-12-25",
				posting_time="10:00:00",
				qty=-10.0,
				rate=0.0,
				outgoing_rate=1.0,
				lot="LOT-1",
				received_type="Accepted",
			),
			frappe._dict(
				name="SLE-IN-1",
				item="FABRIC-22",
				warehouse="Cutting Warehouse",
				uom="Kg",
				voucher_type="YRP Stock Entry",
				voucher_no="STE-COMP-1",
				voucher_detail_no="STED-1",
				posting_date="2026-12-25",
				posting_time="10:00:00",
				qty=11.0,
				rate=1.0,
				outgoing_rate=0.0,
				lot="LOT-1",
				received_type="Accepted",
			),
		]
		dc_doc = frappe._dict(
			name="DC-1",
			total_delivered_qty=10.0,
			ste_transferred=10.0,
			items=[self._dc_row(delivered=10.0, done=10.0, rolls=1)],
		)
		captured = []
		with (
			patch.object(frappe, "get_all", return_value=live_sles),
			patch.object(frappe, "get_doc", return_value=dc_doc),
			patch.object(frappe.db, "set_value") as set_value_mock,
			patch("yrp.stock.dimensions.get_stock_dimensions", return_value=[{"fieldname": "lot"}, {"fieldname": "received_type"}]),
			patch("yrp.stock.stock_ledger.validate_ledger_reversal"),
			patch("yrp.stock.stock_ledger.validate_ledger_reversed"),
			patch("yrp.stock.stock_ledger.make_sl_entries", side_effect=lambda entries, cancel=False: captured.append((entries, cancel))),
		):
			doc.on_cancel()

		self.assertEqual(len(captured), 1)
		cancel_entries, cancel_flag = captured[0]
		self.assertTrue(cancel_flag)
		self.assertAlmostEqual(cancel_entries[0]["qty"], 10.0)
		self.assertAlmostEqual(cancel_entries[0]["rate"], 1.0)
		self.assertAlmostEqual(cancel_entries[1]["qty"], -11.0)
		self.assertAlmostEqual(cancel_entries[1]["outgoing_rate"], 1.0)
		dc_updates = [call for call in set_value_mock.call_args_list if call.args[0] == "YRP Delivery Challan"]
		self.assertAlmostEqual(dc_updates[0].args[2]["ste_transferred"], 0.0)
		self.assertEqual(dc_updates[0].args[2]["transfer_complete"], 0)
