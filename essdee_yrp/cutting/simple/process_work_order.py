from math import floor

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, nowdate
from yrp.stock.dimensions import get_dimension_fieldnames
from yrp.utils import get_variant_attr_details
from yrp.yrp.doctype.yrp_delivery_challan.yrp_delivery_challan import _get_warehouse_for_supplier

from essdee_yrp.bulk_work_order import new_work_order
from essdee_yrp.cutting.compacting.add_lot import (
	get_entered_secondary_quantities,
	get_popup_rows,
	make_delivery_challan,
)
from essdee_yrp.cutting.simple.add_lot import ensure_process_cost
from essdee_yrp.cutting.simple.config import SIMPLE_CUTTING_WO_FIELD, check_simple_user
from essdee_yrp.cutting.simple.secondary_uom import (
	extract_managed_secondary_entries,
	get_bucket_secondary_balances,
	get_managed_secondary_rule,
)
from essdee_yrp.garment_work_order import (
	_stitching_cloth_accessory_deliverables,
	_validated_demands,
	calculate_garment_process_rows,
	calculate_garment_work_order,
)
from essdee_yrp.item_matrix import _canonical_json


@frappe.whitelist()
def get_process_preview(lot, process=None, pieces=None, from_location=None):
	"""Available pieces at `from_location` (or uncommitted cut pieces when no location is picked yet) and the accessories `pieces` need."""
	check_simple_user()
	lot_doc, ipd = get_lot_and_ipd(lot)
	process = get_valid_process(process or ipd.stiching_process)
	if from_location:
		if not frappe.db.exists("Supplier", from_location):
			frappe.throw(_("Select a valid supplier."))
		balance = get_location_available_pieces(lot_doc, ipd, process, from_location)
		if not balance:
			frappe.throw(
				_("Lot {0} has no available stock at {1} for a {2} Work Order.").format(
					lot, from_location, process
				)
			)
	else:
		balance = get_uncommitted_cut_quantities(lot_doc, process)
		if not balance:
			frappe.throw(_("Lot {0} has no cut pieces left for a {1} Work Order.").format(lot, process))
	rows = get_entered_pieces(pieces, balance) if pieces else balance
	return {
		"process": process,
		"primary_attribute": ipd.primary_item_attribute,
		"colour_attribute": ipd.packing_attribute,
		"pieces": [get_piece_row(lot_doc, ipd, process, row) for row in balance],
		"accessories": get_popup_rows(
			[row for row in get_process_deliverables(lot_doc, ipd, process, rows) if not is_panel(row, ipd)]
		),
	}


@frappe.whitelist(methods=["POST"])
def create_process_work_order(
	lot, process, from_location, supplier, rate, expected_delivery_date, pieces, make_dc=0, accessories=None
):
	"""Submit a Work Order of `process` for the full available qty at `from_location` with its Process Cost at `rate`; with `make_dc`, create a draft DC for the entered `pieces`' panels and `accessories`."""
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
	available = get_location_available_pieces(lot_doc, ipd, process, from_location)
	if not available:
		frappe.throw(
			_("Lot {0} has no available stock at {1} for a {2} Work Order.").format(
				lot, from_location, process
			)
		)
	entered_rows = get_entered_pieces(pieces, available)
	selected_sources = {row["source_row"] for row in entered_rows}
	work_order_rows = [row for row in available if row["source_row"] in selected_sources]
	work_order = make_process_work_order(
		lot_doc, process, from_location, supplier, expected_delivery_date, rate, work_order_rows
	)
	delivery_challan = None
	if cint(make_dc):
		quantities = get_dc_quantities(work_order, lot_doc, ipd, process, entered_rows, accessories)
		secondary_quantities = get_dc_secondary_quantities(
			lot_doc, ipd, process, entered_rows, accessories
		)
		delivery_challan = make_delivery_challan(
			work_order, from_location, quantities, secondary_quantities=secondary_quantities
		)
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


