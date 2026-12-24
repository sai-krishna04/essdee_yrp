from math import floor

import frappe
from frappe import _
from frappe.utils import flt, nowdate
from yrp.stock.dimensions import get_dimension_fieldnames
from yrp.utils import get_variant_attr_details
from yrp.yrp.doctype.yrp_delivery_challan.yrp_delivery_challan import _get_warehouse_for_supplier

from essdee_yrp.api.supplier_warehouse import get_single_location_options
from essdee_yrp.cutting.compacting.add_lot import (
	get_entered_secondary_quantities,
	get_popup_rows,
	make_delivery_challan,
)
from essdee_yrp.cutting.simple.config import check_simple_user
from essdee_yrp.cutting.simple.process_work_order import (
	get_dc_secondary_quantities,
	get_lot_and_ipd,
	get_panel_secondary_info,
	get_process_deliverables,
	is_panel,
)
from essdee_yrp.cutting.simple.secondary_uom import (
	apply_managed_secondary_to_row,
	get_managed_secondary_rule,
)
from essdee_yrp.item_matrix import _canonical_json
from essdee_yrp.overrides.work_order import PROCESS_COST_PENDING_FIELD
from essdee_yrp.secondary_uom.editor import group_items_for_ui
from essdee_yrp.work_order_actions import get_delivery_challan_defaults, get_goods_received_note_defaults

GRN_DOCTYPE = "YRP Goods Received Note"


def _get_open_work_order(work_order):
	if not work_order or not frappe.db.exists("YRP Work Order", work_order):
		frappe.throw(_("Work Order {0} does not exist.").format(work_order))
	wo = frappe.get_doc("YRP Work Order", work_order)
	if wo.docstatus != 1 or wo.open_status != "Open":
		frappe.throw(_("Work Order {0} must be submitted and Open.").format(wo.name))
	return wo


def _pending_deliverables_map(dc_defaults):
	pending = {}
	for row in dc_defaults.get("items") or []:
		key = (row.get("item_variant"), _canonical_json(row.get("set_combination")))
		pending[key] = pending.get(key, 0.0) + max(0.0, flt(row.get("pending_quantity")))
	return pending


def _match_calculated_source_rows(wo, lot_doc):
	"""Map each Work Order calculated item row to its Lot Order Detail source_row."""
	by_key = {}
	for detail in lot_doc.lot_order_details:
		key = (detail.item_variant, _canonical_json(detail.set_combination or "{}"))
		by_key.setdefault(key, []).append(detail)
	matched = []
	seen = set()
	for calc in wo.get("work_order_calculated_items") or []:
		key = (calc.item_variant, _canonical_json(calc.set_combination or "{}"))
		details = by_key.get(key) or []
		for detail in details:
			if detail.name not in seen:
				seen.add(detail.name)
				matched.append((detail, flt(calc.quantity)))
				break
	return matched


def compute_wo_pending_pieces(wo, lot_doc, ipd, pending_by_key, from_warehouse=None):
	"""Pending piece balance on `wo` per calculated lot row, from its pending panel deliverables."""
	default_rt = (
		frappe.db.get_single_value("YRP Stock Settings", "default_received_type")
		if from_warehouse and "received_type" in get_dimension_fieldnames()
		else None
	)
	rows = []
	for detail, planned_qty in _match_calculated_source_rows(wo, lot_doc):
		deliverables = get_process_deliverables(wo_lot := lot_doc, ipd, wo.process_name, [{"source_row": detail.name, "qty": 1}])
		garment_inputs = [row for row in deliverables if is_panel(row, ipd) and flt(row.get("qty")) > 0]
		if not garment_inputs:
			continue
		pending_qty = min(
			floor((flt(pending_by_key.get((row["item_variant"], _canonical_json(row.get("set_combination"))), 0)) + 1e-6) / flt(row["qty"]))
			for row in garment_inputs
		)
		rule, secondary_balances = get_panel_secondary_info(
			garment_inputs, wo_lot.name, warehouse=from_warehouse, received_type=default_rt
		)
		rows.append(
			{
				"source_row": detail.name,
				"item": wo_lot.item,
				"item_variant": detail.item_variant,
				"attributes": get_variant_attr_details(detail.item_variant),
				"balance": flt(min(pending_qty, planned_qty), 3),
				"secondary_uoms": rule,
				"secondary_balances": secondary_balances,
			}
		)
	return rows


