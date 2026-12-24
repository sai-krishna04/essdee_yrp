# Copyright (c) 2026, anas@essdee.fit and contributors
# For license information, please see license.txt
"""Regression tests for the fabric WO Calculate backend.

Legacy attribute-less yarn Items remain supported. Variant-aware yarn recipes
carry the physical input Colour in their knitting matrix combinations.

Fixtures follow test_cloth_program's pattern — everything created inside the
rolled-back test transaction, no frappe.db.commit()."""

import json
from unittest import TestCase
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt, nowdate
from yrp.attribute_links import value as _attribute_value

from essdee_yrp.api import cloth_program
from essdee_yrp.api.cloth_program import build_cloth_programs
from essdee_yrp.api.test_cloth_program import (
	_ensure_iav,
	_ensure_item,
	_ensure_process,
	_reset_cpd,
)
from essdee_yrp.api.work_order import (
	_apply_cloth_program_fill,
	_apply_dyeing_receivable_fill,
	_consolidate_default_knitting_rows,
	_consolidate_fabric_rows,
	_dyeing_source_process,
	_execution_parameters,
	_fabric_execution_key,
	_guard_untransacted_fabric_calculation,
	_hydrate_knitting_execution_defaults,
	_lock_calculation_target,
	_merge_source_context,
	_normalize_generated_uom_rows,
	_resolve_variant,
	_selected_lot_fabrics,
	calculate_fabric_deliverables,
	get_fabric_deliverable_context,
	get_work_order_selection_context,
)
from essdee_yrp.cloth_execution import get_row_execution_parameters
from essdee_yrp.essdee_yrp.doctype.sd_yrp_ipd_settings.sd_yrp_ipd_settings import (
	get_colour_attribute,
	get_dia_attribute,
)
from essdee_yrp.fabric_grn import calculate_consumption_plan
from essdee_yrp.fabric_reference import (
	get_reference_allocations,
	scale_reference_allocations,
)
from essdee_yrp.fabric_source import fill_from_source_grns
from essdee_yrp.hooks import override_whitelisted_methods
from essdee_yrp.ipd_validations import allow_generated_cloth_ipd_insert
from essdee_yrp.overrides.delivery_challan import EssdeeDeliveryChallan
from essdee_yrp.work_order_actions import get_delivery_challan_defaults
from essdee_yrp.work_order_hooks import validate_fabric_execution_immutable


class TestWorkOrderDeliveryChallanDefaults(TestCase):
	def test_source_location_and_warehouse_are_left_for_operator(self):
		work_order = frappe._dict(
			name="WO-MANUAL-SOURCE-1",
			lot="LOT-MANUAL-SOURCE-1",
			includes_packing=0,
			delivery_address="SOURCE-BILLING",
			delivery_address_details="Source address",
			supplier_address="TARGET-BILLING",
			supplier_address_details="Target address",
		)
		base_defaults = {
			"from_location": "WORK-ORDER-DELIVERY-LOCATION",
			"from_warehouse": "WORK-ORDER-DELIVERY-WAREHOUSE",
			"supplier": "JOB-WORKER",
			"to_warehouse": "JOB-WORKER-WAREHOUSE",
			"items": [],
			"item_details": [],
		}

		with (
			patch(
				"essdee_yrp.work_order_actions._open_submitted_work_order",
				return_value=work_order,
			),
			patch("frappe.has_permission", return_value=True),
			patch(
				"yrp.yrp.doctype.yrp_delivery_challan.yrp_delivery_challan.get_work_order_defaults",
				return_value=base_defaults,
			),
		):
			defaults = get_delivery_challan_defaults(work_order.name)

		self.assertEqual(defaults["from_location"], "")
		self.assertEqual(defaults["from_warehouse"], "")
		self.assertEqual(defaults["supplier"], "JOB-WORKER")
		self.assertEqual(defaults["to_warehouse"], "JOB-WORKER-WAREHOUSE")

	def test_required_addresses_are_copied_from_work_order(self):
		work_order = frappe._dict(
			name="WO-ADDRESS-1",
			lot="LOT-ADDRESS-1",
			includes_packing=0,
			delivery_address="SOURCE-BILLING",
			delivery_address_details="Source address",
			supplier_address="TARGET-BILLING",
			supplier_address_details="Target address",
		)

		with (
			patch(
				"essdee_yrp.work_order_actions._open_submitted_work_order",
				return_value=work_order,
			),
			patch("frappe.has_permission", return_value=True),
			patch(
				"yrp.yrp.doctype.yrp_delivery_challan.yrp_delivery_challan.get_work_order_defaults",
				return_value={"items": [], "item_details": []},
			),
		):
			defaults = get_delivery_challan_defaults(work_order.name)

		self.assertEqual(defaults["from_address"], "SOURCE-BILLING")
		self.assertEqual(defaults["from_address_details"], "Source address")
		self.assertEqual(defaults["supplier_address"], "TARGET-BILLING")
		self.assertEqual(defaults["supplier_address_details"], "Target address")

	def test_zero_pending_rows_allow_excess_only_in_grouped_editor(self):
		work_order = frappe._dict(
			name="WO-EXCESS-1",
			lot="LOT-EXCESS-1",
			includes_packing=0,
			delivery_address="SOURCE-BILLING",
			delivery_address_details="Source address",
			supplier_address="TARGET-BILLING",
			supplier_address_details="Target address",
		)
		base_defaults = {
			"items": [
				{"item_variant": "FABRIC-WHITE", "pending_quantity": 0},
				{"item_variant": "FABRIC-GREEN", "pending_quantity": 2},
			],
			"item_details": [
				{
					"items": [
						{
							"values": {
								"White": {"qty": 0, "pending_quantity": 0},
								"Green": {"qty": 2, "pending_quantity": 2},
								"Rib": {"qty": 0, "pending_quantity": -1},
							}
						}
					]
				}
			],
		}

		with (
			patch(
				"essdee_yrp.work_order_actions._open_submitted_work_order",
				return_value=work_order,
			),
			patch("frappe.has_permission", return_value=True),
			patch(
				"yrp.yrp.doctype.yrp_delivery_challan.yrp_delivery_challan.get_work_order_defaults",
				return_value=base_defaults,
			) as base_get_defaults,
		):
			defaults = get_delivery_challan_defaults(
				work_order.name,
				posting_date="2026-08-27",
				posting_time="18:30:00",
			)

		base_get_defaults.assert_called_once_with(
			work_order.name,
			posting_date="2026-08-27",
			posting_time="18:30:00",
		)
		self.assertEqual(defaults["items"][0]["pending_quantity"], 0)
		values = defaults["item_details"][0]["items"][0]["values"]
		self.assertIsNone(values["White"]["pending_quantity"])
		self.assertEqual(values["Green"]["pending_quantity"], 2)
		self.assertIsNone(values["Rib"]["pending_quantity"])

	def test_manual_delivery_challan_selection_uses_same_adapter(self):
		self.assertEqual(
			override_whitelisted_methods[
				"yrp.yrp.doctype.yrp_delivery_challan.yrp_delivery_challan.get_work_order_defaults"
			],
			"essdee_yrp.work_order_actions.get_delivery_challan_defaults",
		)

	def test_saved_draft_onload_keeps_zero_pending_excess_editable(self):
		doc = EssdeeDeliveryChallan({"doctype": "YRP Delivery Challan", "docstatus": 0})
		grouped = [{"items": [{"values": {"default": {"qty": 1.824, "pending_quantity": 0}}}]}]

		with patch(
			"yrp.yrp.doctype.yrp_delivery_challan.yrp_delivery_challan.DeliveryChallan.onload",
			side_effect=lambda: doc.set_onload("item_details", grouped),
		):
			doc.onload()

		value = doc.get_onload("item_details")[0]["items"][0]["values"]["default"]
		self.assertEqual(value["qty"], 1.824)
		self.assertIsNone(value["pending_quantity"])


class TestGeneratedFabricUOM(TestCase):
	def test_physical_pieces_are_converted_before_box_uom_is_applied(self):
		rows = [
			{
				"item_variant": "TEST-PACKED-VARIANT",
				"qty": 20,
				"pending_quantity": 10,
				"stock_update": 5,
				"uom": "Pieces",
			}
		]
		authoritative = frappe._dict(
			uom="Boxes",
			stock_uom="Pieces",
			conversion_factor=10,
		)

		with (
			patch("yrp.stock.uom.resolve_item_uom", return_value=authoritative),
			patch(
				"yrp.stock.utils.get_conversion_factor",
				return_value={"conversion_factor": 1, "stock_uom": "Pieces"},
			),
		):
			_normalize_generated_uom_rows(rows)

		self.assertEqual(rows[0]["uom"], "Boxes")
		self.assertEqual(rows[0]["qty"], 2)
		self.assertEqual(rows[0]["pending_quantity"], 1)
		self.assertEqual(rows[0]["stock_update"], 0.5)


def _ensure_attributed_item(name1, attributes):
	"""An Item that DECLARES the given attributes (like live TT-YARN-GREY,
	which declares Colour while the knitting matrix consumes it attr-less)."""
	name = _ensure_item(name1)
	doc = frappe.get_doc("Item", name)
	have = {r.attribute for r in doc.get("attributes") or []}
	missing = [a for a in attributes if a not in have]
	if missing or not doc.has_variants:
		doc.has_variants = 1
		doc.variant_based_on = "Item Attribute"
		for attr in missing:
			doc.append("attributes", {"attribute": attr})
		doc.save(ignore_permissions=True)
	return name


def _ensure_address(title="_Test WO Calc Sup"):
	existing = frappe.db.get_value("Address", {"address_title": title}, "name")
	if existing:
		return existing
	return (
		frappe.get_doc(
			{
				"doctype": "Address",
				"address_title": title,
				"address_type": "Billing",
				"address_line1": "1 Test Street",
				"city": "Tiruppur",
				"state": "Tamil Nadu",
				"country": "India",
			}
		)
		.insert(ignore_permissions=True)
		.name
	)


def _ensure_default_received_type():
	if frappe.db.get_single_value("YRP Stock Settings", "default_received_type"):
		return
	if not frappe.db.exists("YRP Received Type", "Accepted"):
		rt = frappe.new_doc("YRP Received Type")
		for f in frappe.get_meta("YRP Received Type").fields:
			if f.reqd and f.fieldtype == "Data":
				rt.set(f.fieldname, "Accepted")
		rt.insert(ignore_permissions=True)
	frappe.db.set_single_value("YRP Stock Settings", "default_received_type", "Accepted")


class TestSelectedLotFabrics(TestCase):
	def test_exact_production_detail_excludes_sibling_cloths(self):
		selected = frappe._dict(
			name="selected",
			cloth_item="36's GL Dyed Cloth",
			production_detail="36's GL Dyed Cloth-3",
		)
		sibling = frappe._dict(
			name="sibling",
			cloth_item="30's GL",
			production_detail="30's GL-2",
		)
		wo = frappe._dict(
			item="36's GL Dyed Cloth",
			production_detail="36's GL Dyed Cloth-3",
		)
		lot = frappe._dict(lot_fabric_details=[selected, sibling])

		self.assertEqual(_selected_lot_fabrics(wo, lot), [selected])

	def test_item_fallback_for_legacy_work_order(self):
		selected = frappe._dict(
			name="selected",
			cloth_item="36's GL Dyed Cloth",
			production_detail="36's GL Dyed Cloth-3",
		)
		sibling = frappe._dict(
			name="sibling",
			cloth_item="30's GL",
			production_detail="30's GL-2",
		)
		wo = frappe._dict(item="36's GL Dyed Cloth")
		lot = frappe._dict(lot_fabric_details=[selected, sibling])

		self.assertEqual(_selected_lot_fabrics(wo, lot), [selected])


