from copy import deepcopy
from unittest import TestCase
from unittest.mock import MagicMock, patch

import frappe

from essdee_yrp.cutting import plan_lot_refresh
from essdee_yrp.essdee_yrp.doctype.sd_yrp_cutting_plan import sd_yrp_cutting_plan as cutting_plan

SIZES = ("S", "M")


def matrix_row(colour, quantities):
	return {
		"name": "STYLE",
		"attributes": {"Colour": colour, "Stage": "Piece"},
		"item_keys": {"major_colour": colour},
		"pack_attr": "Colour",
		"primary_attribute": "Size",
		"values": {size: {"qty": qty} for size, qty in zip(SIZES, quantities, strict=True)},
	}


def matrix(*rows):
	return [{"primary_attribute_values": list(SIZES), "items": list(rows)}]


def cut_json(rows):
	"""Completed JSON rows shaped like get_complete_cut_structure output."""
	return {
		"total_qty": {"S": 0, "M": 0},
		"items": [
			{
				"attributes": deepcopy(row["attributes"]),
				"item_keys": deepcopy(row["item_keys"]),
				"values": {size: 0 for size in SIZES},
				"completed": False,
				"completed_date": None,
			}
			for group in rows
			for row in group["items"]
		],
	}


def saved_items(groups):
	return [
		frappe._dict(colour=row["attributes"]["Colour"], size=size, quantity=value["qty"])
		for group in groups
		for row in group["items"]
		for size, value in row["values"].items()
	]


class PlanStub:
	def __init__(self, plan_matrix, completed):
		self.name = "ZZ TEST CP"
		self.lot = "ZZ TEST Lot"
		self.production_detail = "ZZ TEST IPD"
		self.version = "V3"
		self.items = saved_items(plan_matrix)
		self.plan_matrix = plan_matrix
		self.completed_items_json = completed
		self.incomplete_items_json = deepcopy(completed)
		self.flags = frappe._dict()

	def set(self, fieldname, rows):
		setattr(self, fieldname, rows)

	def get_no_of_colours(self):
		return len(self.items) / len(SIZES)


