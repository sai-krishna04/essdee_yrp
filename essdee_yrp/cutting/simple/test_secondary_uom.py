import json
from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase

from essdee_yrp.cutting.compacting import add_lot as compacting_add_lot
from essdee_yrp.cutting.simple import entry as simple_entry
from essdee_yrp.cutting.simple import lot_transfer, secondary_uom, stock_reduce
from essdee_yrp.secondary_uom.rule import SecondaryUOMs


class TestSimpleCuttingSecondaryUom(UnitTestCase):
	def test_get_managed_secondary_rule_returns_rule_only_for_manage_stock_uoms(self):
		managed = SecondaryUOMs([{"uom": "Roll", "is_mandatory": 1}, {"uom": "Bag", "is_mandatory": 1}])
		default_only = SecondaryUOMs([{"uom": "Roll", "is_default": 1}])
		empty = SecondaryUOMs([])

		with patch.object(secondary_uom, "get_variant_secondary_uoms", return_value=managed):
			self.assertEqual(
				secondary_uom.get_managed_secondary_rule("Fabric-22"),
				{"uoms": ["Roll", "Bag"], "mandatory": ["Roll", "Bag"], "default": None, "primary": "Roll"},
			)

		with patch.object(secondary_uom, "get_variant_secondary_uoms", return_value=default_only):
			self.assertIsNone(secondary_uom.get_managed_secondary_rule("Trim-1"))

		with patch.object(secondary_uom, "get_variant_secondary_uoms", return_value=empty):
			self.assertIsNone(secondary_uom.get_managed_secondary_rule("Piece-S"))

	def test_apply_managed_secondary_ignores_unmanaged_items_and_writes_managed_rows(self):
		managed = SecondaryUOMs([{"uom": "Roll", "is_mandatory": 1}])
		default_only = SecondaryUOMs([{"uom": "Roll", "is_default": 1}])

		row = {"item_variant": "Fabric-22", "qty": 12}
		with patch.object(secondary_uom, "get_variant_secondary_uoms", return_value=managed):
			entries = secondary_uom.apply_managed_secondary_to_row(
				row, [{"uom": "Roll", "qty": 2}], "Fabric-22"
			)
		self.assertEqual(entries, [{"uom": "Roll", "qty": 2.0}])
		self.assertEqual(row["secondary_uom"], "Roll")
		self.assertEqual(row["secondary_qty"], 2.0)
		self.assertEqual(json.loads(row["secondary_quantities"]), [{"uom": "Roll", "qty": 2.0}])

		unmanaged_row = {"item_variant": "Trim-1", "qty": 5}
		with patch.object(secondary_uom, "get_variant_secondary_uoms", return_value=default_only):
			entries = secondary_uom.apply_managed_secondary_to_row(
				unmanaged_row, [{"uom": "Roll", "qty": 2}], "Trim-1"
			)
		self.assertEqual(entries, [])
		self.assertNotIn("secondary_quantities", unmanaged_row)

	def test_stock_reduce_populates_managed_secondary_quantities_from_override_or_balance(self):
		managed = SecondaryUOMs([{"uom": "Roll", "is_mandatory": 1}])
		rows = [
			{
				"item": "Fabric-22",
				"lot": "LOT-1",
				"received_type": "Accepted",
				"qty": 10.5,
				"uom": "Kg",
				"secondary_uoms": {"uoms": ["Roll"], "mandatory": ["Roll"], "default": None, "primary": "Roll"},
				"secondary_balances": [{"uom": "Roll", "qty": 3.0}],
			},
			{
				"item": "Fabric-22",
				"lot": "LOT-2",
				"received_type": "Accepted",
				"qty": 4.0,
				"uom": "Kg",
				"secondary_uoms": {"uoms": ["Roll"], "mandatory": ["Roll"], "default": None, "primary": "Roll"},
				"secondary_balances": [{"uom": "Roll", "qty": 1.0}],
			},
		]
		overrides = [{"lot": "LOT-1", "received_type": "Accepted", "secondary_quantities": [{"uom": "Roll", "qty": 2}]}]
		with patch.object(secondary_uom, "get_variant_secondary_uoms", return_value=managed):
			details = stock_reduce.build_stock_update_rows(rows, ["lot", "received_type"], secondary_overrides=overrides)
		self.assertEqual(len(details), 2)
		self.assertEqual(details[0]["secondary_uom"], "Roll")
		self.assertEqual(details[0]["secondary_qty"], 2.0)
		self.assertEqual(details[1]["secondary_uom"], "Roll")
		self.assertEqual(details[1]["secondary_qty"], 1.0)

	def test_lot_transfer_items_carry_managed_secondary_quantities(self):
		managed = SecondaryUOMs([{"uom": "Roll", "is_mandatory": 1}])
		source = frappe._dict(
			item="Fabric-22",
			warehouse="WH-1",
			received_type="Accepted",
			qty=10.0,
			uom="Kg",
		)
		with (
			patch.object(lot_transfer.summary, "get_fabric_stock", return_value=[source]),
			patch.object(secondary_uom, "get_variant_secondary_uoms", return_value=managed),
		):
			items = lot_transfer.get_transfer_items(
				"LOT-1",
				"LOT-2",
				[],
				[
					{
						"item": "Fabric-22",
						"warehouse": "WH-1",
						"received_type": "Accepted",
						"qty": 6.0,
						"secondary_quantities": [{"uom": "Roll", "qty": 2}],
					}
				],
			)
		self.assertEqual(len(items), 1)
		self.assertEqual(items[0]["secondary_uom"], "Roll")
		self.assertEqual(items[0]["secondary_qty"], 2.0)

	def test_simple_entry_cloth_detail_records_managed_secondary_qty_in_no_of_rolls(self):
		managed = SecondaryUOMs([{"uom": "Roll", "is_mandatory": 1}])
		with patch.object(secondary_uom, "get_variant_secondary_uoms", return_value=managed):
			detail = simple_entry.get_cloth_detail(
				{
					"cloth_type": "MAIN FABRIC",
					"colour": "White",
					"dia": "22 Dia",
					"used_weight": 12.5,
					"secondary_quantities": [{"uom": "Roll", "qty": 2}],
				},
				item_variant="Fabric-22",
			)
		self.assertEqual(detail["no_of_rolls"], 2.0)

	def test_compacting_get_entered_secondary_quantities_maps_only_populated_rows(self):
		rows = [
			{"item_variant": "Fabric-22", "set_combination": "{}", "qty": 10, "secondary_quantities": [{"uom": "Roll", "qty": 3}]},
			{"item_variant": "Trim-1", "set_combination": "{}", "qty": 5},
		]
		mapped = compacting_add_lot.get_entered_secondary_quantities(rows)
		self.assertEqual(mapped, {("Fabric-22", "{}"): [{"uom": "Roll", "qty": 3}]})
