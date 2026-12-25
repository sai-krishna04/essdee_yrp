import frappe
from frappe import _
from frappe.utils import flt, nowdate
from yrp.utils import get_variant_attr_details

from essdee_yrp.api.supplier_warehouse import get_single_location_options
from essdee_yrp.bulk_work_order import new_work_order
from essdee_yrp.cutting.compacting.process_cost import check_compacting_user
from essdee_yrp.cutting.simple.add_lot import PAGE_LENGTH, get_lot
from essdee_yrp.cutting.simple.config import (
	SIMPLE_CUTTING_WO_FIELD,
	get_cutting_process,
	is_cutting_work_order,
)
from essdee_yrp.cutting.simple.secondary_uom import (
	apply_secondary_to_row,
	get_managed_secondary_rule,
	get_secondary_rule,
)
from essdee_yrp.garment_work_order import (
	_validated_demands,
	calculate_garment_process_rows,
	calculate_garment_work_order,
)
from essdee_yrp.item_matrix import _canonical_json
from essdee_yrp.overrides.work_order import PROCESS_COST_PENDING_FIELD
from essdee_yrp.secondary_uom.editor import group_items_for_ui

DELIVERY_CHALLAN = "YRP Delivery Challan"


@frappe.whitelist()
def search_compacting_lots(search=None):
	"""Lots whose IPD has a cutting process and no cutting Work Order yet."""
	check_compacting_user()
	rows = frappe.db.sql(
		"""
		SELECT lot.name, lot.item, lot.production_detail
		FROM `tabSD YRP Lot` lot
		JOIN `tabYRP Item Production Detail` ipd ON ipd.name = lot.production_detail
		WHERE IFNULL(ipd.cutting_process, '') != ''
			AND (lot.name LIKE %(search)s OR lot.item LIKE %(search)s)
		ORDER BY lot.creation DESC
		LIMIT %(limit)s
		""",
		{"search": f"%{search or ''}%", "limit": PAGE_LENGTH * 3},
		as_dict=True,
	)
	return [
		{"name": row.name, "description": row.item} for row in rows if not get_cutting_work_orders(row.name)
	][:PAGE_LENGTH]


def get_cutting_work_orders(lot):
	"""Draft and submitted non-rework cutting Work Orders of the lot at any supplier."""
	rows = frappe.get_all(
		"YRP Work Order",
		filters={"lot": lot, "docstatus": ["<", 2], "is_rework": 0},
		fields=["name", "supplier", "process_name", "production_detail"],
	)
	return [row for row in rows if is_cutting_work_order(row)]


@frappe.whitelist()
def get_compacting_lot_deliverables(lot):
	"""The cloth a cutting Work Order for the full lot would deliver, before it exists."""
	check_compacting_user()
	lot_doc = get_lot(lot)
	check_no_cutting_work_order(lot)
	ipd = frappe.get_cached_doc("YRP Item Production Detail", lot_doc.production_detail)
	demands = _validated_demands(lot_doc, ipd, get_full_lot_quantities(lot_doc))
	deliverables, _receivables = calculate_garment_process_rows(
		ipd, lot_doc, get_cutting_process(lot_doc.production_detail), demands
	)
	return get_popup_rows(deliverables, include_optional_secondary=True)


def get_popup_rows(rows, *, include_optional_secondary=False):
	"""Calculated process rows as popup rows: the item, its attribute values and the quantity."""
	rule_fn = get_secondary_rule if include_optional_secondary else get_managed_secondary_rule
	return [
		{
			"item_variant": row["item_variant"],
			"item": frappe.get_cached_value("Item", row["item_variant"], "variant_of") or row["item_variant"],
			"attributes": get_variant_attr_details(row["item_variant"]),
			"set_combination": _canonical_json(row.get("set_combination")),
			"required_qty": flt(row["qty"], 3),
			"uom": row.get("uom"),
			"secondary_uoms": rule_fn(row["item_variant"]),
		}
		for row in rows
	]