class TestCuttingPlanGenerateRefresh(TestCase):
	def refresh(self, doc, lot_matrix, laysheet_colours=()):
		def fetch(rows, _ipd):
			return deepcopy(lot_matrix if rows == "LOT ROWS" else doc.plan_matrix)

		with (
			patch.object(
				plan_lot_refresh.frappe, "get_doc", return_value=frappe._dict(lot_order_details="LOT ROWS")
			),
			patch.object(plan_lot_refresh, "fetch_order_item_details", side_effect=fetch),
			patch.object(plan_lot_refresh, "save_item_details", side_effect=saved_items),
			patch.object(
				plan_lot_refresh,
				"get_complete_incomplete_structure",
				side_effect=lambda _ipd, groups: (cut_json(groups), cut_json(groups)),
			),
			patch.object(plan_lot_refresh, "get_laysheet_colours", return_value=set(laysheet_colours)),
		):
			return plan_lot_refresh.refresh_items_from_lot(doc)

	def colours(self, doc):
		return sorted({row.colour for row in doc.items})

	def test_lot_colour_rename_replaces_plan_colour(self):
		plan = matrix(matrix_row("Airforce", (10, 12)), matrix_row("Black", (5, 5)))
		doc = PlanStub(plan, cut_json(plan))
		lot = matrix(matrix_row("Airforce Navy", (10, 12)), matrix_row("Black", (5, 5)))
		kept = self.refresh(doc, lot)
		self.assertEqual(kept, [])
		self.assertEqual(self.colours(doc), ["Airforce Navy", "Black"])
		json_colours = [row["attributes"]["Colour"] for row in doc.completed_items_json["items"]]
		self.assertEqual(json_colours, ["Airforce Navy", "Black"])
		self.assertTrue(doc.flags.ignore_validate_update_after_submit)
		self.assertEqual(doc.no_of_colours, 2)

	def test_lot_colour_added_and_quantities_updated(self):
		plan = matrix(matrix_row("Black", (5, 5)))
		doc = PlanStub(plan, cut_json(plan))
		lot = matrix(matrix_row("Black", (8, 9)), matrix_row("Red", (3, 4)))
		self.refresh(doc, lot)
		quantities = {(row.colour, row.size): row.quantity for row in doc.items}
		self.assertEqual(quantities, {("Black", "S"): 8, ("Black", "M"): 9, ("Red", "S"): 3, ("Red", "M"): 4})

	def test_cut_progress_is_carried_over(self):
		plan = matrix(matrix_row("Black", (5, 5)))
		completed = cut_json(plan)
		completed["items"][0].update(values={"S": 4, "M": 2}, completed=True, completed_date="2026-12-08")
		completed["total_qty"] = {"S": 4, "M": 2}
		doc = PlanStub(plan, completed)
		self.refresh(doc, matrix(matrix_row("Black", (6, 6)), matrix_row("Red", (1, 1))))
		black, red = doc.completed_items_json["items"]
		self.assertEqual((black["values"], black["completed"]), ({"S": 4, "M": 2}, True))
		self.assertEqual((red["values"], red["completed"]), ({"S": 0, "M": 0}, False))
		self.assertEqual(doc.completed_items_json["total_qty"], {"S": 4, "M": 2})

	def test_removed_colour_with_laysheets_is_kept(self):
		plan = matrix(matrix_row("Airforce", (10, 12)), matrix_row("Black", (5, 5)))
		completed = cut_json(plan)
		completed["items"][0]["values"] = {"S": 7, "M": 0}
		doc = PlanStub(plan, completed)
		lot = matrix(matrix_row("Airforce Navy", (10, 12)), matrix_row("Black", (5, 5)))
		kept = self.refresh(doc, lot, laysheet_colours={"Airforce"})
		self.assertEqual(kept, ["Airforce"])
		self.assertEqual(self.colours(doc), ["Airforce", "Airforce Navy", "Black"])
		airforce = doc.completed_items_json["items"][-1]
		self.assertEqual(
			(airforce["attributes"]["Colour"], airforce["values"]), ("Airforce", {"S": 7, "M": 0})
		)

	def test_dropping_cut_progress_fails_loudly(self):
		plan = matrix(matrix_row("Airforce", (10, 12)))
		completed = cut_json(plan)
		completed["items"][0]["values"] = {"S": 7, "M": 0}
		doc = PlanStub(plan, completed)
		with self.assertRaisesRegex(frappe.ValidationError, "Airforce"):
			self.refresh(doc, matrix(matrix_row("Airforce Navy", (10, 12))))

	def test_empty_lot_fails_loudly(self):
		plan = matrix(matrix_row("Black", (5, 5)))
		doc = PlanStub(plan, cut_json(plan))
		with self.assertRaisesRegex(frappe.ValidationError, "No order item quantities"):
			self.refresh(doc, [])

	def test_laysheet_colours_read_set_combinations_of_active_laysheets(self):
		def get_all(doctype, filters=None, pluck=None):
			if doctype == plan_lot_refresh.LAYSHEET:
				self.assertEqual(filters["status"], ["!=", "Cancelled"])
				return ["CLS-1"]
			return {
				"SD YRP Cutting LaySheet Detail": ['{"major_colour": "Airforce"}', None],
				"SD YRP Cutting LaySheet Bundle": [{"major_colour": "Black", "set_colour": "Grey"}],
				"SD YRP Cutting LaySheet Manual Item": [],
			}[doctype]

		with patch.object(plan_lot_refresh.frappe, "get_all", side_effect=get_all):
			self.assertEqual(plan_lot_refresh.get_laysheet_colours("CP"), {"Airforce", "Black", "Grey"})

	def test_generate_refreshes_items_before_building_cloth(self):
		doc = MagicMock()
		order = []
		with (
			patch.object(cutting_plan, "_get_submitted_cutting_plan", return_value=doc),
			patch.object(
				plan_lot_refresh,
				"refresh_items_from_lot",
				side_effect=lambda _doc: order.append("refresh") or ["Airforce"],
			),
			patch.object(
				cutting_plan,
				"_generate_cloth_requirements",
				side_effect=lambda _doc: (
					order.append("cloth")
					or {"cloth_requirements": 1, "accessory_requirements": 0, "substituted_rows": 0}
				),
			),
		):
			counts = cutting_plan.get_cloth1("ZZ TEST CP")
		self.assertEqual(order, ["refresh", "cloth"])
		self.assertEqual(counts["kept_colours"], ["Airforce"])
		comments = [call.kwargs["text"] for call in doc.add_comment.call_args_list]
		self.assertIn("Kept Airforce: no longer in the Lot but already on LaySheets.", comments)
		doc.save.assert_called_once_with()
