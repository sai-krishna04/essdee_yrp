import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, nowdate
from yrp.utils import get_variant_attr_details

from essdee_yrp.bulk_work_order import new_work_order
from essdee_yrp.cutting.compacting.add_lot import get_popup_rows, make_delivery_challan
from essdee_yrp.cutting.simple.add_lot import ensure_process_cost
from essdee_yrp.cutting.simple.config import check_simple_user
from essdee_yrp.garment_work_order import (
	_stitching_cloth_accessory_deliverables,
	_validated_demands,
	calculate_garment_process_rows,
	calculate_garment_work_order,
)
from essdee_yrp.item_matrix import _canonical_json


@frappe.whitelist()
def get_process_preview(lot, process=None, pieces=None):
	"""The cut pieces not yet given to `process` (Stitching by default) and the accessories `pieces` (all of them by default) need."""
	check_simple_user()
	lot_doc, ipd = get_lot_and_ipd(lot)
	process = get_valid_process(process or ipd.stiching_process)
	balance = get_uncommitted_cut_quantities(lot_doc, process)
	if not balance:
		frappe.throw(_("Lot {0} has no cut pieces left for a {1} Work Order.").format(lot, process))
	rows = get_entered_pieces(pieces, balance) if pieces else balance
	return {
		"process": process,
		"primary_attribute": ipd.primary_item_attribute,
		"colour_attribute": ipd.packing_attribute,
		"pieces": [get_piece_row(lot_doc, row) for row in balance],
		"accessories": get_popup_rows(
			[row for row in get_process_deliverables(lot_doc, ipd, process, rows) if not is_panel(row, ipd)]
		),
	}


@frappe.whitelist(methods=["POST"])
def create_process_work_order(
	lot, process, from_location, supplier, rate, expected_delivery_date, pieces, make_dc=0, accessories=None
):
	"""Submit a Work Order of `process` for the entered `pieces` with its Process Cost at `rate`; with `make_dc`, also a DC of their panels and the entered `accessories`."""
	check_simple_user()
	process = get_valid_process(process)
	if flt(rate) <= 0:
		frappe.throw(_("Enter a Rate greater than 0."))
	if not expected_delivery_date or getdate(expected_delivery_date) < getdate(nowdate()):
		frappe.throw(_("Expected Delivery Date cannot be before today."))
	for location in (from_location, supplier):
		if not location or not frappe.db.exists("Supplier", location):
			frappe.throw(_("Select a valid supplier."))
	lot_doc, ipd = get_lot_and_ipd(lot)
	frappe.db.get_value("SD YRP Lot", lot, "name", for_update=True)
	rows = get_entered_pieces(pieces, get_uncommitted_cut_quantities(lot_doc, process))
	work_order = make_process_work_order(
		lot_doc, process, from_location, supplier, expected_delivery_date, rate, rows
	)
	delivery_challan = None
	if cint(make_dc):
		quantities = get_dc_quantities(work_order, ipd, accessories)
		delivery_challan = make_delivery_challan(work_order, from_location, quantities)
	return {
		"lot": lot,
		"work_order": work_order.name,
		"delivery_challan": delivery_challan,
		"process_cost": work_order.process_cost,
	}


def get_valid_process(process):
	if not process or not frappe.db.exists("YRP Process", process):
		frappe.throw(_("Select a valid Process."))
	return process


def get_piece_row(lot_doc, row):
	source = next(detail for detail in lot_doc.lot_order_details if detail.name == row["source_row"])
	return {
		"source_row": row["source_row"],
		"item": lot_doc.item,
		"item_variant": source.item_variant,
		"attributes": get_variant_attr_details(source.item_variant),
		"balance": flt(row["qty"], 3),
	}


def get_entered_pieces(pieces, balance):
	"""Calculate rows of the entered pieces; each within its balance, at least one above 0."""
	available = {row["source_row"]: row["qty"] for row in balance}
	rows = []
	for row in frappe.parse_json(pieces) or []:
		qty = flt(row.get("qty"))
		if qty < 0:
			frappe.throw(_("Quantity cannot be negative."))
		if row.get("source_row") not in available:
			frappe.throw(_("The lot's cut pieces changed. Close the popup and open it again."))
		if qty > available[row["source_row"]] + 0.0005:
			frappe.throw(
				_("Quantity {0} is more than the balance {1}.").format(qty, available[row["source_row"]])
			)
		if qty > 0:
			rows.append({"source_row": row["source_row"], "qty": qty})
	if not rows:
		frappe.throw(_("Enter a quantity greater than 0 for at least one size."))
	return rows