def _wo_accessory_popup_rows(wo, lot_doc, ipd, piece_rows, entered_pieces=None):
	wo_accessory_keys = {
		(row.item_variant, _canonical_json(row.get("set_combination")))
		for row in (wo.deliverables or [])
		if not is_panel(row, ipd)
	}
	if not wo_accessory_keys:
		return []
	if entered_pieces:
		calc_rows = [
			{"source_row": row["source_row"], "qty": flt(row.get("qty"))}
			for row in entered_pieces
			if row.get("source_row") and flt(row.get("qty")) > 0
		]
	else:
		calc_rows = [
			{"source_row": row["source_row"], "qty": flt(row["balance"])}
			for row in piece_rows
			if flt(row["balance"]) > 0
		]
	required_by_key = {}
	if calc_rows:
		for row in get_process_deliverables(lot_doc, ipd, wo.process_name, calc_rows):
			if is_panel(row, ipd):
				continue
			key = (row["item_variant"], _canonical_json(row.get("set_combination")))
			required_by_key[key] = required_by_key.get(key, 0.0) + flt(row.get("qty"))
	rows = []
	seen = set()
	for row in wo.deliverables or []:
		if is_panel(row, ipd):
			continue
		key = (row.item_variant, _canonical_json(row.get("set_combination")))
		if key in seen:
			continue
		seen.add(key)
		qty = required_by_key.get(key, max(0.0, flt(row.pending_quantity)))
		rows.append(
			{
				"item_variant": row.item_variant,
				"qty": qty,
				"set_combination": row.get("set_combination"),
				"uom": row.uom,
			}
		)
	return get_popup_rows(rows)


@frappe.whitelist()
def get_work_order_dc_preview(work_order, pieces=None):
	"""Popup preview for creating a DC directly from a Simple Lot Work Order."""
	check_simple_user()
	frappe.has_permission("YRP Delivery Challan", "create", throw=True)
	wo = _get_open_work_order(work_order)
	lot_doc, ipd = get_lot_and_ipd(wo.lot)
	dc_defaults = get_delivery_challan_defaults(wo.name)
	pending_by_key = _pending_deliverables_map(dc_defaults)
	has_panel_deliverables = any(is_panel(row, ipd) for row in (wo.deliverables or []))
	parsed_pieces = frappe.parse_json(pieces) if pieces else None

	if has_panel_deliverables and (wo.get("work_order_calculated_items") or []):
		from_location = wo.get("delivery_location") or ""
		from_warehouse = _get_warehouse_for_supplier(from_location) if from_location else None
		piece_rows = compute_wo_pending_pieces(
			wo, lot_doc, ipd, pending_by_key, from_warehouse=from_warehouse
		)
		accessory_rows = _wo_accessory_popup_rows(wo, lot_doc, ipd, piece_rows, parsed_pieces)
		return {
			"work_order": wo.name,
			"lot": wo.lot,
			"process": wo.process_name,
			"supplier": wo.supplier,
			"default_from_location": wo.get("delivery_location") or "",
			"primary_attribute": ipd.primary_item_attribute,
			"colour_attribute": ipd.packing_attribute,
			"mode": "pieces",
			"pieces": piece_rows,
			"accessories": accessory_rows,
			"items": [],
		}

	direct_rows = get_popup_rows(
		[
			{
				"item_variant": row.get("item_variant"),
				"qty": max(0.0, flt(row.get("pending_quantity"))),
				"set_combination": row.get("set_combination"),
				"uom": row.get("uom"),
			}
			for row in (dc_defaults.get("items") or [])
		]
	)
	return {
		"work_order": wo.name,
		"lot": wo.lot,
		"process": wo.process_name,
		"supplier": wo.supplier,
		"default_from_location": wo.get("delivery_location") or "",
		"primary_attribute": ipd.primary_item_attribute,
		"colour_attribute": ipd.packing_attribute,
		"mode": "deliverables",
		"pieces": [],
		"accessories": [],
		"items": direct_rows,
	}