class TestFabricRowConsolidation(TestCase):
	def test_same_physical_variant_is_stored_once_with_route_allocations(self):
		rows = [
			{
				"item_variant": "Yarn 30's GL",
				"qty": 10,
				"pending_quantity": 10,
				"uom": "Kg",
				"received_type": "Accepted",
				"is_calculated": 1,
				"fabric_reference_variant": "Cloth-36-Grey",
			},
			{
				"item_variant": "Yarn 30's GL",
				"qty": 15,
				"pending_quantity": 15,
				"uom": "Kg",
				"received_type": "Accepted",
				"is_calculated": 1,
				"fabric_reference_variant": "Cloth-36-Red",
			},
		]

		result = _consolidate_fabric_rows(rows, "YRP Work Order Deliverables", supports_allocations=True)

		self.assertEqual(len(result), 1)
		self.assertEqual(result[0]["qty"], 25)
		self.assertEqual(result[0]["pending_quantity"], 25)
		self.assertIsNone(result[0]["fabric_reference_variant"])
		self.assertEqual(
			get_reference_allocations(result[0]),
			{"Cloth-36-Grey": 10, "Cloth-36-Red": 15},
		)

	def test_partial_receipt_is_split_by_stored_route_weights(self):
		self.assertEqual(
			scale_reference_allocations(
				{"Cloth-36-Grey": 40, "Cloth-36-Red": 60},
				25,
			),
			{"Cloth-36-Grey": 10, "Cloth-36-Red": 15},
		)

	def test_default_knitting_consolidates_physical_output_and_keeps_one_stable_key(self):
		rows = [
			{
				"item_variant": "CLOTH-36-GREY",
				"qty": 10,
				"pending_quantity": 10,
				"uom": "Kg",
				"fabric_reference_variant": "CLOTH-36-RED",
				"additional_parameters": '{"fabric_execution_key":"fabric-red"}',
			},
			{
				"item_variant": "CLOTH-36-GREY",
				"qty": 15,
				"pending_quantity": 15,
				"uom": "Kg",
				"fabric_reference_variant": "CLOTH-36-NAVY",
				"additional_parameters": '{"fabric_execution_key":"fabric-navy"}',
			},
		]

		first = _consolidate_default_knitting_rows(
			rows,
			"YRP Work Order Receivables",
			supports_allocations=True,
		)
		second = _consolidate_default_knitting_rows(
			list(reversed(rows)),
			"YRP Work Order Receivables",
			supports_allocations=True,
		)

		self.assertEqual(len(first), 1)
		self.assertEqual(first[0]["qty"], 25)
		self.assertEqual(
			get_reference_allocations(first[0]),
			{"CLOTH-36-NAVY": 15, "CLOTH-36-RED": 10},
		)
		first_parameters = get_row_execution_parameters(first[0])
		second_parameters = get_row_execution_parameters(second[0])
		self.assertTrue(first_parameters["fabric_execution_key"].startswith("fabric-"))
		self.assertEqual(first_parameters, second_parameters)


class TestFabricSourceContext(TestCase):
	def setUp(self):
		self.enterContext(patch("frappe.get_system_settings", return_value="Banker's Rounding"))

	def test_empty_source_returns_unavailable_context(self):
		selected = {"value": "1::Dyeing", "process_name": "Dyeing", "label": "Dyeing"}
		availability = {
			"net": {"cloth": 0},
			"received": {"cloth": 20},
			"reserved": {"cloth": 20},
		}
		with (
			patch("essdee_yrp.fabric_source.resolve_source_process", return_value=selected),
			patch("essdee_yrp.fabric_source.get_source_availability", return_value=availability),
		):
			rows = [{"prefill": 30}, {"prefill": 10}]
			arguments = {
				"lot": "LOT-1",
				"ipd": frappe._dict(name="IPD-1", item="cloth"),
				"current_process": "Washing",
				"current_work_order": "WO-1",
				"source_process": selected["value"],
			}
			context = fill_from_source_grns(rows, **arguments)
			self.assertEqual(
				context,
				{
					**selected,
					"received": 20,
					"reserved": 20,
					"available": 0,
					"unavailable": True,
					"unmatched": [],
				},
			)
			self.assertEqual(rows, [{"prefill": 0, "source_available": 0}] * 2)

	def test_dyeing_fill_from_knitting_uses_the_cloth_program(self):
		lot = frappe._dict(
			lot_fabric_programs=[
				frappe._dict(
					cloth_item="Cloth", dia="12 Dia", colour="Black", weight=46, reference_item_variant="Cloth-12-Black"
				)
			]
		)
		knitting = {"process_name": "Knitting"}
		cases = (
			("dyeing", knitting, 46),
			("dyeing", {"process_name": "Dyeing"}, 5),
			("identity", knitting, 5),
		)
		for kind, source, expected in cases:
			with (
				self.subTest(kind=kind, source=source),
				patch(
					"essdee_yrp.api.work_order._is_default_knitting_process",
					side_effect=lambda name: name == "Knitting",
				),
				patch("essdee_yrp.api.work_order.get_dia_attribute", return_value="Dia"),
				patch("essdee_yrp.api.work_order.get_colour_attribute", return_value="Colour"),
			):
				rows = [
					{
						"out_attrs": {"Dia": "12 Dia", "Colour": "Black"},
						"reference_item_variant": "Cloth-12-Black",
						"source_available": 10,
						"prefill": 5,
					}
				]
				_apply_cloth_program_fill(rows, kind, source, lot, "Cloth")
				self.assertEqual(rows[0]["prefill"], expected)

	def test_only_rows_after_a_dyeing_source_fill_from_dyeing_receivables(self):
		options = [{"value": "1::Dyeing", "process_name": "Dyeing"}, {"value": "0::Knitting", "process_name": "Knitting"}]
		kinds = {"Dyeing": "dyeing", "Knitting": "knitting"}
		cases = (
			("compacting", "1::Dyeing", "Dyeing"),
			("identity", "1::Dyeing", "Dyeing"),
			("compacting", "0::Knitting", None),
			("dyeing", "1::Dyeing", None),
			("compacting", None, None),
		)
		for kind, step, expected in cases:
			with (
				self.subTest(kind=kind, step=step),
				patch(
					"essdee_yrp.api.work_order._source_step_kind",
					side_effect=lambda _ipd, process: kinds[process],
				),
			):
				self.assertEqual(_dyeing_source_process(frappe._dict(), kind, options, step), expected)

	def test_fill_after_dyeing_puts_the_full_dyeing_receivables(self):
		with (
			patch(
				"essdee_yrp.api.work_order.get_submitted_receivables_by_reference",
				return_value={("", "30 Dia", "Black"): 1.4},
			) as receivables,
			patch("essdee_yrp.api.work_order.get_dia_attribute", return_value="Dia"),
			patch("essdee_yrp.api.work_order.get_colour_attribute", return_value="Colour"),
		):
			rows = [
				{
					"in_attrs": {"Dia": "30 Dia", "Colour": "Black"},
					"out_attrs": {"Dia": "32 Dia", "Colour": "Black"},
					"prefill": 0.3,
				}
			]
			with patch("essdee_yrp.api.work_order._variant_dia_colours", return_value={}):
				_apply_dyeing_receivable_fill(rows, "Dyeing", "LOT-1", "Cloth")
			self.assertEqual(rows[0]["prefill"], 1.4)
			receivables.assert_called_with("LOT-1", "Dyeing", "Cloth")

	def test_any_unavailable_fabric_blocks_the_merged_context(self):
		available = {"value": "1::Dyeing", "available": 20}
		unavailable = {"value": "1::Dyeing", "available": 0, "unavailable": True}
		for contexts in ((available, unavailable), (unavailable, available)):
			with self.subTest(contexts=contexts):
				merged = _merge_source_context(*contexts)
				self.assertTrue(merged["unavailable"])
				self.assertEqual(merged["available"], 20)


class TestFabricExecutionContract(TestCase):
	def test_saved_manual_yarn_quantities_survive_reopen(self):
		qty_rows = [
			{
				"reference_item_variant": "CLOTH-RED",
				"prefill": 0,
				"knitting_inputs": [
					{"item": "YARN-A", "attrs": {}, "qty_per_output": 0.2},
					{"item": "YARN-B", "attrs": {}, "qty_per_output": 0.1},
				],
			}
		]
		work_order = frappe._dict(
			receivables=[
				frappe._dict(
					qty=30,
					fabric_reference_variant="CLOTH-RED",
					fabric_reference_allocations='{"CLOTH-RED":30}',
				)
			],
			deliverables=[
				frappe._dict(
					is_calculated=1,
					item_variant="YARN-A",
					qty=7,
					fabric_reference_variant="CLOTH-RED",
					fabric_reference_allocations='{"CLOTH-RED":7}',
				),
				frappe._dict(
					is_calculated=1,
					item_variant="YARN-B",
					qty=11,
					fabric_reference_variant="CLOTH-RED",
					fabric_reference_allocations='{"CLOTH-RED":11}',
				),
			],
		)

		with (
			patch("frappe.db.get_value", side_effect=lambda _dt, item, _field: item),
			patch("essdee_yrp.api.work_order._variant_attrs", return_value={}),
			patch("essdee_yrp.api.work_order._item_attribute_names", return_value=[]),
		):
			_hydrate_knitting_execution_defaults(qty_rows, work_order)

		self.assertEqual(qty_rows[0]["prefill"], 30)
		self.assertEqual(
			[option["prefill"] for option in qty_rows[0]["knitting_inputs"]],
			[7, 11],
		)

	def test_execution_parameters_are_stable_parseable_and_fit_data_field(self):
		execution_key = _fabric_execution_key("SOURCE", "MATRIX", "REFERENCE")
		parameters = _execution_parameters(
			execution_key,
			"YRP-IPD-PROCESS-MATRIX-WITH-A-NAME-LONGER-THAN-THE-DATA-FIELD:" + "9" * 80,
		)
		parsed = get_row_execution_parameters(frappe._dict(additional_parameters=parameters))

		self.assertLessEqual(len(parameters), 140)
		self.assertEqual(parsed["fabric_execution_key"], execution_key)
		self.assertTrue(parsed["matrix_key"].startswith("matrix-"))

	def test_recalculation_is_blocked_after_deliverable_or_receivable_movement(self):
		with self.assertRaisesRegex(frappe.ValidationError, "already moved"):
			_guard_untransacted_fabric_calculation(
				frappe._dict(
					deliverables=[
						frappe._dict(
							is_calculated=1,
							qty=10,
							pending_quantity=5,
							stock_update=0,
						)
					],
					receivables=[],
				)
			)

		with self.assertRaisesRegex(frappe.ValidationError, "already been received"):
			_guard_untransacted_fabric_calculation(
				frappe._dict(
					deliverables=[],
					receivables=[frappe._dict(qty=10, pending_quantity=9)],
				)
			)

	def test_versioned_calculation_locks_lot_before_work_order(self):
		queries = []

		def sql(query, values=None, **kwargs):
			del values, kwargs
			queries.append(" ".join(query.split()))
			if "FOR UPDATE" not in query:
				return [("LOT-LOCK-1", 1)]
			if "tabYRP Work Order" in query:
				return [("LOT-LOCK-1", 1)]
			return [("LOT-LOCK-1",)]

		with (
			patch("frappe.db.has_column", return_value=True),
			patch("frappe.db.sql", side_effect=sql),
		):
			_lock_calculation_target("WO-LOCK-1")

		locks = [query for query in queries if "FOR UPDATE" in query]
		self.assertIn("tabSD YRP Lot", locks[0])
		self.assertIn("tabYRP Work Order", locks[1])

	def test_update_after_submit_rejects_execution_contract_change(self):
		parameters = '{"fabric_execution_key":"fabric-1"}'
		previous = frappe._dict(
			lot="LOT-1",
			production_detail="IPD-1",
			process_name="Dyeing",
			item="CLOTH",
			cloth_execution_version=1,
			deliverables=[
				frappe._dict(
					name="ROW-1",
					item_variant="CLOTH-32-GREY",
					qty=10,
					pending_quantity=10,
					is_calculated=1,
					additional_parameters=parameters,
				)
			],
			receivables=[],
		)
		current = frappe._dict(previous.copy())
		current.flags = frappe._dict()
		current.deliverables = [frappe._dict(previous.deliverables[0].copy())]
		current.deliverables[0].qty = 11
		current.get_doc_before_save = lambda: previous

		with (
			patch("yrp.stock.dimensions.get_dimension_fieldnames", return_value=[]),
			self.assertRaisesRegex(frappe.ValidationError, "only through Calculate"),
		):
			validate_fabric_execution_immutable(current)

	def test_fabric_contract_allows_lifecycle_progress_fields(self):
		parameters = '{"fabric_execution_key":"fabric-1"}'
		previous = frappe._dict(
			lot="LOT-1",
			production_detail="IPD-1",
			process_name="Dyeing",
			item="CLOTH",
			supplier="OLD-SUPPLIER",
			cloth_execution_version=1,
			open_status=None,
			deliverables=[
				frappe._dict(
					name="ROW-1",
					item_variant="CLOTH-32-GREY",
					qty=10,
					pending_quantity=10,
					stock_update=0,
					is_calculated=1,
					additional_parameters=parameters,
				)
			],
			receivables=[],
		)
		current = frappe._dict(previous.copy())
		current.flags = frappe._dict()
		current.open_status = "Close"
		current.supplier = "NEW-SUPPLIER"
		current.deliverables = [frappe._dict(previous.deliverables[0].copy())]
		current.deliverables[0].pending_quantity = 4
		current.deliverables[0].stock_update = 6
		current.get_doc_before_save = lambda: previous

		with patch("yrp.stock.dimensions.get_dimension_fieldnames", return_value=[]):
			validate_fabric_execution_immutable(current)

	def test_fabric_contract_ignores_recreated_child_names_and_order(self):
		parameters = '{"fabric_execution_key":"fabric-1"}'
		previous_rows = [
			frappe._dict(
				name=f"OLD-{index}",
				item_variant=item,
				qty=qty,
				is_calculated=1,
				additional_parameters=parameters,
			)
			for index, (item, qty) in enumerate((("YARN-A", 7), ("YARN-B", 11)), 1)
		]
		previous = frappe._dict(
			lot="LOT-1",
			production_detail="IPD-1",
			process_name="Knitting",
			item="CLOTH",
			cloth_execution_version=1,
			deliverables=previous_rows,
			receivables=[],
		)
		current = frappe._dict(previous.copy())
		current.flags = frappe._dict()
		current.deliverables = [
			frappe._dict({**row, "name": f"NEW-{index}"})
			for index, row in enumerate(reversed(previous_rows), 1)
		]
		current.get_doc_before_save = lambda: previous

		with patch("yrp.stock.dimensions.get_dimension_fieldnames", return_value=[]):
			validate_fabric_execution_immutable(current)

	def test_unkeyed_garment_work_order_is_not_managed_by_fabric_contract(self):
		previous = frappe._dict(
			lot="LOT-GARMENT",
			process_name="Sewing",
			deliverables=[frappe._dict(name="ROW-1", item_variant="PANEL", qty=1)],
			receivables=[],
		)
		current = frappe._dict(previous.copy())
		current.flags = frappe._dict()
		current.deliverables = [frappe._dict(name="ROW-1", item_variant="PANEL", qty=2)]
		current.get_doc_before_save = lambda: previous

		with patch("yrp.stock.dimensions.get_dimension_fieldnames", return_value=[]):
			validate_fabric_execution_immutable(current)


