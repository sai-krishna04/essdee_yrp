import frappe
from frappe import _
from frappe.utils import cint, flt
from yrp.utils import get_variant_attr_details
from yrp.yrp.doctype.yrp_delivery_challan.yrp_delivery_challan import _get_warehouse_for_supplier
from yrp.yrp.doctype.yrp_item_production_detail.yrp_item_production_detail import get_ipd_primary_values

from essdee_yrp.cutting.simple import entries as entry_rows
from essdee_yrp.cutting.simple import summary
from essdee_yrp.cutting.simple.config import (
	SIMPLE_CUTTING_WO_FIELD,
	as_system_user,
	check_simple_user,
	get_simple_work_order,
	get_unit_location,
	get_user_simple_suppliers,
	is_cutting_work_order,
)
from essdee_yrp.cutting.simple.process_work_order import get_lot_simple_work_orders
from essdee_yrp.cutting.simple.secondary_uom import get_managed_secondary_rule
from essdee_yrp.ipd_attribute_links import major_stitching_value
from essdee_yrp.overrides.work_order import PROCESS_COST_PENDING_FIELD


def get_unit_work_orders(filters=None):
	"""Cutting Work Orders of the Simple Cutting units; submitted unless `filters` set docstatus.

	A compacting Work Order waiting for its Process Cost stays out until the unit adds its lot."""
	suppliers = get_user_simple_suppliers()
	if not suppliers:
		return []
	rows = frappe.get_all(
		"YRP Work Order",
		filters={
			"docstatus": 1,
			"supplier": ["in", suppliers],
			PROCESS_COST_PENDING_FIELD: 0,
			**(filters or {}),
		},
		fields=[
			"name",
			"lot",
			"item",
			"supplier",
			"supplier_name",
			"open_status",
			"production_detail",
			"process_name",
			"creation",
			"total_quantity",
			"docstatus",
			"no_stock_reduce",
		],
		order_by="creation desc",
	)
	return [row for row in rows if is_cutting_work_order(row)]


def get_lot_work_orders(lot):
	rows = get_unit_work_orders({"lot": lot})
	if not rows:
		frappe.throw(
			_("Lot {0} has no Simple Cutting Work Order.").format(lot), frappe.PermissionError
		)
	for row in rows:
		row.cutting_location = get_unit_location(row.supplier)
		row.warehouse = _get_warehouse_for_supplier(row.supplier)
	return rows


@frappe.whitelist()
def get_simple_lots(search=None):
	check_simple_user()
	needle = (search or "").strip().casefold()
	lots = {}
	for row in get_unit_work_orders():
		if needle and needle not in (row.lot or "").casefold() and needle not in (row.item or "").casefold():
			continue
		lots.setdefault(row.lot, []).append(row)
	order = frappe.get_all(
		"SD YRP Lot", filters={"name": ["in", list(lots)]}, order_by="creation desc, name desc", pluck="name"
	)
	return {"lots": [get_lot_card(lot, lots[lot]) for lot in order], "suppliers": get_user_units()}


def get_user_units():
	return frappe.get_all(
		"Supplier",
		filters={"name": ["in", get_user_simple_suppliers()]},
		fields=["name", "supplier_name"],
		order_by="name",
	)


def get_lot_card(lot, work_orders):
	laysheets = frappe.get_all(
		"SD YRP Cutting LaySheet",
		filters={"lot": lot, "is_simple_cutting": 1, "status": ["!=", "Cancelled"]},
		fields=["posting_date"],
		order_by="posting_date desc",
	)
	order = frappe.get_all("SD YRP Lot Order Detail", filters={"parent": lot}, fields=["quantity", "cut_qty"])
	return {
		"lot": lot,
		"item": work_orders[0].item,
		"work_orders": [row.name for row in work_orders],
		"suppliers": sorted({row.supplier for row in work_orders if row.get("supplier")}),
		"entries": len(laysheets),
		"last_entry_date": laysheets[0].posting_date if laysheets else None,
		"status": get_lot_status(lot, work_orders, len(laysheets)),
		"order_qty": sum(flt(row.quantity) for row in order),
		"cut_qty": sum(flt(row.cut_qty) for row in order),
	}