def get_panel_secondary_info(garment_inputs, lot, warehouse=None, received_type=None):
	"""Return `(secondary_uoms_rule, secondary_balances)` for a garment row's panel deliverables."""
	rule = None
	for row in garment_inputs or []:
		rule = get_managed_secondary_rule(row["item_variant"])
		if rule:
			break
	if not rule or not warehouse:
		return rule, []
	panel_maps = []
	for row in garment_inputs or []:
		entries = get_bucket_secondary_balances(
			row["item_variant"], warehouse, lot=lot, received_type=received_type
		)
		panel_maps.append({entry["uom"]: flt(entry["qty"], 3) for entry in entries})
	balances = []
	for uom in rule["mandatory"]:
		available = min((panel.get(uom, 0.0) for panel in panel_maps), default=0.0)
		if available > 0:
			balances.append({"uom": uom, "qty": flt(available, 3)})
	return rule, balances


def get_piece_row(lot_doc, ipd, process, row):
	source = next(detail for detail in lot_doc.lot_order_details if detail.name == row["source_row"])
	rule = row.get("secondary_uoms")
	balances = row.get("secondary_balances") or []
	if rule is None and "secondary_uoms" not in row:
		deliverables = get_process_deliverables(lot_doc, ipd, process, [{"source_row": source.name, "qty": 1}])
		garment_inputs = [d for d in deliverables if is_panel(d, ipd) and flt(d.get("qty")) > 0]
		rule, _ = get_panel_secondary_info(garment_inputs, lot_doc.name)
	return {
		"source_row": row["source_row"],
		"item": lot_doc.item,
		"item_variant": source.item_variant,
		"attributes": get_variant_attr_details(source.item_variant),
		"balance": flt(row["qty"], 3),
		"secondary_uoms": rule,
		"secondary_balances": balances,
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
			entry = {"source_row": row["source_row"], "qty": qty}
			if row.get("secondary_quantities"):
				entry["secondary_quantities"] = row["secondary_quantities"]
			rows.append(entry)
	if not rows:
		frappe.throw(_("Enter a quantity greater than 0 for at least one size."))
	return rows


def get_dc_secondary_quantities(lot_doc, ipd, process, entered_rows, accessories=None):
	"""Map entered Manage Stock secondary quantities from both piece rows and accessory rows onto DC keys."""
	secondary = get_entered_secondary_quantities(accessories)
	for row in entered_rows or []:
		sec = row.get("secondary_quantities")
		if not sec or not row.get("source_row"):
			continue
		deliverables = get_process_deliverables(lot_doc, ipd, process, [{"source_row": row["source_row"], "qty": 1}])
		for panel in deliverables:
			if not is_panel(panel, ipd):
				continue
			cleaned = extract_managed_secondary_entries(sec, panel["item_variant"])
			if not cleaned:
				continue
			key = (panel["item_variant"], _canonical_json(panel.get("set_combination")))
			existing = secondary.get(key) or []
			by_uom = {entry["uom"]: flt(entry["qty"], 3) for entry in existing}
			for entry in cleaned:
				by_uom[entry["uom"]] = flt(by_uom.get(entry["uom"], 0.0) + flt(entry["qty"]), 3)
			secondary[key] = [{"uom": uom, "qty": qty} for uom, qty in by_uom.items() if qty > 0]
	return secondary


def get_process_deliverables(lot_doc, ipd, process, rows):
	demands = _validated_demands(lot_doc, ipd, rows)
	deliverables, _receivables = calculate_garment_process_rows(ipd, lot_doc, process, demands)
	if process == ipd.stiching_process:
		deliverables += _stitching_cloth_accessory_deliverables(ipd, demands)
	return deliverables


def is_panel(row, ipd):
	variant = row.get("item_variant")
	return (frappe.get_cached_value("Item", variant, "variant_of") or variant) == ipd.item


def get_location_stock(lot, from_location):
	"""Positive stock per item variant of `lot` at `from_location`'s active warehouse (default received type when set)."""
	warehouse = _get_warehouse_for_supplier(from_location)
	if not warehouse:
		frappe.throw(_("No active Warehouse found for supplier {0}.").format(from_location))
	conditions = ["lot = %(lot)s", "warehouse = %(warehouse)s", "is_cancelled = 0"]
	params = {"lot": lot, "warehouse": warehouse}
	if "received_type" in get_dimension_fieldnames():
		default_rt = frappe.db.get_single_value("YRP Stock Settings", "default_received_type")
		if default_rt:
			conditions.append("received_type = %(received_type)s")
			params["received_type"] = default_rt
	rows = frappe.db.sql(
		f"""
		SELECT item, SUM(qty) AS qty
		FROM `tabYRP Stock Ledger Entry`
		WHERE {' AND '.join(conditions)}
		GROUP BY item
		HAVING ROUND(SUM(qty), 6) > 0
		""",
		params,
		as_dict=True,
	)
	return {row.item: flt(row.qty) for row in rows}


def get_location_available_pieces(lot_doc, ipd, process, from_location):
	"""Complete piece quantities (and managed secondary balances) available in `from_location` for `process`, as calculate rows."""
	stock = get_location_stock(lot_doc.name, from_location)
	if not stock:
		return []
	warehouse = _get_warehouse_for_supplier(from_location)
	default_rt = (
		frappe.db.get_single_value("YRP Stock Settings", "default_received_type")
		if "received_type" in get_dimension_fieldnames()
		else None
	)
	rows = []
	for detail in lot_doc.lot_order_details:
		deliverables = get_process_deliverables(lot_doc, ipd, process, [{"source_row": detail.name, "qty": 1}])
		garment_inputs = [row for row in deliverables if is_panel(row, ipd) and flt(row.get("qty")) > 0]
		if not garment_inputs:
			continue
		available_qty = min(
			floor((flt(stock.get(row["item_variant"], 0)) + 1e-6) / flt(row["qty"]))
			for row in garment_inputs
		)
		if available_qty > 0:
			rule, secondary_balances = get_panel_secondary_info(
				garment_inputs, lot_doc.name, warehouse=warehouse, received_type=default_rt
			)
			rows.append(
				{
					"source_row": detail.name,
					"qty": flt(available_qty),
					"secondary_uoms": rule,
					"secondary_balances": secondary_balances,
				}
			)
	return rows


def get_dc_quantities(work_order, lot_doc, ipd, process, entered_rows, accessories):
	"""DC quantities: panels for `entered_rows` (within the Work Order's deliverables), accessories as entered."""
	entered_panels = {}
	for row in get_process_deliverables(lot_doc, ipd, process, entered_rows):
		if not is_panel(row, ipd):
			continue
		key = (row["item_variant"], _canonical_json(row.get("set_combination")))
		entered_panels[key] = entered_panels.get(key, 0) + flt(row["qty"])
	entered_accessories = {
		(row.get("item_variant"), _canonical_json(row.get("set_combination"))): flt(row.get("qty"))
		for row in frappe.parse_json(accessories) or []
	}
	quantities = {}
	for row in work_order.deliverables:
		key = (row.item_variant, _canonical_json(row.get("set_combination")))
		if is_panel(row, ipd):
			quantities[key] = min(flt(row.qty), entered_panels.get(key, 0))
		elif key in entered_accessories:
			qty = entered_accessories.pop(key)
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
	if work_order.meta.has_field(SIMPLE_CUTTING_WO_FIELD):
		work_order.set(SIMPLE_CUTTING_WO_FIELD, 1)
	ensure_process_cost(work_order, flt(rate))
	work_order.insert()
	calculate_garment_work_order(work_order.name, rows)
	work_order = frappe.get_doc("YRP Work Order", work_order.name)
	work_order.submit()
	return work_order


def get_lot_simple_work_orders(lot):
	"""Every draft and submitted Work Order of the lot, newest first."""
	from essdee_yrp.overrides.work_order import PROCESS_COST_PENDING_FIELD

	rows = frappe.get_all(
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
			"is_rework",
			PROCESS_COST_PENDING_FIELD,
		],
		order_by="creation desc, name desc",
	)
	if not rows:
		return []
	dcs_by_wo = {}
	for dc in frappe.get_all(
		"YRP Delivery Challan",
		filters={"work_order": ["in", [row.name for row in rows]], "docstatus": 1},
		fields=["name", "work_order"],
		order_by="creation desc, name desc",
	):
		dcs_by_wo.setdefault(dc.work_order, []).append(dc.name)
	for row in rows:
		row["is_process_cost_pending"] = cint(row.get(PROCESS_COST_PENDING_FIELD))
		row["submitted_dcs"] = dcs_by_wo.get(row.name, [])
	return rows