def build_direct_quantities(rows):
	"""Parse `[{item_variant, set_combination, qty}]` into `{(item_variant, set_combination): qty}`."""
	quantities = {}
	for row in frappe.parse_json(rows) or []:
		qty = flt(row.get("qty"))
		if qty < 0:
			frappe.throw(_("Quantity cannot be negative."))
		key = (row.get("item_variant"), _canonical_json(row.get("set_combination")))
		quantities[key] = quantities.get(key, 0.0) + qty
	if not any(qty > 0 for qty in quantities.values()):
		frappe.throw(_("Enter a quantity greater than 0 for at least one item."))
	return quantities


@frappe.whitelist(methods=["POST"])
def create_work_order_dc(work_order, from_location, pieces=None, accessories=None, items=None):
	"""Create a draft DC for `work_order` from `from_location` using the popup quantities."""
	check_simple_user()
	frappe.has_permission("YRP Delivery Challan", "create", throw=True)
	if not from_location or not frappe.db.exists("Supplier", from_location):
		frappe.throw(_("Select a valid From Supplier."))
	wo = _get_open_work_order(work_order)
	lot_doc, ipd = get_lot_and_ipd(wo.lot)

	parsed_items = frappe.parse_json(items) if items else None
	if parsed_items:
		quantities = build_direct_quantities(parsed_items)
		secondary_quantities = get_entered_secondary_quantities(parsed_items)
	else:
		parsed_pieces = frappe.parse_json(pieces) or []
		entered_pieces = []
		for row in parsed_pieces:
			qty = flt(row.get("qty"))
			if qty < 0:
				frappe.throw(_("Quantity cannot be negative."))
			if qty > 0:
				entry = {"source_row": row.get("source_row"), "qty": qty}
				if row.get("secondary_quantities"):
					entry["secondary_quantities"] = row["secondary_quantities"]
				entered_pieces.append(entry)
		quantities = {}
		if entered_pieces:
			for row in get_process_deliverables(lot_doc, ipd, wo.process_name, entered_pieces):
				if not is_panel(row, ipd):
					continue
				key = (row["item_variant"], _canonical_json(row.get("set_combination")))
				quantities[key] = quantities.get(key, 0.0) + flt(row["qty"])
		for row in frappe.parse_json(accessories) or []:
			qty = flt(row.get("qty"))
			if qty < 0:
				frappe.throw(_("Quantity cannot be negative."))
			if qty > 0:
				key = (row.get("item_variant"), _canonical_json(row.get("set_combination")))
				quantities[key] = quantities.get(key, 0.0) + qty
		if not any(qty > 0 for qty in quantities.values()):
			frappe.throw(_("Enter a quantity greater than 0 for at least one size or accessory."))
		secondary_quantities = get_dc_secondary_quantities(
			lot_doc, ipd, wo.process_name, entered_pieces, accessories
		)

	delivery_challan = make_delivery_challan(
		wo, from_location, quantities, secondary_quantities=secondary_quantities
	)
	return {"delivery_challan": delivery_challan, "work_order": wo.name, "lot": wo.lot}


