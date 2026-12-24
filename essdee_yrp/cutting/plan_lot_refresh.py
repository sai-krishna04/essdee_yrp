from copy import deepcopy

import frappe
from frappe import _
from yrp.utils import update_if_string_instance

from essdee_yrp.essdee_yrp.doctype.sd_yrp_cutting_plan.sd_yrp_cutting_plan import (
	fetch_order_item_details,
	get_complete_incomplete_structure,
	save_item_details,
)

LAYSHEET = "SD YRP Cutting LaySheet"
LAYSHEET_COMBINATION_TABLES = (
	"SD YRP Cutting LaySheet Detail",
	"SD YRP Cutting LaySheet Bundle",
	"SD YRP Cutting LaySheet Manual Item",
)
PROGRESS_FIELDS = ("values", "completed", "completed_date")


def get_row_key(row):
	"""Identity of one colour (and part) row in the plan matrix and its cut JSON."""
	item_keys = update_if_string_instance(row.get("item_keys")) or {}
	return (frappe.as_json(row.get("attributes") or {}), frappe.as_json(item_keys))


def get_row_colour(row):
	item_keys = update_if_string_instance(row.get("item_keys")) or {}
	return item_keys.get("major_colour") or (row.get("attributes") or {}).get(row.get("pack_attr"))


def get_laysheet_colours(cutting_plan):
	"""Garment colours already laid or cut on the plan's active LaySheets."""
	laysheets = frappe.get_all(
		LAYSHEET, filters={"cutting_plan": cutting_plan, "status": ["!=", "Cancelled"]}, pluck="name"
	)
	if not laysheets:
		return set()
	filters = {"parenttype": LAYSHEET, "parent": ["in", laysheets]}
	colours = set()
	for doctype in LAYSHEET_COMBINATION_TABLES:
		for combination in frappe.get_all(doctype, filters=filters, pluck="set_combination"):
			combination = update_if_string_instance(combination) or {}
			colours.update(filter(None, (combination.get("major_colour"), combination.get("set_colour"))))
	return colours


def get_kept_rows(lot_groups, plan_groups, laysheet_colours):
	"""Plan rows missing from the Lot whose colour already has LaySheets."""
	lot_keys = {get_row_key(row) for group in lot_groups for row in group.get("items") or []}
	return [
		row
		for group in plan_groups
		for row in group.get("items") or []
		if get_row_key(row) not in lot_keys and get_row_colour(row) in laysheet_colours
	]


def has_progress(value):
	if isinstance(value, dict):
		return any(has_progress(child) for child in value.values())
	return bool(value)


def carry_over_progress(fresh, current):
	"""Keep cut quantities and completion flags of rows that stay on the plan."""
	current = update_if_string_instance(current) or {}
	current_rows = {get_row_key(row): row for row in current.get("items") or []}
	fresh_keys = set()
	for row in fresh["items"]:
		key = get_row_key(row)
		fresh_keys.add(key)
		for field in PROGRESS_FIELDS:
			if key in current_rows and field in current_rows[key]:
				row[field] = current_rows[key][field]
	lost = [
		get_row_colour(row)
		for key, row in current_rows.items()
		if key not in fresh_keys and (has_progress(row.get("values")) or row.get("completed"))
	]
	if lost:
		frappe.throw(
			_("Generate would drop cut quantities of {0}. Nothing was changed.").format(", ".join(lost))
		)
	if "total_qty" in current:
		fresh["total_qty"] = current["total_qty"]
	return fresh


def refresh_items_from_lot(cutting_plan_doc):
	"""Copy the Lot's current colours and quantities into the plan; return colours kept for LaySheets."""
	lot_doc = frappe.get_doc("SD YRP Lot", cutting_plan_doc.lot)
	lot_groups = fetch_order_item_details(lot_doc.lot_order_details, cutting_plan_doc.production_detail)
	if not lot_groups:
		frappe.throw(_("No order item quantities found in Lot {0}.").format(cutting_plan_doc.lot))
	plan_groups = fetch_order_item_details(cutting_plan_doc.items, cutting_plan_doc.production_detail) or []
	kept_rows = get_kept_rows(lot_groups, plan_groups, get_laysheet_colours(cutting_plan_doc.name))
	lot_groups[0]["items"].extend(kept_rows)

	if cutting_plan_doc.version in ("V2", "V3"):
		completed, incomplete = get_complete_incomplete_structure(
			cutting_plan_doc.production_detail, deepcopy(lot_groups)
		)
		cutting_plan_doc.completed_items_json = carry_over_progress(
			completed, cutting_plan_doc.completed_items_json
		)
		cutting_plan_doc.incomplete_items_json = carry_over_progress(
			incomplete, cutting_plan_doc.incomplete_items_json
		)
	cutting_plan_doc.set("items", save_item_details(lot_groups))
	cutting_plan_doc.no_of_colours = cutting_plan_doc.get_no_of_colours()
	cutting_plan_doc.flags.ignore_validate_update_after_submit = True
	return sorted({get_row_colour(row) for row in kept_rows})