def get_lot_status(lot, work_orders, entry_count):
	"""The process of the lot's current Work Order after cutting, else its cutting progress."""
	current = get_current_process(lot, work_orders)
	if current:
		return current
	if all(row.open_status == "Close" for row in work_orders):
		return "Closed"
	return "Cutting" if entry_count else "Not Started"


def get_current_process(lot, cutting_work_orders):
	"""Process of the newest open Work Order made after the lot's cutting Work Order."""
	if not cutting_work_orders:
		return None
	return frappe.db.get_value(
		"YRP Work Order",
		{
			"lot": lot,
			"docstatus": 1,
			"open_status": "Open",
			"is_rework": 0,
			"name": ["not in", [row.name for row in cutting_work_orders]],
			"creation": [">", min(row.creation for row in cutting_work_orders)],
		},
		"process_name",
		order_by="creation desc",
	)


@frappe.whitelist()
def get_simple_work_orders(search=None):
	check_simple_user()
	needle = (search or "").strip().casefold()
	fields = (
		"name",
		"lot",
		"item",
		"process_name",
		"supplier",
		"supplier_name",
		"open_status",
		"total_quantity",
		"docstatus",
	)
	drafts = get_unit_work_orders({"docstatus": 0})
	rows = get_unit_work_orders()
	lots = {row.lot for row in rows}
	rows += get_stitching_work_orders(lots)
	rows += get_downstream_simple_work_orders(lots)
	rows += get_user_mapped_supplier_work_orders()
	by_name = {row.name: row for row in drafts + rows}
	ordered = sorted(by_name.values(), key=lambda row: (row.creation, row.name), reverse=True)
	if needle:
		ordered = [
			row
			for row in ordered
			if any(
				needle in str(row.get(field) or "").casefold()
				for field in ("name", "lot", "item", "process_name", "supplier", "supplier_name")
			)
		]
	return {
		"work_orders": [
			{**{field: row.get(field) for field in fields}, "posting_date": row.creation.date()}
			for row in ordered
		],
		"suppliers": get_user_units(),
	}


def get_stitching_work_orders(lots, filters=None):
	"""Submitted stitching Work Orders of the unit's lots; the unit sends its cut panels to them by DC."""
	if not lots:
		return []
	rows = frappe.get_all(
		"YRP Work Order",
		filters={"docstatus": 1, "lot": ["in", list(lots)], **(filters or {})},
		fields=[
			"name",
			"lot",
			"item",
			"supplier",
			"supplier_name",
			"open_status",
			"production_detail",
			"process_name",
			"creation",
			"total_quantity",
			"docstatus",
			"no_stock_reduce",
		],
		order_by="creation desc",
	)
	return [
		row
		for row in rows
		if row.process_name
		== frappe.get_cached_value("YRP Item Production Detail", row.production_detail, "stiching_process")
	]


def _simple_work_order_list_fields():
	return [
		"name",
		"lot",
		"item",
		"supplier",
		"supplier_name",
		"open_status",
		"production_detail",
		"process_name",
		"creation",
		"total_quantity",
		"docstatus",
		"no_stock_reduce",
	]


def get_downstream_simple_work_orders(lots):
	"""Draft and submitted Simple Cutting process Work Orders (e.g. Ironing, Packing) for the unit's lots."""
	if not lots or not frappe.db.has_column("YRP Work Order", SIMPLE_CUTTING_WO_FIELD):
		return []
	return frappe.get_all(
		"YRP Work Order",
		filters={
			"docstatus": ["<", 2],
			"lot": ["in", list(lots)],
			SIMPLE_CUTTING_WO_FIELD: 1,
			PROCESS_COST_PENDING_FIELD: 0,
		},
		fields=_simple_work_order_list_fields(),
		order_by="creation desc",
	)


