import frappe
from frappe import _
from frappe.utils import cint, flt
from yrp.attribute_links import value as attribute_value

from essdee_yrp.cutting.simple.secondary_uom import (
	format_secondary_entries,
	get_managed_secondary_rule,
	sum_secondary_entries,
)
from essdee_yrp.essdee_yrp.doctype.sd_yrp_cutting_laysheet.sd_yrp_cutting_laysheet import (
	get_panel_input_fields,
)

QTY_TOLERANCE = 0.000001
LAYSHEET_FIELDS = [
	"name",
	"posting_date",
	"lay_no",
	"cutter",
	"status",
	"goods_received_note",
	"calculated_parts",
	"total_used_weight",
	"cutting_plan",
	"cutting_marker",
]


def get_entries(lot):
	laysheets = frappe.get_all(
		"SD YRP Cutting LaySheet",
		filters={"lot": lot, "is_simple_cutting": 1},
		fields=LAYSHEET_FIELDS,
		order_by="lay_no desc",
	)
	work_orders = {}
	return [get_entry_row(row, work_orders) for row in laysheets]


def get_entry_row(laysheet, work_orders):
	work_order = frappe.db.get_value("SD YRP Cutting Plan", laysheet.cutting_plan, "work_order")
	if work_order not in work_orders:
		work_orders[work_order] = frappe.get_doc("YRP Work Order", work_order)
	items = frappe.get_all(
		"SD YRP Cutting LaySheet Manual Item",
		filters={"parent": laysheet.name, "multiplier": [">", 0]},
		fields=["size", "colour", "major_colour", "quantity"],
		order_by="idx",
	)
	sizes = [{"size": attribute_value(row.size), "qty": flt(row.quantity)} for row in items]
	block = get_cancel_block(laysheet, work_orders[work_order])
	fabric_secondary_display = get_entry_fabric_secondary_display(laysheet, work_orders[work_order])
	return {
		"laysheet": laysheet.name,
		"posting_date": laysheet.posting_date,
		"lay_no": laysheet.lay_no,
		"work_order": work_order,
		"cutter": laysheet.cutter,
		"colour": attribute_value(items[0].colour) if items else None,
		"major_colour": items[0].major_colour if items else None,
		"sizes": sizes,
		"total_qty": sum(row["qty"] for row in sizes),
		"panels": [panel.strip() for panel in (laysheet.calculated_parts or "").split(",") if panel.strip()],
		"fabric_kg": flt(laysheet.total_used_weight, 3),
		"fabric_secondary_display": fabric_secondary_display,
		"grn": laysheet.goods_received_note,
		"status": laysheet.status,
		"can_cancel": not block,
		"cancel_block": block,
	}


def get_entry_fabric_secondary_display(laysheet, work_order):
	"""Formatted Manage Stock secondary qty (e.g. '2 Roll') from the laysheet's cloth rows, else ''."""
	if not laysheet.get("name") or not flt(laysheet.get("total_used_weight")):
		return ""
	cloth_rows = frappe.get_all(
		"SD YRP Cutting LaySheet Cloth Detail",
		filters={"parent": laysheet.name, "parenttype": "SD YRP Cutting LaySheet"},
		fields=["cloth_type", "colour", "dia", "no_of_rolls"],
	)
	if not any(flt(row.get("no_of_rolls")) > 0 for row in cloth_rows):
		return ""
	from essdee_yrp.cutting.simple.lot_workspace import get_fabric_options

	by_key = {
		(row["cloth_type"], row["colour"], row["dia"]): row["item_variant"]
		for row in get_fabric_options(work_order)
	}
	entries = []
	for row in cloth_rows:
		rolls = flt(row.get("no_of_rolls"), 3)
		if rolls <= 0:
			continue
		variant = by_key.get((row.get("cloth_type"), row.get("colour"), row.get("dia")))
		rule = get_managed_secondary_rule(variant)
		if rule:
			entries.append([{"uom": rule["primary"], "qty": rolls}])
	return format_secondary_entries(sum_secondary_entries(entries))


def get_cancel_block(laysheet, work_order):
	"""Why an entry cannot be cancelled, or None when it can."""
	if laysheet.status != "Label Printed":
		return _("Only a Label Printed entry can be cancelled.")
	if work_order.open_status != "Open":
		return _("Work Order {0} is {1}.").format(work_order.name, work_order.open_status)
	return get_moved_panel(laysheet.goods_received_note)


def get_moved_panel(grn):
	"""Name the first cut panel of the entry GRN that no longer sits in full at the unit."""
	from yrp.stock.utils import get_stock_balance

	if not grn:
		return None
	warehouse = frappe.db.get_value("YRP Goods Received Note", grn, "to_warehouse")
	rows = frappe.get_all(
		"YRP Goods Received Note Item",
		filters={"parent": grn, "parenttype": "YRP Goods Received Note"},
		fields=["item_variant", "stock_qty", "lot", "received_type"],
	)
	for row in rows:
		balance = get_stock_balance(row.item_variant, warehouse, lot=row.lot, received_type=row.received_type)
		if flt(balance) + QTY_TOLERANCE < flt(row.stock_qty):
			return _("{0} has moved: only {1} of {2} are at {3}.").format(
				row.item_variant, flt(balance), flt(row.stock_qty), warehouse
			)
	return None


def get_colour_choices(work_order, panels, colour):
	"""Major and set colour choice for a lay of these panels, as Desk laysheets offer it."""
	ipd = frappe.get_cached_doc("YRP Item Production Detail", work_order.production_detail)
	inputs = get_panel_input_fields(ipd, panels, colour, get_lot_colours(work_order.lot, ipd))["input_fields"]
	return {
		"major_colour": get_choice(inputs, "major_colour"),
		"set_colour": get_choice(inputs, "set_colour"),
	}


def get_choice(inputs, fieldname):
	field = next((row for row in inputs if row["fieldname"] == fieldname), None)
	if not field:
		return None
	if field["fieldtype"] == "Select":
		return {"options": sorted(field.get("options") or [])}
	return {"fixed": field.get("default")}


def get_lot_colours(lot, ipd):
	from yrp.utils import get_variant_attr_details

	variants = frappe.get_all("SD YRP Lot Order Detail", filters={"parent": lot}, pluck="item_variant")
	colours = {get_variant_attr_details(variant).get(ipd.packing_attribute) for variant in variants}
	return sorted(colour for colour in colours if colour)


def resolve_choice(choice, value, label):
	"""The fixed value, or the user's pick checked against the offered options."""
	if not choice:
		return None
	if "fixed" in choice:
		return choice["fixed"]
	if not value:
		frappe.throw(_("Select the {0}.").format(label))
	if value not in choice["options"]:
		frappe.throw(_("{0} {1} is not available for this entry.").format(label, value))
	return value


def whole_quantity(value, size):
	number = flt(value)
	if number <= 0 or number != cint(number):
		frappe.throw(_("Size {0}: quantity must be a whole number above zero.").format(size))
	return cint(number)
