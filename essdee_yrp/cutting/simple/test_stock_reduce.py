import json
from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase

from essdee_yrp.cutting.simple import stock_reduce


class TestStockReduceHelpers(UnitTestCase):
	def test_parse_lots_deduplicates_and_rejects_empty(self):
		self.assertEqual(stock_reduce.parse_lots('["LOT-1", " LOT-2 ", "LOT-1", ""]'), ["LOT-1", "LOT-2"])
		self.assertEqual(stock_reduce.parse_lots(["LOT-A", "LOT-B"]), ["LOT-A", "LOT-B"])
		for bad in ("[]", [], None, ""):
			with self.assertRaises(frappe.ValidationError):
				stock_reduce.parse_lots(bad)

	def test_summarize_reducible_items_aggregates_total_qty_and_lots(self):
		rows = [
			{"item": "Fab-Black-34", "parent_item": "Fab", "item_name": "Fab Black 34", "uom": "Kg", "lot": "LOT-2", "qty": 12.5},
			{"item": "Fab-Black-34", "parent_item": "Fab", "item_name": "Fab Black 34", "uom": "Kg", "lot": "LOT-1", "qty": 7.25},
			{"item": "Fab-White-30", "parent_item": "Fab", "item_name": "Fab White 30", "uom": "Kg", "lot": "LOT-1", "qty": 5.0},
		]
		summary = stock_reduce.summarize_reducible_items(rows)
		self.assertEqual(
			summary,
			[
				{
					"item": "Fab-Black-34",
					"parent_item": "Fab",
					"item_name": "Fab Black 34",
					"uom": "Kg",
					"total_qty": 19.75,
					"lots": ["LOT-1", "LOT-2"],
					"lot_count": 2,
				},
				{
					"item": "Fab-White-30",
					"parent_item": "Fab",
					"item_name": "Fab White 30",
					"uom": "Kg",
					"total_qty": 5.0,
					"lots": ["LOT-1"],
					"lot_count": 1,
				},
			],
		)

	def test_build_stock_update_rows_carries_dimensions_and_skips_non_positive(self):
		rows = [
			{"item": "Fab-Black-34", "uom": "Kg", "qty": 12.5, "lot": "LOT-1", "received_type": "Accepted"},
			{"item": "Fab-Black-34", "uom": "Kg", "qty": 0, "lot": "LOT-2", "received_type": "Accepted"},
			{"item": "Fab-Black-34", "uom": "Kg", "qty": 3.125, "lot": "LOT-3", "received_type": "Accepted"},
		]
		details = stock_reduce.build_stock_update_rows(rows, ["lot", "received_type"])
		self.assertEqual(
			details,
			[
				{"item_variant": "Fab-Black-34", "uom": "Kg", "update_diff_qty": 12.5, "lot": "LOT-1", "received_type": "Accepted"},
				{"item_variant": "Fab-Black-34", "uom": "Kg", "update_diff_qty": 3.125, "lot": "LOT-3", "received_type": "Accepted"},
			],
		)

	def test_reduce_lot_stock_submits_reduce_stock_update_for_selected_lots_only(self):
		created = {}

		class FakeDoc:
			def __init__(self):
				self.name = "SUE-2026-00001"
				self.values = {}
				self.details = []
				self.inserted = False
				self.submitted = False

			def update(self, values):
				self.values.update(values)

			def set(self, field, rows):
				self.details = rows

			def insert(self):
				self.inserted = True

			def submit(self):
				self.submitted = True

		fake_doc = FakeDoc()
		created["doc"] = fake_doc
		live_rows = [
			frappe._dict(item="Fab-Black-34", uom="Kg", qty=10.0, lot="LOT-1", received_type="Accepted"),
			frappe._dict(item="Fab-Black-34", uom="Kg", qty=6.5, lot="LOT-2", received_type="Accepted"),
		]
		with (
			patch.object(stock_reduce.frappe, "has_permission", return_value=True),
			patch.object(stock_reduce.frappe.db, "exists", return_value=True),
			patch.object(stock_reduce.frappe.db, "get_value", return_value="Seed Cutting Unit"),
			patch.object(stock_reduce, "get_dimension_fieldnames", return_value=["lot", "received_type"]),
			patch.object(stock_reduce, "query_positive_lot_stock", return_value=live_rows) as query,
			patch.object(stock_reduce.frappe, "new_doc", return_value=fake_doc),
		):
			result = stock_reduce.reduce_lot_stock(
				"Seed Cutting Unit", json.dumps(["LOT-1", "LOT-2", "LOT-3"]), "Fab-Black-34"
			)

		query.assert_called_once_with("Seed Cutting Unit", ["LOT-1", "LOT-2", "LOT-3"], item="Fab-Black-34")
		self.assertTrue(fake_doc.inserted and fake_doc.submitted)
		self.assertEqual(fake_doc.values["update_type"], "Reduce")
		self.assertEqual(fake_doc.values["warehouse"], "Seed Cutting Unit")
		self.assertEqual(len(fake_doc.details), 2)
		self.assertEqual(
			result,
			{
				"stock_update": "SUE-2026-00001",
				"warehouse": "Seed Cutting Unit",
				"item": "Fab-Black-34",
				"lots": ["LOT-1", "LOT-2"],
				"total_qty": 16.5,
				"uom": "Kg",
				"rows_reduced": 2,
			},
		)

	def test_reduce_lot_stock_throws_when_item_has_no_stock_in_selected_lots(self):
		with (
			patch.object(stock_reduce.frappe, "has_permission", return_value=True),
			patch.object(stock_reduce.frappe.db, "exists", return_value=True),
			patch.object(stock_reduce, "get_dimension_fieldnames", return_value=["lot", "received_type"]),
			patch.object(stock_reduce, "query_positive_lot_stock", return_value=[]),
		):
			with self.assertRaisesRegex(frappe.ValidationError, "No positive stock found"):
				stock_reduce.reduce_lot_stock("Seed Cutting Unit", '["LOT-1"]', "Fab-Black-34")