def get_process_deliverables(lot_doc, ipd, process, rows):
	demands = _validated_demands(lot_doc, ipd, rows)
	deliverables, _receivables = calculate_garment_process_rows(ipd, lot_doc, process, demands)
	if process == ipd.stiching_process:
		deliverables += _stitching_cloth_accessory_deliverables(ipd, demands)
	return deliverables


def is_panel(row, ipd):
	variant = row.get("item_variant")
	return (frappe.get_cached_value("Item", variant, "variant_of") or variant) == ipd.item


def get_dc_quantities(work_order, ipd, accessories):
	"""DC quantities: every panel the Work Order delivers in full, accessories as entered."""
	entered = {
		(row.get("item_variant"), _canonical_json(row.get("set_combination"))): flt(row.get("qty"))
		for row in frappe.parse_json(accessories) or []
	}
	quantities = {}
	for row in work_order.deliverables:
		key = (row.item_variant, _canonical_json(row.get("set_combination")))
		if is_panel(row, ipd):
			quantities[key] = quantities.get(key, 0) + flt(row.qty)
		elif key in entered:
			qty = entered.pop(key)
			if qty < 0:
				frappe.throw(_("Quantity cannot be negative."))
			quantities[key] = qty
	return quantities


def get_lot_and_ipd(lot):
	if not lot or not frappe.db.exists("SD YRP Lot", lot):
		frappe.throw(_("Lot {0} does not exist.").format(lot))
	lot_doc = frappe.get_doc("SD YRP Lot", lot)
	return lot_doc, frappe.get_cached_doc("YRP Item Production Detail", lot_doc.production_detail)


def get_uncommitted_cut_quantities(lot_doc, process):
	"""Lot rows' cut quantity less what the lot's Work Orders of `process` already take, as calculate rows."""
	taken = get_process_taken(lot_doc.name, process)
	rows = []
	for row in lot_doc.lot_order_details:
		key = (row.item_variant, _canonical_json(row.set_combination or "{}"))
		used = min(flt(row.cut_qty), taken.get(key, 0))
		taken[key] = taken.get(key, 0) - used
		qty = flt(row.cut_qty) - used
		if qty > 0:
			rows.append({"source_row": row.name, "qty": qty})
	return rows


def get_process_taken(lot, process):
	"""{(item_variant, set_combination): pieces} the lot's draft and submitted Work Orders of `process` take."""
	work_orders = frappe.get_all(
		"YRP Work Order",
		filters={"lot": lot, "process_name": process, "docstatus": ["<", 2], "is_rework": 0},
		pluck="name",
	)
	taken = {}
	for row in frappe.get_all(
		"YRP Work Order Calculated Item",
		filters={"parent": ["in", work_orders or [""]], "parenttype": "YRP Work Order"},
		fields=["item_variant", "set_combination", "quantity"],
	):
		key = (row.item_variant, _canonical_json(row.set_combination or "{}"))
		taken[key] = taken.get(key, 0) + flt(row.quantity)
	return taken


def make_process_work_order(lot_doc, process, from_location, supplier, expected_delivery_date, rate, rows):
	"""The `process` Work Order; its pieces come back to `from_location`."""
	header = frappe._dict(
		process_name=process,
		supplier=supplier,
		source_location=from_location,
		wo_date=nowdate(),
		planned_start_date=nowdate(),
		planned_end_date=expected_delivery_date,
		expected_delivery_date=expected_delivery_date,
	)
	row = frappe._dict(lot=lot_doc.name, item=lot_doc.item, production_detail=lot_doc.production_detail)
	work_order = new_work_order(header, row)
	ensure_process_cost(work_order, flt(rate))
	work_order.insert()
	calculate_garment_work_order(work_order.name, rows)
	work_order = frappe.get_doc("YRP Work Order", work_order.name)
	work_order.submit()
	return work_order


def get_lot_simple_work_orders(lot):
	"""Every draft and submitted Work Order of the lot, newest first."""
	return frappe.get_all(
		"YRP Work Order",
		filters={"lot": lot, "docstatus": ["<", 2]},
		fields=[
			"name",
			"process_name",
			"supplier",
			"wo_date",
			"expected_delivery_date",
			"planned_quantity",
			"open_status",
			"docstatus",
		],
		order_by="creation desc",
	)