def _insert_submitted_receipt(work_order, receivable, qty, suffix, *, item_variant=None):
	frappe.db.set_value("YRP Work Order", work_order.name, "docstatus", 1, update_modified=False)
	grn = frappe.new_doc("YRP Goods Received Note")
	grn.name = f"_Test Exact GRN {suffix}"
	grn.docstatus = 1
	grn.against = "YRP Work Order"
	grn.against_id = work_order.name
	grn.db_insert()

	item = frappe.new_doc("YRP Goods Received Note Item")
	item.name = f"_Test Exact GRNI {suffix}"
	item.parent = grn.name
	item.parenttype = "YRP Goods Received Note"
	item.parentfield = "items"
	item.item_variant = item_variant or receivable.item_variant
	item.quantity = qty
	item.stock_qty = qty
	item.uom = receivable.uom
	item.stock_uom = receivable.uom
	item.conversion_factor = 1
	item.received_type = frappe.db.get_single_value("YRP Stock Settings", "default_received_type")
	if item.meta.get_field("lot"):
		item.lot = work_order.lot
	item.ref_doctype = "YRP Work Order Receivables"
	item.ref_docname = receivable.name
	item.db_insert()
	return grn, item


def _insert_predecessor_stock(work_order, context, qty=30):
	source = frappe.copy_doc(work_order)
	source.process_name = context["source_process"]["process_name"]
	source.set("deliverables", [])
	source.set("receivables", [])
	source.deliverable_details = ""
	source.receivable_details = ""
	for fabric in context["rows"]:
		for row in fabric["qty_rows"]:
			principal = row["input_specs"][0]
			source.append(
				"receivables",
				{
					"item_variant": _resolve_variant(principal["item"], principal["attrs"]),
					"qty": qty,
					"pending_quantity": qty,
					"uom": principal.get("uom") or "Kg",
					"received_type": frappe.db.get_single_value(
						"YRP Stock Settings", "default_received_type"
					),
					"fabric_reference_variant": row.get("reference_item_variant"),
				},
			)
	source.insert(ignore_permissions=True)
	source.db_set("cloth_execution_version", 0, update_modified=False)
	for row in source.receivables:
		_insert_submitted_receipt(source, row, qty, frappe.generate_hash(length=8))