def get_user_mapped_supplier_work_orders(user=None):
	"""Draft and submitted Work Orders assigned to suppliers mapped to this user in Supplier Users."""
	if not frappe.db.exists("DocType", "SD YRP Supplier User"):
		return []
	suppliers = frappe.get_all(
		"SD YRP Supplier User",
		filters={"user": user or frappe.session.user, "parenttype": "Supplier"},
		pluck="parent",
		distinct=True,
	)
	if not suppliers:
		return []
	return frappe.get_all(
		"YRP Work Order",
		filters={
			"docstatus": ["<", 2],
			"supplier": ["in", suppliers],
			PROCESS_COST_PENDING_FIELD: 0,
		},
		fields=_simple_work_order_list_fields(),
		order_by="creation desc",
	)


@frappe.whitelist()
def get_simple_lot(lot):
	check_simple_user()
	work_orders = get_lot_work_orders(lot)
	with as_system_user():
		return build_lot(lot, work_orders)


def build_lot(lot, work_orders):
	from essdee_yrp.cutter_filter import get_cutters_for_unit

	lot_doc = frappe.get_doc("SD YRP Lot", lot)
	ipd = frappe.get_cached_doc("YRP Item Production Detail", lot_doc.production_detail)
	sizes = get_ipd_primary_values(ipd.name)
	order = get_order_grid(lot_doc, ipd, sizes)
	entries = entry_rows.get_entries(lot)
	cutters_by_work_order = {
		row.name: get_cutters_for_unit(
			cutting_location=row.get("cutting_location"),
			supplier=row.get("supplier"),
			with_details=True,
		)
		for row in work_orders
	}
	default_cutters = (
		[rec["name"] for rec in cutters_by_work_order[work_orders[0].name]]
		if work_orders
		else get_cutters_for_unit()
	)
	return {
		"lot": lot,
		"item": lot_doc.item,
		"production_detail": ipd.name,
		"status": get_lot_status(
			lot, work_orders, len([row for row in entries if row["status"] != "Cancelled"])
		),
		"is_set_item": cint(ipd.is_set_item),
		"work_orders": [get_work_order_row(row) for row in work_orders],
		"sizes": sizes,
		"colours": [row["colour"] for row in order["rows"]],
		"cutters": default_cutters,
		"cutters_by_work_order": cutters_by_work_order,
		"order": order,
		"panels": get_panels(ipd),
		"piece_secondary_uoms": {row.name: get_piece_secondary_rule(row) for row in work_orders},
		"fabric_options": {row.name: get_fabric_options(row) for row in work_orders},
		"entries": entries,
		"summary": summary.get_summary(lot, work_orders, ipd),
		"lot_transfers": summary.get_lot_transfers(lot),
		"transfer_rows": summary.get_transfer_rows(lot, work_orders),
		"close": {row.name: summary.get_close_rows(lot, row) for row in work_orders},
		"permissions": {**get_permissions(work_orders), "can_create_work_order": bool(ipd.stiching_process)},
		"simple_work_orders": get_lot_simple_work_orders(lot),
	}


def get_work_order_row(row):
	fields = ("name", "supplier", "supplier_name", "cutting_location", "open_status", "warehouse", "no_stock_reduce")
	return {
		**{field: row.get(field) for field in fields},
		"no_stock_reduce": cint(row.get("no_stock_reduce")),
		"has_fabric_delivered": has_fabric_delivered(row),
	}


def has_fabric_delivered(work_order):
	"""True once a submitted Delivery Challan sent any fabric deliverable of the Work Order."""
	delivered = summary.get_delivered(work_order.name)
	return any(flt(delivered.get(row["item_variant"])) > 0 for row in get_fabric_options(work_order))


def get_permissions(work_orders):
	is_open = any(row.open_status == "Open" for row in work_orders)
	return {"can_entry": is_open, "can_close": is_open, "can_transfer": True}


