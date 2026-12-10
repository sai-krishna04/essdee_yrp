from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase

from essdee_yrp.garment_grn import (
	_is_stitching_garment_grn,
	_is_stitching_packing_grn,
	calculate_stitching_packing_consumption_plan,
)
from essdee_yrp.overrides.goods_received_note import _new_consumption_plan_kind

IPD = frappe._dict(
	name="IPD-1",
	item="VEST",
	stiching_process="Stitching",
	packing_process="Packing",
	primary_item_attribute="Size",
	is_set_item=0,
)
LOT = frappe._dict(name="LOT-1")
PROCESSES = {"Stitching and Packing": ["Stitching", "Packing"], "Stitching": ["Stitching"]}


def _deliverable(name, item_variant, set_combination="{}", qty=100, stock_update=0):
	return frappe._dict(
		name=name,
		idx=1,
		item_variant=item_variant,
		uom="Nos",
		qty=qty,
		pending_quantity=0,
		stock_update=stock_update,
		is_calculated=1,
		set_combination=set_combination,
	)


def _garment(name, colour, idx):
	return frappe._dict(
		name=name,
		idx=idx,
		item_variant=f"VEST-{colour}-60",
		quantity=10,
		delivered_quantity=10,
		received_qty=1,
		table_index=0,
		row_index=idx,
		set_combination=f'{{"major_colour":"{colour}"}}',
	)


def _work_order(process_name="Stitching and Packing", black_consumed=0):
	return frappe._dict(
		name="WO-SP-1",
		production_detail="IPD-1",
		lot="LOT-1",
		process_name=process_name,
		work_order_calculated_items=[_garment("CALC-BLACK", "Black", 1), _garment("CALC-WHITE", "White", 2)],
		deliverables=[
			_deliverable(
				"IN-FRONT-BLACK",
				"VEST-Front-Black-60",
				'{"major_colour":"Black"}',
				qty=10,
				stock_update=black_consumed,
			),
			_deliverable("IN-FRONT-WHITE", "VEST-Front-White-60", '{"major_colour":"White"}', qty=10),
			_deliverable("IN-BOX", "BOX-60"),
		],
	)


def _process_inputs(_ipd, _lot, process_name, demands):
	"""Fake IPD: one Front panel per garment for Stitching, one box per ten garments for Packing."""
	assert process_name == "Stitching and Packing"
	inputs = []
	for demand in demands:
		colour = demand["item_variant"].split("-")[1]
		inputs.append(
			{
				"item_variant": f"VEST-Front-{colour}-60",
				"qty": demand["qty"],
				"set_combination": demand["set_combination"],
			}
		)
		inputs.append(
			{"item_variant": "BOX-60", "qty": demand["qty"] / 10, "uom": "Nos", "set_combination": "{}"}
		)
	return inputs, []


def _packed_boxes(stock_qty):
	return frappe._dict(
		name="GRN-ROW-1",
		idx=1,
		item_variant="VEST-60",
		quantity=stock_qty / 10,
		stock_qty=stock_qty,
		uom="Box",
		ref_doctype="YRP Work Order Receivables",
		ref_docname="WO-OUT-60",
		set_combination="{}",
	)


def _grn(**values):
	return frappe._dict(against="YRP Work Order", against_id="WO-SP-1", **values)


class TestStitchingPackingGrn(UnitTestCase):
	def setUp(self):
		self.work_order = _work_order()
		patches = [
			patch(
				"essdee_yrp.garment_grn.frappe.get_cached_doc",
				side_effect=lambda doctype, _name: {
					"YRP Work Order": self.work_order,
					"YRP Item Production Detail": IPD,
				}.get(doctype, LOT),
			),
			patch("essdee_yrp.garment_grn.frappe.get_doc", side_effect=lambda *_args: self.work_order),
			patch("essdee_yrp.garment_work_order._processes", side_effect=lambda name: PROCESSES[name]),
			patch(
				"essdee_yrp.garment_work_order.calculate_garment_process_rows", side_effect=_process_inputs
			),
			patch("yrp.utils.get_variant_attr_details", return_value={"Size": "60"}),
			patch("essdee_yrp.finishing.packing_grn.get_variant_attr_details", return_value={"Size": "60"}),
			patch(
				"essdee_yrp.garment_grn.get_parent_item",
				side_effect=lambda variant: "VEST" if variant.startswith("VEST") else "BOX",
			),
			patch("essdee_yrp.fabric_reference.get_reference_allocations", return_value={}),
			patch(
				"yrp.stock.utils.get_conversion_factor",
				return_value={"conversion_factor": 1, "stock_uom": "Nos"},
			),
			patch(
				"yrp.yrp.doctype.yrp_work_order.yrp_work_order._stock_dimension_values",
				return_value={},
			),
			patch(
				"essdee_yrp.fabric_grn._input_plan_row",
				side_effect=lambda required, source, qty, *_: (
					required["goods_received_note_item"],
					source["row"].name,
					qty,
				),
			),
		]
		for patcher in patches:
			patcher.start()
			self.addCleanup(patcher.stop)

	def test_combined_group_receipt_uses_its_own_route(self):
		grn = _grn()

		self.assertTrue(_is_stitching_packing_grn(grn))
		self.assertFalse(_is_stitching_garment_grn(grn))
		with patch("essdee_yrp.folding_lot.is_folding_lot", return_value=False):
			self.assertEqual(_new_consumption_plan_kind(grn), "stitching_packing")

	def test_separate_stitching_receipt_keeps_stitching_route(self):
		self.work_order = _work_order("Stitching")
		grn = _grn()

		self.assertFalse(_is_stitching_packing_grn(grn))
		self.assertTrue(_is_stitching_garment_grn(grn))

	def test_packing_flag_keeps_packing_route(self):
		self.assertFalse(_is_stitching_packing_grn(_grn(includes_packing=1)))

	def _plan_totals(self, pieces):
		grn = _grn(items=[_packed_boxes(pieces)], flags=frappe._dict(skip_input_stock_check=True))
		totals = {}
		for output, deliverable, quantity in calculate_stitching_packing_consumption_plan(grn):
			self.assertEqual(output, "GRN-ROW-1")
			totals[deliverable] = totals.get(deliverable, 0) + quantity
		return totals

	def test_boxes_consume_panels_per_garment_and_packing_accessories(self):
		self.assertEqual(self._plan_totals(15), {"IN-FRONT-BLACK": 10, "IN-FRONT-WHITE": 5, "IN-BOX": 1.5})

	def test_colour_split_follows_unconsumed_delivered_panels(self):
		self.work_order = _work_order(black_consumed=4)

		self.assertEqual(self._plan_totals(15), {"IN-FRONT-BLACK": 6, "IN-FRONT-WHITE": 9, "IN-BOX": 1.5})