class TestCalculateFabricDeliverables(IntegrationTestCase):
	def setUp(self):
		self.dia = _ensure_iav("Dia", "_Test 60 Dia CPD")
		self.greige = _ensure_iav("Colour", "_Test Greige CPD")
		self.red = _ensure_iav("Colour", "_Test Red CPD")
		self.yarn = _ensure_item("_Test Plain Yarn WOCalc")
		self.assertEqual(frappe.get_doc("Item", self.yarn).get("attributes"), [])
		# Kept outside this legacy cloth recipe to exercise the generic
		# partial-variant compatibility resolver.
		self.declared_item = _ensure_attributed_item("_Test Declared Item WOCalc", ["Colour"])
		# Cloth mirrors live Thermal Rib: declares Dia + Colour.
		self.cloth = _ensure_attributed_item("_Test Cloth WOCalc", ["Dia", "Colour"])
		frappe.db.set_value("Item", self.cloth, "is_cloth_item", 1)
		_reset_cpd(self.cloth)
		self.k_proc = _ensure_process("_Test Knit CPD", is_item_conversion=1)
		self.d_proc = _ensure_process("_Test Dye CPD")
		old_dyeing = frappe.db.get_single_value("SD YRP IPD Settings", "default_dyeing_process")
		frappe.db.set_single_value("SD YRP IPD Settings", "default_dyeing_process", self.d_proc)
		self.addCleanup(frappe.db.set_single_value, "SD YRP IPD Settings", "default_dyeing_process", old_dyeing)
		frappe.db.set_value("YRP Process", self.k_proc, "is_cloth_process", 1)
		frappe.db.set_value("YRP Process", self.d_proc, "is_cloth_process", 1)
		_ensure_default_received_type()

		selection = {
			"cloth_item": self.cloth,
			"yarn_item": self.yarn,
			"knitting_process": self.k_proc,
			"dyeing_process": self.d_proc,
			"compacting_process": None,
			"cloth_per_kg_yarn": 3.0,
			"greige_colour": self.greige,
		}
		# The class shares ONE uncommitted transaction (see _reset_cpd's note) —
		# a Lot inserted by an earlier test's setUp is still visible here.
		if frappe.db.exists("SD YRP Lot", "_Test WOCalc Lot"):
			self.lot = frappe.get_doc("SD YRP Lot", "_Test WOCalc Lot")
		else:
			self.lot = frappe.get_doc(
				{
					"doctype": "SD YRP Lot",
					"lot_name": "_Test WOCalc Lot",
				}
			).insert(ignore_permissions=True)
		demand = {(self.cloth, self.dia, self.red): 48.05}
		with patch.object(cloth_program, "compute_cloth_demand", return_value=demand):
			build_cloth_programs(self.lot.name, [selection])
		self.lot.reload()

		addr = _ensure_address()
		self.wo = frappe.get_doc(
			{
				"doctype": "YRP Work Order",
				"wo_date": nowdate(),
				"process_name": self.k_proc,
				"item": self.cloth,
				"lot": self.lot.name,
				"planned_start_date": nowdate(),
				"planned_end_date": nowdate(),
				"supplier_address": addr,
				"delivery_address": addr,
			}
		).insert(ignore_permissions=True)

	def test_selection_context_requires_explicit_cloth_item_selection(self):
		cloth_ipd = frappe.db.get_value(
			"SD YRP Lot Fabric Detail",
			{"parent": self.lot.name, "cloth_item": self.cloth},
			"production_detail",
		)
		context = get_work_order_selection_context(self.lot.name, self.k_proc)
		self.assertTrue(context["is_cloth_process"])
		self.assertTrue(context["process_is_cloth_process"])
		self.assertEqual(context["item_options"], [self.cloth])
		self.assertIsNone(context["auto_item"])
		self.assertIsNone(context["auto_production_detail"])
		# Once Item is selected, the server hook derives and stores the IPD.
		self.wo.reload()
		self.assertEqual(self.wo.production_detail, cloth_ipd)

	def test_generic_identity_washing_is_a_reference_aware_gated_stage(self):
		"""An ordered no-change Washing step receives Greige from Knitting,
		preserves the final route reference, and becomes Dyeing's availability
		source instead of being skipped as a popup-only special case."""
		washing = _ensure_process("_Test Ordered Identity Washing WOCalc")
		frappe.db.set_value("YRP Process", washing, "is_cloth_process", 1)
		fabric = next(row for row in self.lot.lot_fabric_details if row.cloth_item == self.cloth)
		ipd = frappe.get_doc("YRP Item Production Detail", fabric.production_detail)
		dye_sequence = next(row.sequence for row in ipd.fabric_processes if row.fabric_process == self.d_proc)
		for row in ipd.fabric_processes:
			if row.fabric_process == self.d_proc:
				row.sequence = 30
		for row in ipd.fabric_value_mappings:
			if flt(row.sequence) == flt(dye_sequence):
				row.sequence = 30
		ipd.append(
			"fabric_processes",
			{
				"sequence": 20,
				"fabric_process": washing,
				"input_item": self.cloth,
				"output_item": self.cloth,
				"quantity_ratio": 1,
			},
		)
		# Re-open only this rollback fixture before exercising edited recipes/routes.
		frappe.db.set_value(
			"YRP Item Production Detail", ipd.name, "approval_status", "Not Approved", update_modified=False
		)
		ipd.save(ignore_permissions=True)

		addr = _ensure_address("_Test Ordered Washing WO Supplier")
		wash_wo = frappe.get_doc(
			{
				"doctype": "YRP Work Order",
				"wo_date": nowdate(),
				"process_name": washing,
				"item": self.cloth,
				"lot": self.lot.name,
				"production_detail": ipd.name,
				"planned_start_date": nowdate(),
				"planned_end_date": nowdate(),
				"supplier_address": addr,
				"delivery_address": addr,
			}
		).insert(ignore_permissions=True)
		wash_context = get_fabric_deliverable_context(wash_wo.name)
		_insert_predecessor_stock(wash_wo, wash_context)
		wash_context = get_fabric_deliverable_context(wash_wo.name)
		self.assertEqual(wash_context["kind"], "identity")
		wash_row = wash_context["rows"][0]
		qty_row = next(
			row
			for row in wash_row["qty_rows"]
			if row["out_attrs"] == {"Dia": self.dia, "Colour": self.greige}
		)
		self.assertTrue(qty_row["reference_item_variant"])
		self.assertEqual(
			qty_row["target_attrs"],
			{"Dia": self.dia, "Colour": self.red},
		)

		result = calculate_fabric_deliverables(
			wash_wo.name,
			[
				{
					"fabric_row": wash_row["fabric_row"],
					"entries": [
						{
							"key": qty_row["key"],
							"out_attrs": qty_row["out_attrs"],
							"qty": 12,
						}
					],
				}
			],
			source_process=wash_context["source_process"]["value"],
		)
		self.assertEqual(result, {"deliverables": 1, "receivables": 1})
		wash_wo.reload()
		deliverable = next(row for row in wash_wo.deliverables if row.is_calculated)
		receivable = wash_wo.receivables[0]
		self.assertEqual(deliverable.item_variant, receivable.item_variant)
		self.assertEqual(
			deliverable.fabric_reference_variant,
			qty_row["reference_item_variant"],
		)
		self.assertEqual(
			receivable.fabric_reference_variant,
			qty_row["reference_item_variant"],
		)

		# A generic identity row now appears in get_fabric_step(), so GRN must
		# still take the 1:1 identity consumption path instead of asking for a
		# non-existent process matrix.
		from essdee_yrp.fabric_grn import calculate_consumption_plan

		grn = frappe.new_doc("YRP Goods Received Note")
		grn.against = "YRP Work Order"
		grn.against_id = wash_wo.name
		grn.append(
			"items",
			{
				"item_variant": receivable.item_variant,
				"quantity": 6,
				"uom": receivable.uom,
				"ref_docname": receivable.name,
			},
		)
		with patch(
			"essdee_yrp.fabric_grn._allocate_to_work_order_deliverables",
			side_effect=lambda rows, _wo, _grn: rows,
		):
			consumption = calculate_consumption_plan(grn)
		self.assertEqual(len(consumption), 1)
		self.assertEqual(consumption[0]["item_variant"], receivable.item_variant)
		self.assertEqual(flt(consumption[0]["qty"]), 6)
		self.assertEqual(
			consumption[0]["reference_item_variant"],
			qty_row["reference_item_variant"],
		)

		dye_wo = frappe.get_doc(
			{
				"doctype": "YRP Work Order",
				"wo_date": nowdate(),
				"process_name": self.d_proc,
				"item": self.cloth,
				"lot": self.lot.name,
				"production_detail": ipd.name,
				"planned_start_date": nowdate(),
				"planned_end_date": nowdate(),
				"supplier_address": addr,
				"delivery_address": addr,
			}
		).insert(ignore_permissions=True)
		dye_context = get_fabric_deliverable_context(dye_wo.name)
		self.assertEqual(dye_context["kind"], "dyeing")
		self.assertEqual(
			dye_context["source_process_options"][0]["process_name"],
			washing,
		)

	def test_non_cloth_selection_uses_lot_garment_item_and_ipd(self):
		sewing = _ensure_process("_Test Sewing WO Selection")
		frappe.db.set_value("YRP Process", sewing, "is_cloth_process", 0)
		garment_ipd = frappe.db.get_value(
			"SD YRP Lot Fabric Detail",
			{"parent": self.lot.name, "cloth_item": self.cloth},
			"production_detail",
		)
		frappe.db.set_value(
			"SD YRP Lot",
			self.lot.name,
			{"item": self.cloth, "production_detail": garment_ipd},
		)

		context = get_work_order_selection_context(self.lot.name, sewing)
		self.assertFalse(context["is_cloth_process"])
		self.assertFalse(context["process_is_cloth_process"])
		self.assertEqual(context["item_options"], [self.cloth])
		self.assertIsNone(context["auto_item"])
		self.assertIsNone(context["auto_production_detail"])

	def _calculate(self):
		ctx = get_fabric_deliverable_context(self.wo.name)
		self.assertEqual(ctx["kind"], "knitting")
		self.assertEqual(len(ctx["rows"]), 1)
		row = ctx["rows"][0]
		self.assertEqual(row["yarn_item"], self.yarn)
		self.assertTrue(all(qr["program"] == 48 for qr in row["qty_rows"]))
		payload = [
			{
				"fabric_row": row["fabric_row"],
				"colour": row["greige_colour"],
				"entries": [
					{"key": qr["key"], "qty": qr["balance"] or qr["program"]} for qr in row["qty_rows"]
				],
			}
		]
		return calculate_fabric_deliverables(self.wo.name, payload)

	def test_attribute_less_yarn_calculates_without_colour_demand(self):
		"""The yarn deliverable remains attribute-less while the knitting
		receivable starts the cloth's physical Colour + Dia route."""
		res = self._calculate()
		self.assertEqual(res["deliverables"], 1)
		self.assertEqual(res["receivables"], 1)

		wo = frappe.get_doc("YRP Work Order", self.wo.name)
		delivs = [d for d in wo.get("deliverables") if d.is_calculated]
		self.assertEqual(len(delivs), 1)
		variant = frappe.get_doc("Item", delivs[0].item_variant)
		self.assertEqual((variant.variant_of or variant.name), self.yarn)
		# Owner ruling: NOT Colour-stamped — no attribute rows at all.
		self.assertEqual([r.attribute for r in variant.get("attributes") or []], [])
		# The rounded 48 kg cloth program / 3.0 cloth-per-kg-yarn = 16 kg yarn.
		self.assertAlmostEqual(delivs[0].qty, 48 / 3.0, places=2)

		# The receivable keeps its FULL attribute set (cloth declares Dia+Colour;
		# knitting stamps the greige colour) — declared attrs are never dropped.
		recvs = wo.get("receivables")
		self.assertEqual(len(recvs), 1)
		recv_variant = frappe.get_doc("Item", recvs[0].item_variant)
		self.assertEqual(recv_variant.variant_of, self.cloth)
		self.assertEqual(
			{r.attribute: r.attribute_value for r in recv_variant.attributes},
			{"Dia": self.dia, "Colour": self.greige},
		)

	def test_knitting_ignores_process_default_excess(self):
		"""The Lot program already contains its manually chosen excess."""
		frappe.db.set_value("YRP Process", self.k_proc, "default_excess", 5)
		frappe.clear_cache(doctype="YRP Process")
		try:
			self._calculate()
			self.wo.reload()
			self.assertAlmostEqual(self.wo.receivables[0].qty, 48, places=3)
		finally:
			frappe.db.set_value("YRP Process", self.k_proc, "default_excess", 0)
			frappe.clear_cache(doctype="YRP Process")

	def test_calculate_is_idempotent_for_partial_variant(self):
		"""Second Calculate must REUSE the minted attr-less yarn variant (no
		DuplicateEntryError, no second variant on the yarn Item)."""
		self._calculate()
		self._calculate()
		# Assert the exact name set — a bare len() count would be fragile
		# against sibling tests minting OTHER variants on the same yarn in the
		# shared class transaction (review follow-up).
		self.assertTrue(frappe.db.exists("Item", self.yarn))
		self.assertFalse(frappe.db.exists("Item", {"variant_of": self.yarn}))

	def test_calculated_receivables_keep_process_cost_enforcement(self):
		"""Fabric Calculate must leave ordinary Work Order costing intact.

		A missing approved cost still blocks submit, and the standard YRP
		costing method prices every route-generated receivable.
		"""
		self._calculate()
		wo = frappe.get_doc("YRP Work Order", self.wo.name)

		with patch.object(type(wo), "get_receivable_process_cost", return_value=None):
			with self.assertRaisesRegex(frappe.ValidationError, "No approved Process Cost"):
				wo.submit()

		process_cost = frappe._dict(
			{
				"name": "_Test Fabric Process Cost",
				"depends_on_attribute": 0,
				"process_cost_values": [
					frappe._dict({"min_order_qty": 0, "price": 7.5}),
				],
			}
		)
		with (
			patch.object(
				type(wo),
				"get_receivable_process_cost",
				return_value=process_cost.name,
			),
			patch(
				"yrp.yrp.doctype.yrp_work_order.yrp_work_order.frappe.get_doc",
				return_value=process_cost,
			),
		):
			wo.set_receivable_process_costs(require_approved=True)

		self.assertEqual(wo.process_cost, process_cost.name)
		self.assertTrue(wo.receivables)
		for row in wo.receivables:
			self.assertEqual(row.process_cost, process_cost.name)
			self.assertEqual(flt(row.cost), 7.5)
			self.assertEqual(flt(row.total_cost), round(7.5 * flt(row.qty), 2))

	def test_cloth_work_order_needs_no_approved_ipd(self):
		self.wo.reload()
		status = frappe.db.get_value(
			"YRP Item Production Detail", self.wo.production_detail, "approval_status"
		)
		self.assertEqual(status, "Not Approved")
		self.assertEqual(self._calculate()["receivables"], 1)
		wo = frappe.get_doc("YRP Work Order", self.wo.name)
		with patch.object(type(wo), "get_process_cost_readiness_issues", return_value=[]):
			self.assertEqual(wo.get_submit_readiness_issues(), [])

	def test_garment_work_order_still_requires_approved_ipd(self):
		garment = frappe.get_doc(
			{
				"doctype": "YRP Item Production Detail",
				"item": _ensure_item("_Test Garment Approval WOCalc"),
				"based_on_other_attribute_mapping": 1,
				"packing_mode": "Size Wise Packing",
			}
		)
		garment.flags.skip_ipd_settings_defaults = True
		garment.insert(ignore_permissions=True)
		wo = frappe.get_doc(
			{
				"doctype": "YRP Work Order",
				"production_detail": garment.name,
				"deliverables": [{"item_variant": self.yarn, "qty": 1}],
				"receivables": [{"item_variant": self.cloth, "qty": 1}],
			}
		)
		with patch.object(type(wo), "get_process_cost_readiness_issues", return_value=[]):
			issues = wo.get_submit_readiness_issues()
		self.assertEqual(
			issues, [f"Item Production Detail {garment.name} is not Approved (status: Not Approved)."]
		)

	def test_resolve_variant_keeps_declared_drops_undeclared(self):
		"""_resolve_variant: attrs the Item DECLARES are always kept (full-set
		path); attrs it does NOT declare are dropped instead of poisoning the
		tuple lookup into a duplicate-name insert."""
		from essdee_yrp.api.work_order import _resolve_variant

		v = _resolve_variant(self.declared_item, {"Colour": self.red, "Dia": self.dia})
		doc = frappe.get_doc("Item", v)
		self.assertEqual(
			{r.attribute: r.attribute_value for r in doc.attributes},
			{"Colour": self.red},
		)

	def test_resolve_variant_nonempty_partial_subset(self):
		"""Partial path with a NON-empty subset (cloth declares Dia+Colour,
		only Colour provided): the variant carries just Colour, stamps the
		base-shaped tuple hash, and a second resolve reuses it."""
		from essdee_yrp.api.work_order import _resolve_variant

		v = _resolve_variant(self.cloth, {"Colour": self.red})
		doc = frappe.get_doc("Item", v)
		self.assertEqual(doc.variant_of, self.cloth)
		self.assertEqual(
			{r.attribute: r.attribute_value for r in doc.attributes},
			{"Colour": self.red},
		)
		self.assertEqual(doc.item_tuple_attribute, str(tuple(sorted({"Colour": self.red}.items()))))
		self.assertEqual(_resolve_variant(self.cloth, {"Colour": self.red}), v)

	def test_same_colour_step_is_a_real_work_order_step(self):
		"""Grey Melange -> Grey Melange on Bleaching (the IPD's colour process,
		not the default Dyeing Process) is real work: the chain keeps the step, a
		matrix is built and the WO offers the cloth."""
		from essdee_yrp.fabric_chain import get_fabric_steps

		suffix = frappe.generate_hash(length=6)
		melange = _ensure_iav("Colour", f"_Test Same Melange {suffix}")
		yarn = _ensure_attributed_item(f"_Test Same Yarn {suffix}", ["Colour"])
		cloth = _ensure_attributed_item(f"_Test Same Cloth {suffix}", ["Dia", "Colour"])
		frappe.db.set_value("Item", cloth, "is_cloth_item", 1)
		_reset_cpd(cloth)
		bleaching = _ensure_process(f"_Test Same Bleaching {suffix}")
		frappe.db.set_value("YRP Process", bleaching, "is_cloth_process", 1)
		lot = frappe.get_doc({"doctype": "SD YRP Lot", "lot_name": f"_Test Same Lot {suffix}"}).insert()
		selection = {
			"cloth_item": cloth,
			"yarn_item": yarn,
			"knitting_process": self.k_proc,
			"dyeing_process": bleaching,
			"compacting_process": None,
			"cloth_per_kg_yarn": 1,
			"colour_yarn_recipes": [
				{"colour": melange, "yarn_item": yarn, "yarn_colour": melange, "ratio": 100}
			],
			"fabric_routes": [
				{
					"finished_colour": melange,
					"finished_dia": self.dia,
					"knitting_output_colour": melange,
					"knitting_output_dia": self.dia,
				}
			],
		}
		with patch.object(
			cloth_program, "compute_cloth_demand", return_value={(cloth, self.dia, melange): 12}
		):
			build_cloth_programs(lot.name, [selection])
		lot.reload()
		ipd = frappe.get_doc("YRP Item Production Detail", lot.lot_fabric_details[0].production_detail)
		same_value = [
			m
			for m in ipd.fabric_value_mappings
			if m.role == "Change" and m.from_value == m.to_value == _attribute_value(melange)
		]
		self.assertTrue(same_value)
		self.assertEqual(ipd.dyeing_process, bleaching)

		self.assertIn(bleaching, [step["process_name"] for step in get_fabric_steps(ipd)])
		self.assertTrue(
			frappe.db.exists("YRP IPD Process Matrix", {"ipd": ipd.name, "process_name": bleaching})
		)
		context = get_work_order_selection_context(lot.name, bleaching)
		self.assertEqual(context["item_options"], [cloth])

	def test_identity_washing_keeps_routes_that_bypass_dyeing(self):
		"""Mixed yarn routes at two dias survive before/after Dyeing without
		offering stale intermediate colours or an IPD-wide cross product."""
		suffix = frappe.generate_hash(length=6)
		black = _ensure_iav("Colour", f"_Test Bypass Black {suffix}")
		green = _ensure_iav("Colour", f"_Test Bypass Green {suffix}")
		dia2 = _ensure_iav("Dia", f"_Test Bypass 22 Dia {suffix}")
		yarn = _ensure_attributed_item(f"_Test Bypass Yarn {suffix}", ["Colour"])
		dyed_yarn = _ensure_attributed_item(f"_Test Bypass Dyed Yarn {suffix}", ["Colour"])
		cloth = _ensure_attributed_item(f"_Test Bypass Cloth {suffix}", ["Dia", "Colour"])
		frappe.db.set_value("Item", cloth, "is_cloth_item", 1)
		_reset_cpd(cloth)
		washing = _ensure_process(f"_Test Bypass Washing {suffix}")
		frappe.db.set_value("YRP Process", washing, "is_cloth_process", 1)
		lot = frappe.get_doc({"doctype": "SD YRP Lot", "lot_name": f"_Test Bypass Lot {suffix}"}).insert()
		knitting_colours = {self.red: self.greige, black: black, green: green}
		selection = {
			"cloth_item": cloth,
			"yarn_item": yarn,
			"knitting_process": self.k_proc,
			"dyeing_process": self.d_proc,
			"compacting_process": None,
			"cloth_per_kg_yarn": 1,
			"colour_yarn_recipes": [
				{
					"colour": colour,
					"yarn_item": dyed_yarn if colour == black else yarn,
					"yarn_colour": black if colour == black else self.greige,
					"ratio": 100,
				}
				for colour in knitting_colours
			],
			"fabric_routes": [
				{
					"finished_colour": colour,
					"finished_dia": dia,
					"knitting_output_colour": output_colour,
					"knitting_output_dia": dia,
				}
				for colour, output_colour in knitting_colours.items()
				for dia in (self.dia, dia2)
			],
		}
		demand = {(cloth, dia, colour): 12 for colour in knitting_colours for dia in (self.dia, dia2)}
		with patch.object(cloth_program, "compute_cloth_demand", return_value=demand):
			build_cloth_programs(lot.name, [selection])
		lot.reload()
		ipd = frappe.get_doc("YRP Item Production Detail", lot.lot_fabric_details[0].production_detail)
		wash_step = ipd.append(
			"fabric_processes",
			{
				"sequence": 30,
				"fabric_process": washing,
				"input_item": cloth,
				"output_item": cloth,
				"quantity_ratio": 1,
			},
		)
		# Re-open only this rollback fixture before exercising edited recipes/routes.
		frappe.db.set_value(
			"YRP Item Production Detail", ipd.name, "approval_status", "Not Approved", update_modified=False
		)
		ipd.save()
		addr = _ensure_address()
		wo = frappe.get_doc(
			{
				"doctype": "YRP Work Order",
				"wo_date": nowdate(),
				"process_name": washing,
				"item": cloth,
				"lot": lot.name,
				"production_detail": ipd.name,
				"planned_start_date": nowdate(),
				"planned_end_date": nowdate(),
				"supplier_address": addr,
				"delivery_address": addr,
			}
		).insert()
		# Same identity process moved after and then before Dyeing. Both the
		# popup and Calculate must consume each route's actual incoming state.
		for sequence in (30, 15):
			with self.subTest(sequence=sequence):
				wash_step.sequence = sequence
				# Re-open only this rollback fixture before exercising edited recipes/routes.
				frappe.db.set_value(
					"YRP Item Production Detail",
					ipd.name,
					"approval_status",
					"Not Approved",
					update_modified=False,
				)
				ipd.save()
				context = get_fabric_deliverable_context(wo.name)
				_insert_predecessor_stock(wo, context)
				context = get_fabric_deliverable_context(wo.name)
				row = context["rows"][0]
				self.assertEqual(len(row["qty_rows"]), 6)
				for qty_row in row["qty_rows"]:
					target = qty_row["target_attrs"]
					expected_colour = (
						knitting_colours[target["Colour"]] if sequence == 15 else target["Colour"]
					)
					self.assertEqual(
						qty_row["in_attrs"],
						{
							"Dia": target["Dia"],
							"Colour": expected_colour,
						},
					)
					self.assertEqual(qty_row["out_attrs"], qty_row["in_attrs"])
					self.assertTrue(qty_row["reference_item_variant"])
				result = calculate_fabric_deliverables(
					wo.name,
					[
						{
							"fabric_row": row["fabric_row"],
							"entries": [
								{"key": q["key"], "out_attrs": q["out_attrs"], "qty": 3}
								for q in row["qty_rows"]
							],
						}
					],
					source_process=context["source_process"]["value"],
				)
				self.assertEqual(result, {"deliverables": 6, "receivables": 6})
				wo.reload()
				self.assertEqual(sum(r.qty for r in wo.receivables), 18)

	def test_route_specific_knitting_outputs_drive_context_and_receivables(self):
		"""Each final-colour matrix pre-fills its own physical knitting output.

		Calculation consumes the matched matrix yarn and mints receivables in
		those route-specific colours; no global Greige fallback is involved.
		A cloth recipe remains a Lot-program Knitting stage when its configured
		input contract adds Consume Colour mappings to those yarn inputs.
		"""
		suffix = frappe.generate_hash(length=6)
		grey_melange = _ensure_iav("Colour", f"_Test Routed G Mel {suffix}")
		knitting_dia = _ensure_iav("Dia", f"_Test Routed 18 Dia {suffix}")
		final_dia = _ensure_iav("Dia", f"_Test Routed 22 Dia {suffix}")
		yarn_a = _ensure_attributed_item(f"_Test Routed Yarn A {suffix}", ["Colour"])
		yarn_b = _ensure_attributed_item(f"_Test Routed Yarn B {suffix}", ["Colour"])
		cloth = _ensure_attributed_item(f"_Test Routed Cloth {suffix}", ["Dia", "Colour"])
		frappe.db.set_value("Item", cloth, "is_cloth_item", 1)
		_reset_cpd(cloth)
		knitting = _ensure_process(f"_Test Routed Knit {suffix}", is_item_conversion=1)
		knitting_doc = frappe.get_doc("YRP Process", knitting)
		knitting_doc.set("conversion_input_attributes", [{"attribute": "Colour"}])
		knitting_doc.set(
			"conversion_output_attributes",
			[
				{"attribute": "Dia"},
				{"attribute": "Colour"},
			],
		)
		knitting_doc.save(ignore_permissions=True)
		compacting = _ensure_process(f"_Test Routed Compact {suffix}")

		lot = frappe.get_doc(
			{
				"doctype": "SD YRP Lot",
				"lot_name": f"_Test Routed Lot {suffix}",
			}
		).insert(ignore_permissions=True)
		selection = {
			"cloth_item": cloth,
			"yarn_item": yarn_a,
			"knitting_process": knitting,
			"dyeing_process": self.d_proc,
			"compacting_process": compacting,
			"cloth_per_kg_yarn": 3,
			"colour_yarn_recipes": [
				{
					"colour": self.red,
					"yarn_item": yarn_a,
					"yarn_colour": self.greige,
					"ratio": 100,
				},
				{
					"colour": grey_melange,
					"yarn_item": yarn_b,
					"yarn_colour": grey_melange,
					"ratio": 100,
				},
			],
			"fabric_routes": [
				{
					"finished_colour": self.red,
					"finished_dia": self.dia,
					"knitting_output_colour": self.greige,
					"knitting_output_dia": self.dia,
				},
				{
					"finished_colour": grey_melange,
					"finished_dia": final_dia,
					"knitting_output_colour": grey_melange,
					"knitting_output_dia": knitting_dia,
				},
			],
		}
		demand = {
			(cloth, self.dia, self.red): 30.0,
			(cloth, final_dia, grey_melange): 20.0,
		}
		with patch.object(cloth_program, "compute_cloth_demand", return_value=demand):
			build_cloth_programs(lot.name, [selection])

		addr = _ensure_address(f"_Test Routed WO Supplier {suffix}")
		work_order = frappe.get_doc(
			{
				"doctype": "YRP Work Order",
				"wo_date": nowdate(),
				"process_name": knitting,
				"item": cloth,
				"lot": lot.name,
				"planned_start_date": nowdate(),
				"planned_end_date": nowdate(),
				"supplier_address": addr,
				"delivery_address": addr,
			}
		).insert(ignore_permissions=True)

		context = get_fabric_deliverable_context(work_order.name)
		self.assertEqual(context["kind"], "knitting")
		row = context["rows"][0]
		self.assertTrue(row["reference_routed"])
		routes = {qty_row["target_attrs"]["Colour"]: qty_row for qty_row in row["qty_rows"]}
		self.assertEqual(routes[self.red]["knit_colour"], self.greige)
		self.assertEqual(routes[grey_melange]["knit_colour"], grey_melange)
		self.assertEqual(routes[self.red]["knit_dia"], self.dia)
		self.assertEqual(routes[grey_melange]["knit_dia"], knitting_dia)
		self.assertEqual(routes[self.red]["section"], self.red)
		self.assertEqual(routes[self.red]["row_label"], self.dia)
		self.assertEqual(routes[self.red]["program"], 30)
		self.assertEqual(routes[grey_melange]["program"], 20)
		self.assertEqual(routes[self.red]["prefill"], 30)
		self.assertEqual(routes[grey_melange]["prefill"], 20)

		# A crafted payload cannot override the physical route colour. The
		# server derives it from the stable finished Dia/Colour reference.
		with self.assertRaisesRegex(frappe.ValidationError, "must receive colour"):
			calculate_fabric_deliverables(
				work_order.name,
				[
					{
						"fabric_row": row["fabric_row"],
						"entries": [
							{
								"key": routes[self.red]["key"],
								"colour": self.red,
								"qty": 30,
							}
						],
					}
				],
			)

		result = calculate_fabric_deliverables(
			work_order.name,
			[
				{
					"fabric_row": row["fabric_row"],
					"entries": [
						{
							"key": routes[self.red]["key"],
							"colour": routes[self.red]["knit_colour"],
							"qty": 30,
						},
						{
							"key": routes[grey_melange]["key"],
							"colour": routes[grey_melange]["knit_colour"],
							"qty": 20,
						},
					],
				}
			],
		)
		self.assertEqual(result, {"deliverables": 2, "receivables": 2})

		work_order.reload()
		received_colours = {
			next(
				attr.attribute_value
				for attr in frappe.get_doc("Item", child.item_variant).attributes
				if attr.attribute == "Colour"
			)
			for child in work_order.receivables
		}
		self.assertEqual(received_colours, {self.greige, grey_melange})
		delivered_templates = {
			frappe.db.get_value("Item", child.item_variant, "variant_of") or child.item_variant
			for child in work_order.deliverables
			if child.is_calculated
		}
		self.assertEqual(delivered_templates, {yarn_a, yarn_b})

		# A later draft still pre-fills the full program; the first WO shows as
		# ordered info and a zero balance, never as a subtraction.
		next_work_order = frappe.get_doc(
			{
				"doctype": "YRP Work Order",
				"wo_date": nowdate(),
				"process_name": knitting,
				"item": cloth,
				"lot": lot.name,
				"planned_start_date": nowdate(),
				"planned_end_date": nowdate(),
				"supplier_address": addr,
				"delivery_address": addr,
			}
		).insert(ignore_permissions=True)
		next_context = get_fabric_deliverable_context(next_work_order.name)
		next_routes = {
			qty_row["target_attrs"]["Colour"]: qty_row for qty_row in next_context["rows"][0]["qty_rows"]
		}
		self.assertEqual(next_routes[self.red]["ordered"], 30)
		self.assertEqual(next_routes[self.red]["balance"], 0)
		self.assertEqual(next_routes[self.red]["prefill"], 30)
		self.assertEqual(next_routes[grey_melange]["balance"], 0)
		self.assertEqual(next_routes[grey_melange]["prefill"], 20)

		# The direct GMEL route is absent from the Dyeing popup entirely. Only
		# the Greige -> Red route needs a dyeing Work Order.
		dye_work_order = frappe.get_doc(
			{
				"doctype": "YRP Work Order",
				"wo_date": nowdate(),
				"process_name": self.d_proc,
				"item": cloth,
				"lot": lot.name,
				"planned_start_date": nowdate(),
				"planned_end_date": nowdate(),
				"supplier_address": addr,
				"delivery_address": addr,
			}
		).insert(ignore_permissions=True)
		dye_context = get_fabric_deliverable_context(dye_work_order.name)
		self.assertEqual(dye_context["kind"], "dyeing")
		self.assertEqual(
			dye_context["attributes"],
			{"colour": get_colour_attribute(), "dia": get_dia_attribute()},
		)
		dye_rows = dye_context["rows"][0]["qty_rows"]
		self.assertEqual(len(dye_rows), 1)
		self.assertEqual(
			dye_rows[0]["out_attrs"],
			{"Colour": self.red, "Dia": self.dia},
		)

		# The direct GMEL route skips Dyeing but still changes Dia. Availability
		# for Compacting must therefore come from this route's Knitting ledger,
		# not from a Dyeing stage the route never visits.
		compact_work_order = frappe.get_doc(
			{
				"doctype": "YRP Work Order",
				"wo_date": nowdate(),
				"process_name": compacting,
				"item": cloth,
				"lot": lot.name,
				"planned_start_date": nowdate(),
				"planned_end_date": nowdate(),
				"supplier_address": addr,
				"delivery_address": addr,
			}
		).insert(ignore_permissions=True)
		compact_context = get_fabric_deliverable_context(compact_work_order.name)
		_insert_predecessor_stock(compact_work_order, compact_context)
		compact_context = get_fabric_deliverable_context(compact_work_order.name)
		compact_rows = compact_context["rows"][0]["qty_rows"]
		self.assertEqual(len(compact_rows), 1)
		compact_row = compact_rows[0]
		self.assertEqual(
			compact_row["in_attrs"],
			{"Colour": grey_melange, "Dia": knitting_dia},
		)
		self.assertEqual(
			compact_row["out_attrs"],
			{"Colour": grey_melange, "Dia": final_dia},
		)
		self.assertIsNone(compact_row["available"])
		self.assertIn(
			knitting,
			[option["process_name"] for option in compact_context["source_process_options"]],
		)

		compact_result = calculate_fabric_deliverables(
			compact_work_order.name,
			[
				{
					"fabric_row": compact_context["rows"][0]["fabric_row"],
					"entries": [{"key": compact_row["key"], "qty": 20}],
				}
			],
			source_process=compact_context["source_process"]["value"],
		)
		self.assertEqual(compact_result, {"deliverables": 1, "receivables": 1})
		compact_work_order.reload()
		delivered_attrs = {
			row.attribute: row.attribute_value
			for row in frappe.get_doc(
				"Item",
				compact_work_order.deliverables[0].item_variant,
			).attributes
		}
		received_attrs = {
			row.attribute: row.attribute_value
			for row in frappe.get_doc(
				"Item",
				compact_work_order.receivables[0].item_variant,
			).attributes
		}
		self.assertEqual(
			delivered_attrs,
			{"Colour": grey_melange, "Dia": knitting_dia},
		)
		self.assertEqual(
			received_attrs,
			{"Colour": grey_melange, "Dia": final_dia},
		)