@frappe.whitelist(methods=["POST"])
def create_compacting_lot(lot, from_location, supplier, quantities):
	"""Submit the lot's cutting Work Order with Process Cost Pending and create a draft DC of the entered quantities."""
	check_compacting_user()
	entered_quantities = get_entered_quantities(quantities)
	secondary_quantities = get_entered_secondary_quantities(quantities)
	for location in (from_location, supplier):
		if not location or not frappe.db.exists("Supplier", location):
			frappe.throw(_("Select a valid location."))
	lot_doc = get_lot(lot)
	check_no_cutting_work_order(lot)
	work_order = make_work_order(lot_doc, from_location, supplier)
	delivery_challan = make_delivery_challan(
		work_order, from_location, entered_quantities, secondary_quantities=secondary_quantities
	)
	return {"lot": lot, "work_order": work_order.name, "delivery_challan": delivery_challan}


def get_entered_secondary_quantities(quantities):
	"""{(item_variant, set_combination): secondary_quantities} from popup rows that carry secondary entries."""
	secondary = {}
	for row in frappe.parse_json(quantities) or []:
		entries = row.get("secondary_quantities")
		if not entries:
			continue
		key = (row.get("item_variant"), _canonical_json(row.get("set_combination")))
		secondary[key] = entries
	return secondary


def get_entered_quantities(quantities):
	"""{(item_variant, set_combination): qty} of the popup rows; at least one above 0."""
	entered = {}
	for row in frappe.parse_json(quantities) or []:
		qty = flt(row.get("qty"))
		if qty < 0:
			frappe.throw(_("Quantity cannot be negative."))
		key = (row.get("item_variant"), _canonical_json(row.get("set_combination")))
		if key in entered:
			frappe.throw(_("{0} is entered twice.").format(row.get("item_variant")))
		entered[key] = qty
	if not any(entered.values()):
		frappe.throw(_("Enter a quantity greater than 0 for at least one item."))
	return entered


def check_no_cutting_work_order(lot):
	existing = get_cutting_work_orders(lot)
	if existing:
		frappe.throw(
			_("Lot {0} already has cutting Work Order {1} at {2}.").format(
				lot, existing[0].name, existing[0].supplier
			)
		)


def get_full_lot_quantities(lot_doc):
	return [
		{"source_row": row.name, "qty": row.quantity}
		for row in lot_doc.lot_order_details
		if flt(row.quantity) > 0
	]


def make_work_order(lot_doc, from_location, supplier):
	header = frappe._dict(
		process_name=get_cutting_process(lot_doc.production_detail),
		supplier=supplier,
		source_location=from_location,
		wo_date=nowdate(),
		planned_start_date=nowdate(),
		planned_end_date=nowdate(),
		expected_delivery_date=nowdate(),
	)
	row = frappe._dict(lot=lot_doc.name, item=lot_doc.item, production_detail=lot_doc.production_detail)
	work_order = new_work_order(header, row)
	work_order.set(PROCESS_COST_PENDING_FIELD, 1)
	if work_order.meta.has_field(SIMPLE_CUTTING_WO_FIELD):
		work_order.set(SIMPLE_CUTTING_WO_FIELD, 1)
	work_order.insert()
	calculate_garment_work_order(work_order.name, get_full_lot_quantities(lot_doc))
	work_order = frappe.get_doc("YRP Work Order", work_order.name)
	work_order.submit()
	return work_order


def make_delivery_challan(work_order, from_location, quantities, secondary_quantities=None):
	"""Create a draft DC of the Work Order with the popup quantities on its deliverable rows."""
	from essdee_yrp.fabric_store.documents.delivery_challan import save_delivery_challan
	from essdee_yrp.work_order_actions import get_delivery_challan_defaults

	rows = get_delivery_challan_defaults(work_order.name).get("items") or []
	unmatched = dict(quantities)
	secondary_map = dict(secondary_quantities or {})
	for row in rows:
		key = (row.get("item_variant"), _canonical_json(row.get("set_combination")))
		qty = unmatched.pop(key, 0)
		row["qty"] = row["delivered_quantity"] = qty
		if qty > 0 and key in secondary_map:
			apply_secondary_to_row(row, secondary_map[key], row.get("item_variant"))
	if any(unmatched.values()):
		frappe.throw(_("The lot's deliverables changed. Close the popup and add the lot again."))
	location = get_single_location_options(supplier=from_location)
	values = {
		"work_order": work_order.name,
		"from_location": from_location,
		"from_warehouse": location["warehouse"],
		"from_address": location["address"],
		"item_details": group_items_for_ui(rows, DELIVERY_CHALLAN),
	}
	return save_delivery_challan(values, submit=False)["record"]["name"]