def get_order_grid(lot_doc, ipd, sizes):
	rows = {}
	for detail in lot_doc.lot_order_details:
		attributes = get_variant_attr_details(detail.item_variant)
		colour = attributes.get(ipd.packing_attribute)
		size = attributes.get(ipd.primary_item_attribute)
		row = rows.setdefault(colour, {"colour": colour, "values": {}, "total": 0, "cut_total": 0})
		cell = row["values"].setdefault(size, {"qty": 0, "cut_qty": 0})
		cell["qty"] += flt(detail.quantity)
		cell["cut_qty"] += flt(detail.cut_qty)
		row["total"] += flt(detail.quantity)
		row["cut_total"] += flt(detail.cut_qty)
	totals = {size: {"qty": 0, "cut_qty": 0} for size in sizes}
	for row in rows.values():
		for size, cell in row["values"].items():
			totals.setdefault(size, {"qty": 0, "cut_qty": 0})
			totals[size]["qty"] += cell["qty"]
			totals[size]["cut_qty"] += cell["cut_qty"]
	return {"rows": list(rows.values()), "totals": totals}


def get_panels(ipd):
	from yrp.attribute_links import value as attribute_value

	major = major_stitching_value(ipd)
	panels = []
	for row in ipd.stiching_item_details:
		panel = attribute_value(row.stiching_attribute_value)
		panels.append({"panel": panel, "quantity": flt(row.quantity) or 1, "is_major": cint(panel == major)})
	return panels


def get_piece_secondary_rule(work_order):
	"""Manage Stock Secondary UOM rule of a cutting Work Order's cut-panel outputs, if any."""
	variants = frappe.get_all(
		"YRP Work Order Receivables",
		filters={"parent": work_order.name, "parenttype": "YRP Work Order"},
		pluck="item_variant",
		limit=10,
	)
	for variant in variants:
		rule = get_managed_secondary_rule(variant)
		if rule:
			return rule
	return None


def get_fabric_options(work_order):
	"""Cloth type, colour and dia of each fabric deliverable of a Work Order."""
	ipd = frappe.get_cached_doc("YRP Item Production Detail", work_order.production_detail)
	from essdee_yrp.essdee_yrp.doctype.sd_yrp_ipd_settings.sd_yrp_ipd_settings import get_dia_attribute

	cloth_types = {row.cloth.lower(): row.name1 for row in ipd.cloth_detail if row.cloth}
	dia_attribute = get_dia_attribute()
	options = {}
	for row in frappe.get_all(
		"YRP Work Order Deliverables",
		filters={"parent": work_order.name, "parenttype": "YRP Work Order"},
		fields=["item_variant"],
	):
		parent = (frappe.get_cached_value("Item", row.item_variant, "variant_of") or "").lower()
		if parent not in cloth_types:
			continue
		attributes = get_variant_attr_details(row.item_variant)
		options[row.item_variant] = {
			"cloth_type": cloth_types[parent],
			"colour": attributes.get(ipd.packing_attribute),
			"dia": attributes.get(dia_attribute),
			"item_variant": row.item_variant,
			"secondary_uoms": get_managed_secondary_rule(row.item_variant),
		}
	return list(options.values())


@frappe.whitelist()
def get_entry_fields(lot, work_order, panels, colour):
	check_simple_user()
	wo = get_simple_work_order(lot, work_order)
	with as_system_user():
		return entry_rows.get_colour_choices(wo, frappe.parse_json(panels), colour)


def get_lot_stock(lot, warehouse):
	"""Non-zero stock of a lot at one warehouse, per item and stock dimension."""
	from yrp.stock.dimensions import get_dimension_fieldnames

	dimensions = [field for field in get_dimension_fieldnames() if field != "lot"]
	group = ", ".join(["item", *[f"`{field}`" for field in dimensions]])
	rows = frappe.db.sql(
		f"""
		SELECT {group}, SUM(qty) AS qty, MAX(uom) AS uom
		FROM `tabYRP Stock Ledger Entry`
		WHERE lot = %(lot)s AND warehouse = %(warehouse)s AND is_cancelled = 0
		GROUP BY {group}
		HAVING ROUND(SUM(qty), 6) != 0
		""",
		{"lot": lot, "warehouse": warehouse},
		as_dict=True,
	)
	for row in rows:
		row.update({"lot": lot, "warehouse": warehouse, "qty": flt(row.qty, 6)})
	return rows