class TestMultiYarnClothIPD(IntegrationTestCase):
	"""Direct cloth-IPD coverage: no Lot demand/auto-builder is involved.

	A minimal Lot child link is created only because the existing Work Order
	fabric API discovers cloth IPDs through Work Order.lot.
	"""

	def _make_ipd(self):
		# Keep generated matrix/group names comfortably below Frappe's
		# 140-character Data/name limit.
		suffix = frappe.generate_hash(length=6)
		dia = _ensure_iav("Dia", f"_Test MY 60 Dia {suffix}")
		greige = _ensure_iav("Colour", f"_Test MY Greige {suffix}")
		red = _ensure_iav("Colour", f"_Test MY Red {suffix}")
		yarn_a = _ensure_item(f"_Test MY Yarn A {suffix}")
		yarn_b = _ensure_item(f"_Test MY Yarn B {suffix}")
		# The requested test shape: yarn templates are plain named Items with
		# no Colour (or any other) attribute.
		self.assertEqual(frappe.get_doc("Item", yarn_a).get("attributes"), [])
		self.assertEqual(frappe.get_doc("Item", yarn_b).get("attributes"), [])

		cloth = _ensure_attributed_item(f"_Test MY Cloth {suffix}", ["Dia", "Colour"])
		frappe.db.set_value("Item", cloth, "is_cloth_item", 1)
		_reset_cpd(cloth)

		knitting = _ensure_process(f"_Test MY Knitting {suffix}", is_item_conversion=1)
		dyeing = _ensure_process(f"_Test MY Dyeing {suffix}")
		washing = _ensure_process(f"_Test MY Washing {suffix}")

		ipd = frappe.new_doc("YRP Item Production Detail")
		ipd.item = cloth
		ipd.is_cloth_item = 1
		ipd.yarn_item = yarn_a  # hidden compatibility field; table is authoritative
		ipd.cloth_per_kg_yarn = 3.0
		ipd.knitting_process = knitting
		ipd.dyeing_process = dyeing
		ipd.compacting_process = None
		ipd.append("yarn_ratio_details", {"yarn_item": yarn_a, "ratio": 60})
		ipd.append("yarn_ratio_details", {"yarn_item": yarn_b, "ratio": 40})
		ipd.append("knitting_dia_details", {"dia": dia})
		ipd.append(
			"dyeing_colour_details",
			{
				"dia": dia,
				"from_colour": greige,
				"to_colour": red,
			},
		)
		# Washing is identity: same cloth in/out, no value-change matrix.
		ipd.append(
			"ipd_processes",
			{
				"process_name": washing,
				"process_item": cloth,
			},
		)
		with allow_generated_cloth_ipd_insert():
			ipd.insert(ignore_permissions=True)
		return frappe.get_doc("YRP Item Production Detail", ipd.name), {
			"dia": dia,
			"greige": greige,
			"red": red,
			"yarn_a": yarn_a,
			"yarn_b": yarn_b,
			"cloth": cloth,
			"knitting": knitting,
			"dyeing": dyeing,
			"washing": washing,
		}

	def _make_work_order(self, ipd, values, process):
		_ensure_default_received_type()
		lot_name = f"_Test MY Lot {self._testMethodName}"
		if frappe.db.exists("SD YRP Lot", lot_name):
			lot = frappe.get_doc("SD YRP Lot", lot_name)
		else:
			lot = frappe.get_doc(
				{
					"doctype": "SD YRP Lot",
					"lot_name": lot_name,
				}
			).insert(ignore_permissions=True)
		if not any(row.production_detail == ipd.name for row in lot.lot_fabric_details):
			lot.append(
				"lot_fabric_details",
				{
					"cloth_item": values["cloth"],
					"production_detail": ipd.name,
				},
			)
			lot.save(ignore_permissions=True)

		addr = _ensure_address("_Test Multi Yarn WO Supplier")
		return frappe.get_doc(
			{
				"doctype": "YRP Work Order",
				"wo_date": nowdate(),
				"process_name": process,
				"item": values["cloth"],
				"lot": lot.name,
				"planned_start_date": nowdate(),
				"planned_end_date": nowdate(),
				"supplier_address": addr,
				"delivery_address": addr,
			}
		).insert(ignore_permissions=True)

	def test_non_versioned_default_knitting_accepts_manual_route_inputs(self):
		ipd, v = self._make_ipd()
		settings = frappe.get_single("SD YRP IPD Settings")
		old_knitting = settings.get("default_knitting_process")
		frappe.db.set_single_value("SD YRP IPD Settings", "default_knitting_process", v["knitting"])
		frappe.clear_cache(doctype="SD YRP IPD Settings")
		try:
			wo = self._make_work_order(ipd, v, v["knitting"])
			wo.db_set("cloth_execution_version", 0, update_modified=False)
			self.assertEqual(wo.production_detail, ipd.name)
			context = get_fabric_deliverable_context(wo.name)
			fabric = context["rows"][0]
			self.assertTrue(fabric["manual_io"])
			qty_row = fabric["qty_rows"][0]
			inputs = [
				{"key": option["key"], "qty": qty}
				for option, qty in zip(qty_row["knitting_inputs"], (9, 5), strict=True)
			]
			result = calculate_fabric_deliverables(
				wo.name,
				[
					{
						"fabric_row": fabric["fabric_row"],
						"colour": v["greige"],
						"entries": [{"key": qty_row["key"], "qty": 30, "inputs": inputs}],
					}
				],
			)
			self.assertEqual(result, {"deliverables": 2, "receivables": 1})
			wo.reload()
			self.assertEqual(wo.cloth_execution_version, 0)
			self.assertEqual(
				{row.item_variant: flt(row.qty) for row in wo.deliverables},
				{v["yarn_a"]: 9, v["yarn_b"]: 5},
			)
			self.assertEqual(flt(wo.receivables[0].qty), 30)
			for row in [*wo.deliverables, *wo.receivables]:
				self.assertFalse(get_row_execution_parameters(row).get("fabric_execution_key"))
			self.assertEqual(
				frappe.parse_json(wo.receivables[0].fabric_reference_allocations),
				{wo.receivables[0].item_variant: 30},
			)
			reopened = get_fabric_deliverable_context(wo.name)
			self.assertTrue(reopened["rows"][0]["manual_io"])
			wo.deliverables[0].db_set("stock_update", 1, update_modified=False)
			with self.assertRaisesRegex(frappe.ValidationError, "already moved"):
				calculate_fabric_deliverables(wo.name, [])
		finally:
			frappe.db.set_single_value("SD YRP IPD Settings", "default_knitting_process", old_knitting)
			frappe.clear_cache(doctype="SD YRP IPD Settings")

	def test_legacy_dyeing_delivers_knitting_actual_dia_receipt(self):
		ipd, v = self._make_ipd()
		actual_dia = _ensure_iav("Dia", f"_Test MY Actual Dia {frappe.generate_hash(length=6)}")
		planned_greige = _resolve_variant(v["cloth"], {"Dia": v["dia"], "Colour": v["greige"]})
		actual_greige = _resolve_variant(v["cloth"], {"Dia": actual_dia, "Colour": v["greige"]})
		dye_wo = self._make_work_order(ipd, v, v["dyeing"])
		dye_wo.db_set("cloth_execution_version", 0, update_modified=False)
		source_process = get_fabric_deliverable_context(dye_wo.name)["source_process"]

		knit_wo = frappe.copy_doc(dye_wo)
		knit_wo.process_name = source_process["process_name"]
		knit_wo.set("deliverables", [])
		knit_wo.append("receivables", {"item_variant": planned_greige, "qty": 30, "pending_quantity": 30, "uom": "Kg"})
		knit_wo.insert(ignore_permissions=True)
		knit_wo.db_set("cloth_execution_version", 0, update_modified=False)
		_insert_submitted_receipt(
			knit_wo, knit_wo.receivables[0], 30, frappe.generate_hash(length=8), item_variant=actual_greige
		)

		context = get_fabric_deliverable_context(dye_wo.name)
		self.assertEqual(context["warnings"], [])
		fabric = context["rows"][0]
		qty_row = next(row for row in fabric["qty_rows"] if row.get("source_item_variant") == actual_greige)
		self.assertIn(f"{actual_dia} (actual, for {v['dia']})", qty_row["label"])
		self.assertEqual(qty_row["source_available"], 30)

		def calculate(qty, fields=("key", "matrix_key", "out_attrs", "source_item_variant")):
			entry = {key: qty_row[key] for key in fields}
			return calculate_fabric_deliverables(
				dye_wo.name,
				[{"fabric_row": fabric["fabric_row"], "entries": [{**entry, "qty": qty}]}],
				source_process=context["source_process"]["value"],
			)

		calculate(31)
		dye_wo.reload()
		self.assertEqual([(row.item_variant, flt(row.qty)) for row in dye_wo.deliverables], [(actual_greige, 31)])
		# A browser still running the pre-fix bundle sends only the row key.
		calculate(25, fields=("key", "matrix_key", "out_attrs"))
		dye_wo.reload()
		self.assertEqual([(row.item_variant, flt(row.qty)) for row in dye_wo.deliverables], [(actual_greige, 25)])
		self.assertEqual(
			[row.item_variant for row in dye_wo.receivables],
			[_resolve_variant(v["cloth"], {"Dia": actual_dia, "Colour": v["red"]})],
		)

	def test_dyeing_grn_on_actual_dia_receivable_consumes_actual_greige(self):
		"""Prod YRP-GRN-2026-02042: 26 Dia output booked on the 24 Dia route, received over plan."""
		ipd, v = self._make_ipd()
		actual_dia = _ensure_iav("Dia", f"_Test MY Actual Dia {frappe.generate_hash(length=6)}")
		planned_red = _resolve_variant(v["cloth"], {"Dia": v["dia"], "Colour": v["red"]})
		actual_red = _resolve_variant(v["cloth"], {"Dia": actual_dia, "Colour": v["red"]})
		actual_greige = _resolve_variant(v["cloth"], {"Dia": actual_dia, "Colour": v["greige"]})
		dye_wo = self._make_work_order(ipd, v, v["dyeing"])
		dye_wo.db_set("cloth_execution_version", 0, update_modified=False)
		route = {"fabric_reference_variant": planned_red, "fabric_reference_allocations": json.dumps({planned_red: 74})}
		dye_wo.append(
			"deliverables", {"item_variant": actual_greige, "qty": 74, "uom": "Kg", "is_calculated": 1, **route}
		)
		dye_wo.append(
			"receivables", {"item_variant": actual_red, "qty": 74, "pending_quantity": 74, "uom": "Kg", **route}
		)
		dye_wo.save(ignore_permissions=True)
		receivable = dye_wo.receivables[0]

		for received in (74, 92.7):
			grn = frappe._dict(
				against="YRP Work Order",
				against_id=dye_wo.name,
				flags=frappe._dict(),
				from_warehouse="_Test Supplier Warehouse",
				items=[
					frappe._dict(
						name="LOCAL-TEST-GRN-ROW",
						item_variant=actual_red,
						quantity=received,
						ref_docname=receivable.name,
					)
				],
			)
			with patch("essdee_yrp.fabric_grn._supplier_stock", return_value=(294, 0)):
				plan = calculate_consumption_plan(grn, dye_wo)
			self.assertEqual(
				{row["item_variant"]: flt(row["quantity"], 3) for row in plan}, {actual_greige: received}
			)

	def _use_supported_route(self, ipd, v):
		"""Rebuild the IPD as Knitting -> colour Dyeing -> identity Washing."""
		ipd.set(
			"ipd_processes",
			[row for row in ipd.get("ipd_processes") or [] if row.get("process_name") != v["washing"]],
		)
		ipd.set("fabric_processes", [])
		ipd.set("fabric_value_mappings", [])
		for sequence, process, input_item, output_item, ratio in (
			(10, v["knitting"], v["yarn_a"], v["cloth"], 3),
			(20, v["dyeing"], v["cloth"], v["cloth"], 1),
			(30, v["washing"], v["cloth"], v["cloth"], 1),
		):
			ipd.append(
				"fabric_processes",
				{
					"sequence": sequence,
					"fabric_process": process,
					"input_item": input_item,
					"output_item": output_item,
					"quantity_ratio": ratio,
				},
			)
		for values in (
			{"sequence": 10, "mapping_index": 0, "attribute": "Dia", "role": "Introduce", "to_value": v["dia"]},
			{
				"sequence": 20,
				"mapping_index": 0,
				"attribute": "Colour",
				"role": "Change",
				"from_value": v["greige"],
				"to_value": v["red"],
			},
			{
				"sequence": 20,
				"mapping_index": 0,
				"attribute": "Dia",
				"role": "Pin",
				"from_value": v["dia"],
				"to_value": v["dia"],
			},
		):
			ipd.append("fabric_value_mappings", values)
		frappe.db.set_value(
			"YRP Item Production Detail", ipd.name, "approval_status", "Not Approved", update_modified=False
		)
		ipd.save(ignore_permissions=True)
		ipd.reload()
		for fieldname, process in (
			("default_knitting_process", v["knitting"]),
			("default_dyeing_process", v["dyeing"]),
		):
			old_value = frappe.db.get_single_value("SD YRP IPD Settings", fieldname)
			frappe.db.set_single_value("SD YRP IPD Settings", fieldname, process)
			self.addCleanup(frappe.db.set_single_value, "SD YRP IPD Settings", fieldname, old_value)
		frappe.clear_cache(doctype="SD YRP IPD Settings")
		self.addCleanup(frappe.clear_cache, doctype="SD YRP IPD Settings")

	def _receive_keyed_knitting_at_actual_dia(self, ipd, v, actual_dia):
		"""Calculate a versioned Knitting WO for 30 Kg and receive it all at the actual Dia."""
		knit_wo = self._make_work_order(ipd, v, v["knitting"])
		self.assertEqual(knit_wo.cloth_execution_version, 1)
		program = frappe.new_doc("SD YRP Lot Fabric Program")
		program.parent = knit_wo.lot
		program.parenttype = "SD YRP Lot"
		program.parentfield = "lot_fabric_programs"
		program.cloth_item = v["cloth"]
		program.colour = v["red"]
		program.dia = v["dia"]
		program.reference_item_variant = _resolve_variant(v["cloth"], {"Dia": v["dia"], "Colour": v["red"]})
		program.weight = 30
		program.db_insert()
		knit_row = get_fabric_deliverable_context(knit_wo.name)["rows"][0]
		knit_qty_row = knit_row["qty_rows"][0]
		calculate_fabric_deliverables(
			knit_wo.name,
			[
				{
					"fabric_row": knit_row["fabric_row"],
					"colour": v["greige"],
					"entries": [
						{
							"key": knit_qty_row["key"],
							"matrix_key": knit_qty_row["key"],
							"qty": 30,
							"inputs": [
								{"key": option["key"], "qty": 30 * option["qty_per_output"]}
								for option in knit_qty_row["knitting_inputs"]
							],
						}
					],
				}
			],
		)
		knit_wo.reload()
		receivable = knit_wo.receivables[0]
		self.assertTrue(get_row_execution_parameters(receivable).get("fabric_execution_key"))
		actual_item = _resolve_variant(v["cloth"], {"Dia": actual_dia, "Colour": v["greige"]})
		_insert_submitted_receipt(
			knit_wo, receivable, 30, frappe.generate_hash(length=8), item_variant=actual_item
		)
		return knit_wo, receivable

	def test_actual_dia_knitting_receipt_maps_to_the_lot(self):
		from essdee_yrp.fabric_substitution import _rebuild_lot_fabric_conversions

		ipd, v = self._make_ipd()
		self._use_supported_route(ipd, v)
		actual_dia = _ensure_iav("Dia", f"_Test MY Actual Dia {frappe.generate_hash(length=6)}")
		knit_wo, receivable = self._receive_keyed_knitting_at_actual_dia(ipd, v, actual_dia)

		_rebuild_lot_fabric_conversions(knit_wo.lot)

		conversions = {
			(row.process_name, row.planned_item, row.actual_item, flt(row.actual_quantity))
			for row in frappe.get_doc("SD YRP Lot", knit_wo.lot).lot_fabric_conversions
		}
		self.assertIn(
			(
				v["knitting"],
				receivable.item_variant,
				_resolve_variant(v["cloth"], {"Dia": actual_dia, "Colour": v["greige"]}),
				30,
			),
			conversions,
		)
		self.assertIn(
			(
				v["dyeing"],
				_resolve_variant(v["cloth"], {"Dia": v["dia"], "Colour": v["red"]}),
				_resolve_variant(v["cloth"], {"Dia": actual_dia, "Colour": v["red"]}),
				30,
			),
			conversions,
		)

	def test_dyeing_after_keyed_knitting_uses_item_and_lot_stock(self):
		ipd, v = self._make_ipd()
		self._use_supported_route(ipd, v)
		actual_dia = _ensure_iav("Dia", f"_Test MY Actual Dia {frappe.generate_hash(length=6)}")
		self._receive_keyed_knitting_at_actual_dia(ipd, v, actual_dia)
		planned_greige = _resolve_variant(v["cloth"], {"Dia": v["dia"], "Colour": v["greige"]})
		actual_greige = _resolve_variant(v["cloth"], {"Dia": actual_dia, "Colour": v["greige"]})

		dye_wo = self._make_work_order(ipd, v, v["dyeing"])
		self.assertFalse(dye_wo.cloth_execution_version)
		dye_wo.db_set("cloth_execution_version", 1, update_modified=False)
		context = get_fabric_deliverable_context(dye_wo.name)
		fabric = context["rows"][0]
		planned_row = next(row for row in fabric["qty_rows"] if not row.get("source_item_variant"))
		actual_row = next(
			row for row in fabric["qty_rows"] if row.get("source_item_variant") == actual_greige
		)
		self.assertEqual(planned_row["source_available"], 0)
		self.assertEqual(actual_row["source_available"], 30)
		self.assertIn(f"{actual_dia} (actual, for {v['dia']})", actual_row["label"])

		calculate_fabric_deliverables(
			dye_wo.name,
			[
				{
					"fabric_row": fabric["fabric_row"],
					"entries": [
						{
							**{key: row.get(key) for key in ("key", "matrix_key", "out_attrs", "source_item_variant")},
							"qty": qty,
						}
						for row, qty in ((planned_row, 10), (actual_row, 25))
					],
				}
			],
			source_process=context["source_process"]["value"],
		)

		dye_wo.reload()
		self.assertFalse(dye_wo.cloth_execution_version)
		self.assertEqual(
			{row.item_variant: flt(row.qty) for row in dye_wo.deliverables if row.is_calculated},
			{planned_greige: 10, actual_greige: 25},
		)
		self.assertEqual(
			{row.item_variant for row in dye_wo.receivables},
			{
				_resolve_variant(v["cloth"], {"Dia": v["dia"], "Colour": v["red"]}),
				_resolve_variant(v["cloth"], {"Dia": actual_dia, "Colour": v["red"]}),
			},
		)
		for row in [*dye_wo.deliverables, *dye_wo.receivables]:
			self.assertFalse(row.get("source_grn") or row.get("source_grn_item"))
			self.assertFalse(get_row_execution_parameters(row).get("source_bucket_key"))

		actual_red = _resolve_variant(v["cloth"], {"Dia": actual_dia, "Colour": v["red"]})
		actual_output = next(row for row in dye_wo.receivables if row.item_variant == actual_red)
		grn = frappe._dict(
			against="YRP Work Order",
			against_id=dye_wo.name,
			flags=frappe._dict(skip_input_stock_check=True),
			items=[
				frappe._dict(
					name="LOCAL-TEST-GRN-ROW",
					item_variant=actual_red,
					quantity=5,
					ref_docname=actual_output.name,
				)
			],
		)
		plan = calculate_consumption_plan(grn, dye_wo)
		self.assertEqual(
			{row["item_variant"]: flt(row["quantity"], 3) for row in plan}, {actual_greige: 5}
		)

		planned_input = next(row for row in dye_wo.deliverables if row.item_variant == planned_greige)
		dye_wo.db_set("docstatus", 1, update_modified=False)
		dc = self._delivery_challan(dye_wo, planned_input, 10)
		with self.assertRaisesRegex(frappe.ValidationError, "(?i)stock|insufficient|short"):
			dc.validate_stock_available()
		self._receive_stock(dc, planned_input, 10)
		dc.validate_stock_available()

	def _delivery_challan(self, work_order, deliverable, qty):
		warehouse = frappe.db.get_value("Warehouse", {"is_group": 0, "disabled": 0}, "name")
		received_type = frappe.db.get_single_value("YRP Stock Settings", "default_received_type")
		dc = frappe.new_doc("YRP Delivery Challan")
		dc.work_order = work_order.name
		dc.from_warehouse = warehouse
		dc.posting_date = nowdate()
		dc.posting_time = "23:59:59"
		dc.lot = work_order.lot
		dc.append(
			"items",
			{
				"item_variant": deliverable.item_variant,
				"qty": qty,
				"delivered_quantity": qty,
				"uom": deliverable.uom,
				"stock_uom": deliverable.uom,
				"conversion_factor": 1,
				"ref_doctype": "YRP Work Order Deliverables",
				"ref_docname": deliverable.name,
				"lot": work_order.lot,
				"received_type": received_type,
			},
		)
		return dc

	def _receive_stock(self, dc, deliverable, qty):
		row = dc.items[0]
		template = frappe.db.get_value("Item", deliverable.item_variant, "variant_of")
		frappe.db.set_value("Item", template or deliverable.item_variant, "is_stock_item", 1)
		entry = frappe.get_doc(
			{
				"doctype": "YRP Stock Entry",
				"purpose": "Material Receipt",
				"posting_date": nowdate(),
				"posting_time": "00:00:01",
				"to_warehouse": dc.from_warehouse,
				"items": [
					{
						"item": deliverable.item_variant,
						"qty": qty,
						"uom": deliverable.uom,
						"conversion_factor": 1,
						"rate": 10,
						"lot": row.lot,
						"received_type": row.received_type,
					}
				],
			}
		)
		entry.insert(ignore_permissions=True)
		entry.submit()


	def test_multi_yarn_matrices_and_three_work_order_processes(self):
		ipd, v = self._make_ipd()

		matrices = frappe.get_all(
			"YRP IPD Process Matrix",
			filters={"ipd": ipd.name},
			fields=["name", "process_name"],
		)
		self.assertEqual({m.process_name for m in matrices}, {v["knitting"], v["dyeing"]})
		self.assertNotIn(v["washing"], {m.process_name for m in matrices})

		knit_name = next(m.name for m in matrices if m.process_name == v["knitting"])
		knit = frappe.get_doc("YRP IPD Process Matrix", knit_name)
		knit_groups = knit.get_combinations_grouped()
		self.assertEqual(len(knit_groups), 1)
		knit_group = next(iter(knit_groups.values()))
		self.assertEqual(
			[(row["item"], flt(row["qty"], 3)) for row in knit_group["input"]],
			[(v["yarn_a"], 0.6), (v["yarn_b"], 0.4)],
		)
		self.assertEqual(knit_group["output"][0]["item"], v["cloth"])
		self.assertAlmostEqual(flt(knit_group["output"][0]["qty"]), 3.0, places=3)
		# This fixture exercises the legacy global yarn-ratio path, which keeps
		# its historical Dia-only knitting output. Colour-wise recipes use the
		# complete Yarn Colour -> Knitting Colour/Dia contract.
		self.assertEqual(knit_group["output"][0]["attrs"], {"Dia": v["dia"]})

		dye_name = next(m.name for m in matrices if m.process_name == v["dyeing"])
		dye = frappe.get_doc("YRP IPD Process Matrix", dye_name)
		dye_group = next(iter(dye.get_combinations_grouped().values()))
		self.assertEqual(dye_group["input"][0]["item"], v["cloth"])
		self.assertEqual(dye_group["output"][0]["item"], v["cloth"])
		self.assertEqual(
			dye_group["input"][0]["attrs"],
			{"Colour": v["greige"], "Dia": v["dia"]},
		)
		self.assertEqual(
			dye_group["output"][0]["attrs"],
			{"Colour": v["red"], "Dia": v["dia"]},
		)

		knit_wo = self._make_work_order(ipd, v, v["knitting"])
		knit_ctx = get_fabric_deliverable_context(knit_wo.name)
		knit_row = knit_ctx["rows"][0]
		self.assertEqual(knit_ctx["kind"], "knitting")
		self.assertEqual(
			[(row["yarn_item"], flt(row["ratio"])) for row in knit_row["yarns"]],
			[(v["yarn_a"], 60.0), (v["yarn_b"], 40.0)],
		)
		knit_result = calculate_fabric_deliverables(
			knit_wo.name,
			[
				{
					"fabric_row": knit_row["fabric_row"],
					"colour": v["greige"],
					"entries": [
						{
							"key": knit_row["qty_rows"][0]["key"],
							"qty": 30,
						}
					],
				}
			],
		)
		self.assertEqual(knit_result, {"deliverables": 2, "receivables": 1})
		knit_wo.reload()
		delivered = {}
		for row in knit_wo.deliverables:
			if not row.is_calculated:
				continue
			template = frappe.db.get_value("Item", row.item_variant, "variant_of") or row.item_variant
			delivered[template] = flt(row.qty)
		self.assertEqual(set(delivered), {v["yarn_a"], v["yarn_b"]})
		self.assertAlmostEqual(delivered[v["yarn_a"]], 6.0, places=3)
		self.assertAlmostEqual(delivered[v["yarn_b"]], 4.0, places=3)
		_insert_submitted_receipt(knit_wo, knit_wo.receivables[0], 30, frappe.generate_hash(length=8))

		dye_wo = self._make_work_order(ipd, v, v["dyeing"])
		dye_wo.db_set("cloth_execution_version", 0, update_modified=False)
		dye_ctx = get_fabric_deliverable_context(dye_wo.name)
		self.assertEqual(dye_ctx["source_process"]["process_name"], v["knitting"])
		self.assertFalse(dye_ctx["source_process"].get("unavailable"))
		dye_row = dye_ctx["rows"][0]
		self.assertEqual(dye_ctx["kind"], "dyeing")
		target = next(row for row in dye_row["qty_rows"] if row["out_attrs"].get("Colour") == v["red"])
		self.assertEqual(target["prefill"], 30)
		with self.assertRaisesRegex(frappe.ValidationError, "must use submitted stock"):
			calculate_fabric_deliverables(
				dye_wo.name,
				[{"fabric_row": dye_row["fabric_row"], "entries": [{"key": target["key"], "qty": 25}]}],
			)
		dye_wo.reload()
		self.assertFalse(dye_wo.deliverables)
		self.assertFalse(dye_wo.receivables)
		dye_result = calculate_fabric_deliverables(
			dye_wo.name,
			[
				{
					"fabric_row": dye_row["fabric_row"],
					"entries": [{"key": target["key"], "qty": 25}],
				}
			],
			source_process=dye_ctx["source_process"]["value"],
		)
		self.assertEqual(dye_result, {"deliverables": 1, "receivables": 1})
		dye_wo.reload()
		self.assertEqual(dye_wo.cloth_execution_version, 0)
		_insert_submitted_receipt(dye_wo, dye_wo.receivables[0], 25, frappe.generate_hash(length=8))

		wash_wo = self._make_work_order(ipd, v, v["washing"])
		wash_ctx = get_fabric_deliverable_context(wash_wo.name)
		wash_row = wash_ctx["rows"][0]
		self.assertEqual(wash_ctx["kind"], "identity")
		red_row = next(
			row for row in wash_row["qty_rows"] if row["out_attrs"] == {"Dia": v["dia"], "Colour": v["red"]}
		)
		wash_result = calculate_fabric_deliverables(
			wash_wo.name,
			[
				{
					"fabric_row": wash_row["fabric_row"],
					"entries": [
						{
							"key": red_row["key"],
							"out_attrs": red_row["out_attrs"],
							"qty": 12,
						}
					],
				}
			],
			source_process=(wash_ctx["source_process"] or {}).get("value"),
		)
		self.assertEqual(wash_result, {"deliverables": 1, "receivables": 1})
		wash_wo.reload()
		wash_deliverable = next(row for row in wash_wo.deliverables if row.is_calculated)
		wash_receivable = wash_wo.receivables[0]
		self.assertEqual(wash_deliverable.item_variant, wash_receivable.item_variant)
		self.assertAlmostEqual(flt(wash_deliverable.qty), 12.0, places=3)
		self.assertAlmostEqual(flt(wash_receivable.qty), 12.0, places=3)

	def test_yarn_ratio_total_must_equal_100(self):
		ipd, _values = self._make_ipd()
		ipd.yarn_ratio_details[1].ratio = 39
		with self.assertRaisesRegex(frappe.ValidationError, "total must be exactly 100"):
			# Re-open only this rollback fixture before exercising edited recipes/routes.
			frappe.db.set_value(
				"YRP Item Production Detail",
				ipd.name,
				"approval_status",
				"Not Approved",
				update_modified=False,
			)
			ipd.save(ignore_permissions=True)

	def test_multi_input_recipe_cannot_consume_its_output_cloth(self):
		ipd, _values = self._make_ipd()
		ipd.set(
			"yarn_ratio_details",
			[
				{
					"yarn_item": ipd.item,
					"ratio": 100,
				}
			],
		)
		with self.assertRaisesRegex(frappe.ValidationError, "cannot use itself as yarn"):
			# Re-open only this rollback fixture before exercising edited recipes/routes.
			frappe.db.set_value(
				"YRP Item Production Detail",
				ipd.name,
				"approval_status",
				"Not Approved",
				update_modified=False,
			)
			ipd.save(ignore_permissions=True)

	def test_item_bom_matches_planned_and_partial_grn_consumption(self):
		"""The WO plan and GRN consumption use the same matrix + Item BOM math."""
		from essdee_yrp.fabric_grn import before_validate as calculate_grn_consumption

		ipd, v = self._make_ipd()
		accessory = _ensure_item(f"_Test MY Knit Chemical {frappe.generate_hash(length=6)}")
		ipd.append(
			"item_bom",
			{
				"item": accessory,
				"qty_of_product": 10,
				"qty_of_bom_item": 2,
				"uom": "Kg",
				"process_name": v["knitting"],
			},
		)
		# Re-open only this rollback fixture before exercising edited recipes/routes.
		frappe.db.set_value(
			"YRP Item Production Detail", ipd.name, "approval_status", "Not Approved", update_modified=False
		)
		ipd.save(ignore_permissions=True)

		work_order = self._make_work_order(ipd, v, v["knitting"])
		context = get_fabric_deliverable_context(work_order.name)
		fabric = context["rows"][0]
		result = calculate_fabric_deliverables(
			work_order.name,
			[
				{
					"fabric_row": fabric["fabric_row"],
					"colour": v["greige"],
					"entries": [
						{
							"key": fabric["qty_rows"][0]["key"],
							"qty": 30,
						}
					],
				}
			],
		)
		self.assertEqual(result, {"deliverables": 3, "receivables": 1})

		work_order.reload()
		planned = {
			(frappe.db.get_value("Item", row.item_variant, "variant_of") or row.item_variant): flt(row.qty)
			for row in work_order.deliverables
			if row.is_calculated
		}
		self.assertAlmostEqual(planned[v["yarn_a"]], 6.0, places=3)
		self.assertAlmostEqual(planned[v["yarn_b"]], 4.0, places=3)
		self.assertAlmostEqual(planned[accessory], 6.0, places=3)

		# Supplier stock is checked separately; this test covers the ratio.

		receivable = work_order.receivables[0]
		grn = frappe.new_doc("YRP Goods Received Note")
		grn.against = "YRP Work Order"
		grn.against_id = work_order.name
		grn.append(
			"items",
			{
				"item_variant": receivable.item_variant,
				"quantity": 12,
				"uom": receivable.uom,
				"ref_docname": receivable.name,
			},
		)
		with patch("essdee_yrp.fabric_grn.validate_supplier_input_stock"):
			calculate_grn_consumption(grn)

		consumed = {
			(frappe.db.get_value("Item", row.item_variant, "variant_of") or row.item_variant): flt(
				row.quantity
			)
			for row in grn.grn_deliverables
		}
		self.assertAlmostEqual(consumed[v["yarn_a"]], 2.4, places=3)
		self.assertAlmostEqual(consumed[v["yarn_b"]], 1.6, places=3)
		self.assertAlmostEqual(consumed[accessory], 2.4, places=3)

	def test_identity_process_plan_includes_item_bom(self):
		"""Matrix-less identity fabric processes still plan their BOM materials."""
		ipd, v = self._make_ipd()
		chemical = _ensure_item(f"_Test MY Wash Chemical {frappe.generate_hash(length=6)}")
		ipd.append(
			"item_bom",
			{
				"item": chemical,
				"qty_of_product": 10,
				"qty_of_bom_item": 0.5,
				"uom": "Kg",
				"process_name": v["washing"],
			},
		)
		# Re-open only this rollback fixture before exercising edited recipes/routes.
		frappe.db.set_value(
			"YRP Item Production Detail", ipd.name, "approval_status", "Not Approved", update_modified=False
		)
		ipd.save(ignore_permissions=True)

		work_order = self._make_work_order(ipd, v, v["washing"])
		context = get_fabric_deliverable_context(work_order.name)
		if context["source_process"]:
			_insert_predecessor_stock(work_order, context)
			context = get_fabric_deliverable_context(work_order.name)
		fabric = context["rows"][0]
		red = next(
			row for row in fabric["qty_rows"] if row["out_attrs"] == {"Dia": v["dia"], "Colour": v["red"]}
		)
		result = calculate_fabric_deliverables(
			work_order.name,
			[
				{
					"fabric_row": fabric["fabric_row"],
					"entries": [
						{
							"key": red["key"],
							"out_attrs": red["out_attrs"],
							"qty": 20,
						}
					],
				}
			],
			source_process=(context["source_process"] or {}).get("value"),
		)
		self.assertEqual(result, {"deliverables": 2, "receivables": 1})
		work_order.reload()
		planned = {
			(frappe.db.get_value("Item", row.item_variant, "variant_of") or row.item_variant): flt(row.qty)
			for row in work_order.deliverables
			if row.is_calculated
		}
		self.assertAlmostEqual(planned[v["cloth"]], 20.0, places=3)
		self.assertAlmostEqual(planned[chemical], 1.0, places=3)