@frappe.whitelist()
def get_work_order_grn_preview(work_order, delivery_challan=None):
	"""Popup preview for creating a GRN directly from a Simple Lot Work Order, showing receivable quantities."""
	check_simple_user()
	frappe.has_permission(GRN_DOCTYPE, "create", throw=True)
	wo = _get_open_work_order(work_order)
	if wo.get(PROCESS_COST_PENDING_FIELD):
		frappe.throw(_("Update the Process Cost of Work Order {0} before creating a GRN.").format(wo.name))
	lot_doc, ipd = get_lot_and_ipd(wo.lot)
	submitted_dcs = frappe.get_all(
		"YRP Delivery Challan",
		filters={"work_order": wo.name, "docstatus": 1},
		pluck="name",
		order_by="creation desc",
	)
	chosen_dc = delivery_challan if delivery_challan is not None else (submitted_dcs[0] if len(submitted_dcs) == 1 else "")
	defaults = get_goods_received_note_defaults(wo.name, chosen_dc or None)
	receivables = [
		{
			"item_variant": row["item_variant"],
			"item": frappe.get_cached_value("Item", row["item_variant"], "variant_of") or row["item_variant"],
			"attributes": get_variant_attr_details(row["item_variant"]),
			"set_combination": _canonical_json(row.get("set_combination")),
			"required_qty": max(0.0, flt(row.get("pending_quantity"), 3)),
			"uom": row.get("uom") or "",
			"secondary_uoms": get_managed_secondary_rule(row["item_variant"]),
		}
		for row in (defaults.get("items") or [])
	]
	return {
		"work_order": wo.name,
		"lot": wo.lot,
		"process": wo.process_name,
		"supplier": wo.supplier,
		"delivery_location": defaults.get("delivery_location") or wo.get("delivery_location") or "",
		"delivery_challan": chosen_dc or "",
		"requires_delivery_challan": bool(wo.get("is_rework")),
		"submitted_dcs": submitted_dcs,
		"primary_attribute": ipd.primary_item_attribute,
		"colour_attribute": ipd.packing_attribute,
		"receivables": receivables,
	}


@frappe.whitelist(methods=["POST"])
def create_work_order_grn(work_order, delivery_location, receivables, delivery_challan=None):
	"""Create a draft GRN for `work_order` receiving the entered receivable quantities at `delivery_location`."""
	from essdee_yrp.fabric_store.documents.goods_received_note import save_goods_received_note

	check_simple_user()
	frappe.has_permission(GRN_DOCTYPE, "create", throw=True)
	wo = _get_open_work_order(work_order)
	if wo.get(PROCESS_COST_PENDING_FIELD):
		frappe.throw(_("Update the Process Cost of Work Order {0} before creating a GRN.").format(wo.name))
	if not delivery_location or not frappe.db.exists("Supplier", delivery_location):
		frappe.throw(_("Select a valid Delivery Location."))
	if wo.get("is_rework") and not delivery_challan:
		frappe.throw(_("Select a submitted Delivery Challan for this rework Work Order."))

	entered = build_direct_quantities(receivables)
	secondary_map = get_entered_secondary_quantities(receivables)
	defaults = get_goods_received_note_defaults(wo.name, delivery_challan or None)
	rows = defaults.get("items") or []
	unmatched = dict(entered)
	for row in rows:
		key = (row.get("item_variant"), _canonical_json(row.get("set_combination")))
		qty = unmatched.pop(key, 0.0)
		row["quantity"] = qty
		if qty > 0 and key in secondary_map:
			apply_managed_secondary_to_row(row, secondary_map[key], row.get("item_variant"))
	if any(unmatched.values()):
		frappe.throw(_("The Work Order's receivables changed. Close the popup and open it again."))

	location = get_single_location_options(supplier=delivery_location)
	to_warehouse = location.get("warehouse") or defaults.get("to_warehouse")
	delivery_address = location.get("address") or defaults.get("delivery_address")
	values = {
		"against": "YRP Work Order",
		"against_id": wo.name,
		"delivery_challan": delivery_challan or "",
		"delivery_location": delivery_location,
		"to_warehouse": to_warehouse,
		"delivery_address": delivery_address,
		"delivery_date": nowdate(),
		"item_details": group_items_for_ui(rows, GRN_DOCTYPE),
	}
	result = save_goods_received_note(values, submit=False)
	return {"goods_received_note": result["record"]["name"], "work_order": wo.name, "lot": wo.lot}