class TestFabricSourceContextMerge(TestCase):
	def test_source_totals_and_unavailable_fabrics_are_preserved(self):
		from essdee_yrp.api.work_order import _merge_source_context

		first = {"value": "1:Knitting", "received": 10, "reserved": 2, "available": 8,
			"unmatched": ["LOCAL-TEST-OTHER"]}
		second = {"value": "1:Knitting", "received": 5, "reserved": 5, "available": 0,
			"unavailable": True, "unmatched": ["LOCAL-TEST-OTHER"]}
		for left, right in ((first, second), (second, first)):
			result = _merge_source_context(left, right)
			self.assertEqual([result[key] for key in ("received", "reserved", "available")], [15, 7, 8])
			self.assertTrue(result["unavailable"])
			self.assertEqual(result["unmatched"], ["LOCAL-TEST-OTHER"])
		self.assertNotIn("unavailable", first)

	def test_different_predecessor_steps_are_rejected(self):
		from essdee_yrp.api.work_order import _merge_source_context

		with self.assertRaises(frappe.ValidationError):
			_merge_source_context({"value": "1:Knitting"}, {"value": "2:Dyeing"})

	def test_duplicate_production_detail_selection_is_rejected(self):
		row = frappe._dict(production_detail="LOCAL-TEST-IPD", cloth_item="LOCAL-TEST-CLOTH")
		lot = frappe._dict(name="LOCAL-TEST-LOT", lot_fabric_details=[row, row.copy()])
		with self.assertRaises(frappe.ValidationError):
			_selected_lot_fabrics(frappe._dict(production_detail="LOCAL-TEST-IPD"), lot)


class TestTerminalFabricSubstitutions(TestCase):
	def test_terminal_rows_use_current_conversion_schema_and_configured_attributes(self):
		from essdee_yrp import fabric_substitution

		def conversion(actual, quantity, received_type="LOCAL-TEST-ACCEPTED", process="Washing"):
			return frappe._dict(production_detail="LOCAL-TEST-IPD", process_name=process,
				planned_item="LOCAL-TEST-PLANNED", actual_item=actual,
				actual_quantity=quantity, received_type=received_type)

		lot = frappe._dict(name="LOCAL-TEST-LOT", lot_fabric_conversions=[
			conversion("LOCAL-TEST-ACTUAL-1", 12), conversion("LOCAL-TEST-ACTUAL-1", 3),
			conversion("LOCAL-TEST-ACTUAL-2", 5), conversion("LOCAL-TEST-REJECTED", 7, "Rejected"),
			conversion("LOCAL-TEST-EARLIER", 20, process="Knitting"),
		])
		with (
			patch.object(fabric_substitution, "_selected_terminal_steps", return_value=[
				{"production_detail": "LOCAL-TEST-IPD", "process_name": "Washing"}]),
			patch.object(fabric_substitution, "_default_received_type", return_value="LOCAL-TEST-ACCEPTED"),
			patch.object(fabric_substitution, "get_dia_attribute", return_value="LOCAL-TEST-DIA"),
			patch.object(fabric_substitution, "get_colour_attribute", return_value="LOCAL-TEST-COLOUR"),
			patch.object(fabric_substitution, "_item_state", return_value={
				"attrs": {"LOCAL-TEST-DIA": "24", "LOCAL-TEST-COLOUR": "Blue"}}),
		):
			result = fabric_substitution.build_lot_fabric_substitutions(lot)
		mapping = result["mappings"][0]
		self.assertEqual(len(result["mappings"]), 1)
		self.assertEqual(mapping["from_item_variant"], "LOCAL-TEST-PLANNED")
		self.assertEqual([row["received_qty"] for row in mapping["actual"]], [15, 5])
		self.assertEqual(mapping["actual"][0]["dia"], "24")
		self.assertEqual(mapping["actual"][0]["colour"], "Blue")
		self.assertTrue(mapping["is_substituted"])
