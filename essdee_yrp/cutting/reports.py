"""Cutting report services owned by the Essdee customization layer.

This module contains only the Cutting report slice formerly hosted in the
Frappe 15 production_api utility module.  Base YRP remains unaware of these
garment-specific report structures.
"""

from __future__ import annotations

import copy
import json
import sys
from itertools import zip_longest

import frappe
from frappe.model import get_permitted_fields
from frappe.utils import flt, getdate, sbool
from yrp import attribute_links as attribute_db
from yrp.attribute_links import value as _attribute_value
from yrp.attribute_read_context import attribute_read_scope

from essdee_yrp.ipd_attribute_links import major_stitching_value


def require_cutting_report_access() -> None:
	"""Require the same read authority as the Cutting LaySheet data being reported."""

	frappe.has_permission("SD YRP Cutting LaySheet", ptype="read", throw=True)


def _accessible_laysheets(filters=None, fields=None):
	"""Return only LaySheets visible through record and User Permissions."""

	return frappe.get_list(
		"SD YRP Cutting LaySheet",
		filters=filters or {},
		fields=fields or ["name"],
		limit_page_length=0,
	)


def _can_read_doc(doc):
	return bool(frappe.has_permission(doc.doctype, ptype="read", doc=doc))


def _readable_plan_work_order(plan, document_cache=None):
	"""Return a Work Order only when its protected link and record are readable."""

	try:
		read_fields = set(get_permitted_fields("SD YRP Cutting Plan", permission_type="read"))
	except TypeError:
		read_fields = set(get_permitted_fields("SD YRP Cutting Plan", "read"))
	work_order_name = getattr(plan, "work_order", None)
	if "work_order" not in read_fields or not work_order_name:
		return None
	work_order = _cached_document(document_cache, "YRP Work Order", work_order_name)
	return work_order if _can_read_doc(work_order) else None


def _cached_document(document_cache, doctype, name):
	if document_cache is None:
		return frappe.get_doc(doctype, name)
	key = (doctype, name)
	if key not in document_cache:
		document_cache[key] = frappe.get_doc(doctype, name)
	return document_cache[key]


@frappe.whitelist()
def get_report_permissions():
	"""Return effective Frappe permissions used to expose Cutting workspaces."""

	can_read_cutting = bool(frappe.has_permission("SD YRP Cutting LaySheet", ptype="read"))
	can_read_stock = bool(
		frappe.has_permission("YRP Stock Ledger Entry", ptype="read")
		and frappe.has_permission("YRP Stock Ledger Entry", ptype="report")
	)
	can_read_process_pending = bool(
		frappe.has_permission("SD YRP Lot", ptype="read")
		and frappe.has_permission("YRP Work Order", ptype="read")
	)
	reports = {
		"cutting-plans": bool(frappe.has_permission("SD YRP Cutting Plan", ptype="read")),
		"daily-production": can_read_cutting,
		"daily-cut-sheet": can_read_cutting,
		"multi-ccr": can_read_cutting,
		"cutting-detail": can_read_cutting,
		"stock-balance": can_read_stock,
		"process-pending": can_read_process_pending,
		"cutter-salary": can_read_cutting,
	}

	from essdee_yrp.desk_web_reports import department_report_capabilities

	can_view_reports = can_read_cutting or can_read_stock or can_read_process_pending
	reports.update({key.replace("_", "-"): value["can_read"] for key, value in department_report_capabilities("cutting", can_view_reports).items()})
	from essdee_yrp.cutting.plan_editor import get_cutting_locations

	reports["cutting_locations"] = get_cutting_locations()
	return reports


def update_if_string_instance(value):
	if isinstance(value, str):
		value = json.loads(value)

	return value or {}


def get_stich_details(ipd_doc):
	return {
		_attribute_value(row.stiching_attribute_value): _attribute_value(row.set_item_attribute_value)
		for row in ipd_doc.stiching_item_details
	}


def group_laysheet_stats_by_parent(cls_rows, report_date):
	"""Group lay sheets by their real parent.

	MariaDB can store the unused secondary parent as either NULL or an empty
	string. Grouping both parent columns in SQL consequently split a single
	Cutting Plan into duplicate report sections. Normalising in Python keeps
	the report stable for both old and new records.
	"""

	report_date = getdate(report_date)
	stats_by_parent = {}
	for row in cls_rows:
		if row.get("cutting_plan"):
			key = ("SD YRP Cutting Plan", row["cutting_plan"])
		elif row.get("cutting_order"):
			key = ("SD YRP Cutting Order", row["cutting_order"])
		else:
			continue

		stats = stats_by_parent.setdefault(
			key,
			{"names": [], "bundle_count": 0, "label_count": 0, "created_count": 0},
		)
		stats["names"].append(row["name"])
		stats["bundle_count"] += 1
		stats["label_count"] += int(row.get("status") == "Label Printed")
		stats["created_count"] += int(
			bool(row.get("posting_date")) and getdate(row["posting_date"]) == report_date
		)

	return stats_by_parent


def get_bundles_by_cutter(cls_list, bundles_by_parent):
	"""Group a parent's bundles by cutter while preserving lay-sheet identity."""

	bundles_by_cutter = {}
	for cls in cls_list:
		for bundle in bundles_by_parent.get(cls["name"], []):
			cutter = bundle.get("cutter") or ""
			bundles_by_cutter.setdefault(cutter, {}).setdefault(cls["name"], []).append(bundle)
	return bundles_by_cutter


@frappe.whitelist()
def get_daily_production_report(date, location, items=None, lots=None, only_label_printed=False):
	require_cutting_report_access()
	return build_daily_production_report(
		{
			"date": date,
			"location": location,
			"items": items,
			"lots": lots,
			"only_label_printed": only_label_printed,
		}
	)


def build_daily_production_report(filters, document_cache=None):
	report_date = getdate(filters.get("date"))
	location = filters.get("location")
	items = _list_filter(filters.get("items"))
	lots = _list_filter(filters.get("lots"))
	only_label_printed = sbool(filters.get("only_label_printed"))
	document_cache = {} if document_cache is None else document_cache
	laysheet_rows = _daily_laysheet_rows(
		report_date,
		items,
		lots,
		only_label_printed,
	)
	if not laysheet_rows:
		return {"report_data": [], "bundle_generated": 0, "label_printed": 0, "created": 0}
	stats_by_parent = group_laysheet_stats_by_parent(laysheet_rows, report_date)
	sources = _production_report_sources(stats_by_parent, document_cache)
	report, counters = _production_report_rows(stats_by_parent, location, sources)
	return {"report_data": report, **counters}


def _production_report_sources(stats_by_parent, document_cache):
	cutting_plans = _cutting_plan_documents(stats_by_parent, document_cache)
	return frappe._dict(
		bundles=_bundle_rows_by_laysheet(stats_by_parent),
		cutting_plans=cutting_plans,
		planned=_planned_quantities(cutting_plans, document_cache),
		find_variant=_variant_lookup(),
		document_cache=document_cache,
	)


def _production_report_rows(stats_by_parent, location, sources):
	report = []
	counters = {"bundle_generated": 0, "label_printed": 0, "created": 0}
	for (parent_doctype, parent_name), stats in stats_by_parent.items():
		parent = _prepare_production_parent(parent_doctype, parent_name, location, sources)
		if not parent:
			continue
		_add_parent_counts(counters, stats)
		result = _build_parent_report(parent, stats, sources.bundles, sources.find_variant)
		if result:
			report.append(result)
	return report, counters


def _daily_laysheet_rows(report_date, items, lots, only_label_printed):
	filters = {
		"bundle_generated_date": report_date,
		"status": "Label Printed" if only_label_printed else ["!=", "Cancelled"],
	}
	rows = _accessible_laysheets(
		filters,
		["name", "cutting_plan", "cutting_order", "status", "posting_date"],
	)
	if not items and not lots:
		return rows
	return [row for row in rows if _laysheet_matches(row, items, lots)]


def _laysheet_matches(row, items, lots):
	parent_doctype = "SD YRP Cutting Plan" if row.get("cutting_plan") else "SD YRP Cutting Order"
	parent_name = row.get("cutting_plan") or row.get("cutting_order")
	if not parent_name:
		return False
	if parent_doctype == "SD YRP Cutting Plan":
		parent_item, parent_lot = frappe.db.get_value(
			parent_doctype,
			parent_name,
			["item", "lot"],
		) or (None, None)
	else:
		parent_item = frappe.db.get_value(parent_doctype, parent_name, "item")
		parent_lot = None
	return bool((items and parent_item in items) or (lots and parent_lot in lots))


def _bundle_rows_by_laysheet(stats_by_parent):
	names = [name for stats in stats_by_parent.values() for name in stats["names"]]
	if not names:
		return {}
	bundles = attribute_db.business_values(
		frappe.db.sql(
			"""
			SELECT bundle.parent, bundle.part, bundle.size, bundle.quantity,
				bundle.colour, bundle.set_combination, laysheet.cutter
			FROM `tabSD YRP Cutting LaySheet Bundle` bundle
			JOIN `tabSD YRP Cutting LaySheet` laysheet ON laysheet.name = bundle.parent
			WHERE bundle.parent IN %(names)s
			""",
			{"names": names},
			as_dict=True,
		)
	)
	grouped = {}
	for bundle in bundles:
		grouped.setdefault(bundle["parent"], []).append(bundle)
	return grouped


def _cutting_plan_documents(stats_by_parent, document_cache):
	return {
		name: _cached_document(document_cache, "SD YRP Cutting Plan", name)
		for doctype, name in stats_by_parent
		if doctype == "SD YRP Cutting Plan"
	}


def _planned_quantities(cutting_plan_docs, document_cache, keep_first_variant_row=False):
	"""Map variants to Work Order quantities; the Detail report keeps the first duplicate row, the DPR the last."""

	planned_by_cutting_plan = {}
	for name, cutting_plan in cutting_plan_docs.items():
		if not _can_read_doc(cutting_plan):
			continue
		work_order = _readable_plan_work_order(cutting_plan, document_cache)
		if not work_order:
			continue
		rows = work_order.work_order_calculated_items
		if keep_first_variant_row:
			rows = reversed(rows)
		planned_by_cutting_plan[name] = {
			row.item_variant: {"planned": row.quantity, "cumulative": row.received_qty} for row in rows
		}
	return planned_by_cutting_plan


def _variant_lookup():
	from essdee_yrp.stock_dimensions import find_variant

	cache = {}

	def get_variant(template, attributes):
		key = (template, tuple(sorted(attributes.items())))
		if key not in cache:
			cache[key] = find_variant(template, attributes)
		return cache[key]

	return get_variant


def _prepare_production_parent(
	parent_doctype,
	parent_name,
	location,
	sources,
):
	if parent_doctype == "SD YRP Cutting Plan":
		return _prepare_cutting_plan_parent(
			sources.cutting_plans[parent_name],
			location,
			sources.planned.get(parent_name, {}),
			sources.document_cache,
		)
	return _prepare_cutting_order_parent(parent_name, location, sources.document_cache)


def _prepare_cutting_plan_parent(cutting_plan, location, planned_quantities, document_cache=None):
	if not _can_read_doc(cutting_plan):
		return None
	if location and cutting_plan.cutting_location != location:
		return None
	if cutting_plan.version == "V1":
		frappe.throw(f"Can't get report for Cutting Plan {cutting_plan.name}: it uses Version V1")
	detail, completed, incomplete = _cached_cutting_plan_structures(cutting_plan, document_cache)
	return frappe._dict(
		detail=detail,
		completed=update_if_string_instance(completed),
		incomplete=update_if_string_instance(incomplete),
		item=cutting_plan.item,
		lot=cutting_plan.lot,
		location=cutting_plan.cutting_location,
		planned=planned_quantities,
	)


def _cached_cutting_plan_structures(cutting_plan, document_cache):
	"""Build a plan's matrix once per report run; summary runs revisit plans across days."""

	if document_cache is None:
		return _cutting_plan_structures(cutting_plan)
	key = ("cutting-plan-structures", cutting_plan.name)
	if key not in document_cache:
		document_cache[key] = _cutting_plan_structures(cutting_plan)
	return document_cache[key]


def _cutting_plan_structures(cutting_plan):
	from essdee_yrp.essdee_yrp.doctype.sd_yrp_cutting_plan.sd_yrp_cutting_plan import (
		get_complete_incomplete_structure,
	)
	from essdee_yrp.essdee_yrp.doctype.sd_yrp_lot.sd_yrp_lot import build_order_item_details

	detail = frappe.get_cached_doc("YRP Item Production Detail", cutting_plan.production_detail)
	item_details = build_order_item_details(cutting_plan.items, detail)
	completed, incomplete = get_complete_incomplete_structure(cutting_plan.production_detail, item_details)
	return detail, completed, incomplete


def _prepare_cutting_order_parent(parent_name, location, document_cache):
	cutting_order = _cached_document(document_cache, "SD YRP Cutting Order", parent_name)
	if not _can_read_doc(cutting_order):
		return None
	if location and cutting_order.cutting_location != location:
		return None
	detail = frappe.get_cached_doc("SD YRP Cutting Order Detail", cutting_order.cutting_order_detail)
	completed = update_if_string_instance(cutting_order.completed_items_json)
	_normalize_cutting_order_items(completed, detail)
	return frappe._dict(
		detail=detail,
		completed=completed,
		incomplete=update_if_string_instance(cutting_order.incomplete_items_json),
		item=cutting_order.item,
		lot="",
		location=cutting_order.cutting_location,
		planned={},
	)


def _normalize_cutting_order_items(completed, detail):
	attributes = [detail.packing_attribute]
	if detail.is_set_item and detail.set_item_attribute:
		attributes.append(detail.set_item_attribute)
	completed.setdefault("attributes", attributes)
	completed.setdefault("primary_attribute", detail.primary_attribute)
	for item in completed.get("items", []):
		item.setdefault("is_set_item", detail.is_set_item)
		item.setdefault("set_attr", detail.set_item_attribute if detail.is_set_item else None)
		item.setdefault("pack_attr", detail.packing_attribute)
		item.setdefault("major_attr_value", None)
		item.setdefault("primary_attribute", detail.primary_attribute)
		if item.get("item_keys") is None:
			colour = item.get("attributes", {}).get(detail.packing_attribute, "")
			item["item_keys"] = {"major_colour": colour}


def _panel_configuration(detail):
	major_panels = {}
	panel_quantities = {}
	for row in detail.stiching_item_details:
		panel = _attribute_value(row.stiching_attribute_value)
		if row.is_default:
			major_panels[_attribute_value(row.set_item_attribute_value)] = panel
		panel_quantities[panel] = row.quantity
	if not detail.is_set_item:
		major_panels["panel"] = _non_set_major_panel(detail)
	return major_panels, panel_quantities


def _non_set_major_panel(detail):
	if hasattr(detail, "stiching_major_attribute_value"):
		panel = major_stitching_value(detail)
		if panel:
			return panel
	for row in detail.stiching_item_details:
		if row.is_default:
			return _attribute_value(row.stiching_attribute_value)
	if detail.stiching_item_details:
		return _attribute_value(detail.stiching_item_details[0].stiching_attribute_value)
	return None


def _build_parent_report(parent, stats, bundles_by_parent, find_variant):
	laysheets = [{"name": name} for name in stats["names"]]
	bundles_by_cutter = get_bundles_by_cutter(laysheets, bundles_by_parent)
	major_panels, panel_quantities = _panel_configuration(parent.detail)
	items = []
	totals = {"quantity": 0, "planned": 0, "received": 0}
	counted_planned_rows = set()
	for cutter, cutter_bundles in sorted(bundles_by_cutter.items()):
		completed, incomplete = calculate_completed(
			laysheets,
			parent.detail,
			copy.deepcopy(parent.completed),
			copy.deepcopy(parent.incomplete),
			cutter_bundles,
		)
		_merge_incomplete_panels(completed, incomplete, parent.detail, major_panels, panel_quantities)
		_add_completed_rows(items, totals, counted_planned_rows, completed, cutter, parent, find_variant)
	if not items:
		return None
	return _assemble_parent_result(parent, items, totals)


def _merge_incomplete_panels(completed, incomplete, detail, major_panels, panel_quantities):
	for completed_row, incomplete_row in zip_longest(completed["items"], incomplete["items"]):
		completed_row["values1"] = {}
		panel = _major_panel_for_row(completed_row, detail, major_panels)
		for size, values in incomplete_row["values"].items():
			if values.get(panel, 0) <= 0:
				continue
			completed_row["values"][size] += values[panel]
			completed_row["values1"][size] = get_less_qty_panels(values, panel, panel_quantities)


def _major_panel_for_row(row, detail, major_panels):
	if detail.is_set_item:
		part = row["attributes"][detail.set_item_attribute]
		return major_panels[part]
	return _attribute_value(major_panels["panel"])


def _add_completed_rows(items, totals, counted_rows, completed, cutter, parent, find_variant):
	for row in completed["items"]:
		quantities = _row_quantities(row, parent, find_variant)
		if quantities["quantity"] <= 0:
			continue
		row.update({"cutter": cutter, "total_qty": quantities["quantity"]})
		row.update({"planned": quantities["planned"], "cumulative": quantities["received"]})
		items.append(row)
		totals["quantity"] += quantities["quantity"]
		key = _planned_row_key(row)
		if key not in counted_rows:
			totals["planned"] += quantities["planned"]
			totals["received"] += quantities["received"]
			counted_rows.add(key)


def _row_quantities(row, parent, find_variant):
	result = {"quantity": 0, "planned": 0, "received": 0}
	for primary_value, quantity in row["values"].items():
		if quantity <= 0:
			continue
		result["quantity"] += quantity
		if not parent.planned:
			continue
		attributes = {**row["attributes"], row["primary_attribute"]: primary_value}
		planned = parent.planned.get(find_variant(parent.item, attributes))
		if planned:
			result["planned"] += planned["planned"]
			result["received"] += planned["cumulative"]
	return result


def _planned_row_key(row):
	return json.dumps(
		[row.get("attributes", {}), row.get("item_keys", {})],
		sort_keys=True,
		default=str,
	)


def _assemble_parent_result(parent, items, totals):
	result = copy.deepcopy(parent.completed)
	result.update(
		{
			"items": items,
			"total_sum": totals["quantity"],
			"total_planned_sum": totals["planned"],
			"total_received_sum": totals["received"],
			"style_no": parent.item,
			"lot_no": parent.lot,
			"location": parent.location,
		}
	)
	return result


def _add_parent_counts(counters, stats):
	counters["bundle_generated"] += stats["bundle_count"]
	counters["label_printed"] += stats["label_count"]
	counters["created"] += stats["created_count"]


@frappe.whitelist()
def get_daily_production_summary_report(items=None, lots=None, location=None, from_date=None, to_date=None):
	"""Request-bound summary; ranges the cutting-dpr web report would background are refused."""
	from yrp.web_reports.background import needs_background
	from yrp.web_reports.registry import get_web_report

	require_cutting_report_access()
	filters = {"mode": "summary", "items": items, "lots": lots, "location": location, "from_date": from_date, "to_date": to_date}
	if needs_background(get_web_report("cutting-dpr"), filters):
		frappe.throw("This range is too long to run here. Use the Daily Production Report summary, which runs it in the background.")
	return build_daily_production_summary(filters)


def build_daily_production_summary(filters, progress=None):
	items = _list_filter(filters.get("items"))
	lots = _list_filter(filters.get("lots"))
	from_date = filters.get("from_date")
	to_date = filters.get("to_date")
	location = filters.get("location")
	if not items and not lots and not (from_date or to_date):
		frappe.throw("Please select at least one Item or Lot, or a date boundary")
	dates = _summary_dates(items, lots, from_date, to_date)
	result = []
	document_cache = {}
	with attribute_read_scope():
		for index, date in enumerate(dates, start=1):
			if day := _build_summary_day(date, items, lots, location, document_cache):
				result.append(day)
			if progress:
				progress(index, len(dates))
	return result


def _summary_dates(items, lots, from_date, to_date):
	query_filters = [["status", "=", "Label Printed"], ["bundle_generated_date", "is", "set"]]
	if from_date:
		query_filters.append(["bundle_generated_date", ">=", getdate(from_date)])
	if to_date:
		query_filters.append(["bundle_generated_date", "<=", getdate(to_date)])
	rows = _accessible_laysheets(query_filters, ["bundle_generated_date", "item", "lot"])
	return sorted(
		{
			row["bundle_generated_date"]
			for row in rows
			if (not items and not lots)
			or (items and row.get("item") in items)
			or (lots and row.get("lot") in lots)
		},
		reverse=True,
	)


def _build_summary_day(date, items, lots, location, document_cache):
	data = build_daily_production_report(
		{
			"date": str(date),
			"location": location,
			"items": items,
			"lots": lots,
			"only_label_printed": True,
		},
		document_cache=document_cache,
	)
	rows = data["report_data"]
	if items or lots:
		rows = [row for row in rows if row.get("style_no") in items or row.get("lot_no") in lots]
	if not rows:
		return None
	return {
		"date": str(date),
		"report_data": rows,
		"bundle_generated": data["bundle_generated"],
		"label_printed": data["label_printed"],
		"created": data["created"],
	}


def run_cutting_dpr(filters, progress=None):
	mode = filters.get("mode")
	if mode == "daily":
		return build_daily_production_report(filters)
	if mode == "summary":
		return build_daily_production_summary(filters, progress=progress)
	frappe.throw("Cutting DPR mode must be daily or summary.")


def cutting_dpr_dependency_doctypes(filters=None):
	return [
		"Item",
		"SD YRP Cutting LaySheet",
		"SD YRP Cutting Order",
		"SD YRP Cutting Order Detail",
		"SD YRP Cutting Plan",
		"SD YRP Lot",
		"YRP Item Production Detail",
		"YRP Work Order",
	]


def _list_filter(value):
	if not value:
		return []
	if isinstance(value, str):
		value = json.loads(value)
	if not isinstance(value, (list, tuple)):
		frappe.throw("Item and Lot filters must be lists.")
	return list(value)


@frappe.whitelist()
def get_cutting_detail_report(start_date, end_date, location):
	require_cutting_report_access()
	with attribute_read_scope():
		return build_cutting_detail_report([getdate(start_date), getdate(end_date)], location)


def build_cutting_detail_report(date_range, location):
	generated = _laysheet_names_by_plan("bundle_generated_date", date_range)
	created = _laysheet_names_by_plan("posting_date", date_range)
	sources = _cutting_detail_sources(generated)
	report = []
	counters = {"bundle_generated": 0, "label_printed": 0, "created": 0}
	for name in sorted(generated):
		parent = _prepare_production_parent("SD YRP Cutting Plan", name, location, sources)
		if not parent:
			continue
		counters["bundle_generated"] += len(generated[name])
		counters["label_printed"] += len(generated[name])
		counters["created"] += len(created.get(name, []))
		if result := _build_detail_plan_report(parent, generated[name], sources):
			report.append(result)
	return {"report_data": report, **counters}


def _cutting_detail_sources(laysheets_by_plan):
	document_cache = {}
	stats_by_parent = {
		("SD YRP Cutting Plan", name): {"names": names} for name, names in laysheets_by_plan.items()
	}
	cutting_plans = _cutting_plan_documents(stats_by_parent, document_cache)
	return frappe._dict(
		bundles=_bundle_rows_by_laysheet(stats_by_parent),
		cutting_plans=cutting_plans,
		planned=_planned_quantities(cutting_plans, document_cache, keep_first_variant_row=True),
		find_variant=_variant_lookup(),
		document_cache=document_cache,
	)


def _laysheet_names_by_plan(date_field, date_range):
	rows = _accessible_laysheets(
		[[date_field, "between", date_range], ["status", "=", "Label Printed"]],
		["name", "cutting_plan"],
	)
	names_by_plan = {}
	for row in rows:
		if row.get("cutting_plan"):
			names_by_plan.setdefault(row["cutting_plan"], []).append(row["name"])
	return names_by_plan


def _build_detail_plan_report(parent, laysheet_names, sources):
	"""Aggregate every lay sheet of one plan into a single section, without the cutter split."""

	completed, incomplete = calculate_completed(
		[{"name": name} for name in laysheet_names],
		parent.detail,
		copy.deepcopy(parent.completed),
		copy.deepcopy(parent.incomplete),
		sources.bundles,
	)
	major_panels, panel_quantities = _panel_configuration(parent.detail)
	_merge_incomplete_panels(completed, incomplete, parent.detail, major_panels, panel_quantities)
	items = []
	totals = {"quantity": 0, "planned": 0, "received": 0}
	for row in completed["items"]:
		quantities = _row_quantities(row, parent, sources.find_variant)
		if quantities["quantity"] <= 0:
			continue
		row.update(
			{
				"total_qty": quantities["quantity"],
				"planned": quantities["planned"],
				"cumulative": quantities["received"],
			}
		)
		items.append(row)
		for key in totals:
			totals[key] += quantities[key]
	if not items:
		return None
	completed.update(
		{
			"items": items,
			"total_sum": totals["quantity"],
			"total_planned_sum": totals["planned"],
			"total_received_sum": totals["received"],
			"style_no": parent.item,
			"lot_no": parent.lot,
			"location": parent.location,
		}
	)
	return completed


def get_less_qty_panels(values, major_panel, panel_qty):
	result = []
	major_panel_qty = values[major_panel]
	for panel in values:
		if panel == major_panel:
			continue

		if panel_qty[major_panel] == panel_qty[panel]:
			if values[panel] < major_panel_qty:
				result.append({"panel": panel, "qty": major_panel_qty - values[panel]})
		elif panel_qty[major_panel] < panel_qty[panel]:
			diff = panel_qty[panel] - panel_qty[major_panel]
			qty = major_panel_qty
			while diff > 0:
				qty = qty + major_panel_qty
				diff = diff - 1
			if qty > values[panel]:
				result.append({"panel": panel, "qty": qty - values[panel]})

	return result


def calculate_completed(cls_list, ipd_doc, completed_items, incomplete_items, bundles_by_parent=None):
	for cls in cls_list:
		# Use pre-fetched bundle data if available, otherwise fall back to get_doc
		if bundles_by_parent is not None:
			cls_bundles = bundles_by_parent.get(cls["name"], [])
		else:
			cls_doc = frappe.get_doc("SD YRP Cutting LaySheet", cls["name"])
			cls_bundles = cls_doc.cutting_laysheet_bundles
		if not ipd_doc.is_set_item:
			alter_incomplete_items = {}
			for item in incomplete_items["items"]:
				colour = item["attributes"][ipd_doc.packing_attribute]
				alter_incomplete_items[colour] = item["values"]

			for item in cls_bundles:
				_add_non_set_bundle(alter_incomplete_items, item)
			total_qty = completed_items["total_qty"]
			for item in completed_items["items"]:
				colour = item["attributes"][ipd_doc.packing_attribute]
				if colour not in alter_incomplete_items:
					continue
				for val in item["values"]:
					min = sys.maxsize
					if not alter_incomplete_items[colour].get(val):
						continue
					for panel in alter_incomplete_items[colour][val]:
						if alter_incomplete_items[colour][val][panel] < min:
							min = alter_incomplete_items[colour][val][panel]
					total_qty.setdefault(val, 0)
					total_qty[val] += min
					item["values"][val] += min
					for panel in alter_incomplete_items[colour][val]:
						alter_incomplete_items[colour][val][panel] -= min
			completed_items["total_qty"] = total_qty
			for item in incomplete_items["items"]:
				colour = item["attributes"][ipd_doc.packing_attribute]
				item["values"] = alter_incomplete_items[colour]
		else:
			stich_details = get_stich_details(ipd_doc)
			alter_incomplete_items = {}
			for item in incomplete_items["items"]:
				set_combination = update_if_string_instance(item["item_keys"])
				colour = set_combination["major_colour"]
				part = item["attributes"][ipd_doc.set_item_attribute]
				if alter_incomplete_items.get(colour):
					alter_incomplete_items[colour][part] = item["values"]
				else:
					alter_incomplete_items[colour] = {}
					alter_incomplete_items[colour][part] = item["values"]
			for item in cls_bundles:
				parts = _attribute_value(item.part).split(",")
				set_combination = update_if_string_instance(item.set_combination)
				major_part = set_combination["major_part"]
				major_colour = set_combination["major_colour"]
				d = {
					"major_colour": major_colour,
				}
				if set_combination.get("set_part"):
					major_part = set_combination["set_part"]
					major_colour = set_combination["set_colour"]
				d["major_part"] = major_part

				qty = item.quantity
				for part in parts:
					try:
						alter_incomplete_items[d["major_colour"]][d["major_part"]][
							_attribute_value(item.size)
						][part] += qty
					except KeyError, TypeError:
						secondary_part = stich_details[part]
						alter_incomplete_items[d["major_colour"]][secondary_part][
							_attribute_value(item.size)
						][part] += qty

			total_qty = completed_items["total_qty"]
			for item in completed_items["items"]:
				set_combination = update_if_string_instance(item["item_keys"])
				colour = set_combination["major_colour"]
				part = item["attributes"][ipd_doc.set_item_attribute]
				for val in item["values"]:
					min = sys.maxsize
					for panel in alter_incomplete_items[colour][part][val]:
						if alter_incomplete_items[colour][part][val][panel] < min:
							min = alter_incomplete_items[colour][part][val][panel]

					total_qty.setdefault(val, 0)
					total_qty[val] += min
					item["values"][val] += min
					for panel in alter_incomplete_items[colour][part][val]:
						alter_incomplete_items[colour][part][val][panel] -= min

			completed_items["total_qty"] = total_qty
			for item in incomplete_items["items"]:
				set_combination = update_if_string_instance(item["item_keys"])
				colour = set_combination["major_colour"]
				part = item["attributes"][ipd_doc.set_item_attribute]
				item["values"] = alter_incomplete_items[colour][part]

	return completed_items, incomplete_items


def _add_non_set_bundle(incomplete_by_colour, bundle):
	set_combination = update_if_string_instance(bundle.set_combination)
	values_by_size = incomplete_by_colour.get(set_combination["major_colour"])
	if not values_by_size:
		return
	size_values = values_by_size.get(_attribute_value(bundle.size))
	if not size_values:
		return
	for part in _attribute_value(bundle.part).split(","):
		if part in size_values:
			size_values[part] += bundle.quantity


def _add_set_bundle(incomplete_by_colour, bundle, stich_details):
	"""Rows are keyed by the set's major colour; a set-part bundle only switches the part."""
	set_combination = update_if_string_instance(bundle.set_combination)
	values_by_part = incomplete_by_colour[set_combination["major_colour"]]
	set_part = set_combination.get("set_part") or set_combination["major_part"]
	size = _attribute_value(bundle.size)
	for part in _attribute_value(bundle.part).split(","):
		try:
			values_by_part[set_part][size][part] += bundle.quantity
		except KeyError, TypeError:
			values_by_part[stich_details[part]][size][part] += bundle.quantity


@frappe.whitelist()
def get_cut_sheet_report(date, location):
	require_cutting_report_access()
	from essdee_yrp.essdee_yrp.doctype.sd_yrp_cutting_plan.sd_yrp_cutting_plan import (
		get_complete_incomplete_structure,
	)
	from essdee_yrp.essdee_yrp.doctype.sd_yrp_lot.sd_yrp_lot import fetch_order_item_details

	report_date = getdate(date)

	accessible_rows = _accessible_laysheets(
		{"bundle_generated_date": report_date},
		["name", "cutting_plan", "cutting_order"],
	)
	parent_rows = [
		{"cutting_plan": cutting_plan, "cutting_order": cutting_order}
		for cutting_plan, cutting_order in sorted(
			{(row.get("cutting_plan") or "", row.get("cutting_order") or "") for row in accessible_rows}
		)
	]

	report = []
	for parent_row in parent_rows:
		if parent_row["cutting_plan"]:
			parent_name = parent_row["cutting_plan"]
			cp_doc = frappe.get_doc("SD YRP Cutting Plan", parent_name)
			if not _can_read_doc(cp_doc):
				continue
			if cp_doc.version == "V1":
				frappe.throw("Can't get report for Cutting Plan Version V1")
			if location and cp_doc.cutting_location != location:
				continue
			item_details = fetch_order_item_details(cp_doc.items, cp_doc.production_detail)
			_completed, incomplete = get_complete_incomplete_structure(cp_doc.production_detail, item_details)
			incomplete_items = update_if_string_instance(incomplete)
			detail_doc = frappe.get_cached_doc("YRP Item Production Detail", cp_doc.production_detail)
			parent_item = cp_doc.item
			parent_lot = cp_doc.lot
			parent_location = cp_doc.cutting_location
			parent_field = "cutting_plan"
		elif parent_row["cutting_order"]:
			parent_name = parent_row["cutting_order"]
			co_doc = frappe.get_doc("SD YRP Cutting Order", parent_name)
			if not _can_read_doc(co_doc):
				continue
			if location and co_doc.cutting_location != location:
				continue
			incomplete_items = update_if_string_instance(co_doc.incomplete_items_json)
			detail_doc = frappe.get_cached_doc("SD YRP Cutting Order Detail", co_doc.cutting_order_detail)
			# Enrich CO structure to match CP format expected by Vue template
			attr_list = [detail_doc.packing_attribute]
			if detail_doc.is_set_item and detail_doc.set_item_attribute:
				attr_list.append(detail_doc.set_item_attribute)
			incomplete_items.setdefault("attributes", attr_list)
			incomplete_items.setdefault("primary_attribute", detail_doc.primary_attribute)
			for item in incomplete_items.get("items", []):
				item.setdefault("is_set_item", detail_doc.is_set_item)
				item.setdefault("set_attr", detail_doc.set_item_attribute if detail_doc.is_set_item else None)
				item.setdefault("pack_attr", detail_doc.packing_attribute)
				item.setdefault("major_attr_value", None)
				item.setdefault("primary_attribute", detail_doc.primary_attribute)
				if item.get("item_keys") is None:
					colour = item.get("attributes", {}).get(detail_doc.packing_attribute, "")
					item["item_keys"] = {"major_colour": colour}
			parent_item = co_doc.item
			parent_lot = ""
			parent_location = co_doc.cutting_location
			parent_field = "cutting_order"
		else:
			continue

		cls_list = [
			{"name": row["name"]}
			for row in accessible_rows
			if row.get(parent_field) == parent_name
		]

		cls_docs_by_cutter = {}
		for cls in cls_list:
			cls_doc = frappe.get_doc("SD YRP Cutting LaySheet", cls["name"])
			cls_docs_by_cutter.setdefault(cls_doc.cutter or "", []).append(cls_doc)

		items_list = []
		for cutter, cls_docs in sorted(cls_docs_by_cutter.items()):
			cutter_items = copy.deepcopy(incomplete_items)
			alter_incomplete_items = {}
			if not detail_doc.is_set_item:
				for item in cutter_items["items"]:
					colour = item["attributes"][detail_doc.packing_attribute]
					alter_incomplete_items[colour] = item["values"]
			else:
				for item in cutter_items["items"]:
					set_combination = update_if_string_instance(item["item_keys"])
					colour = set_combination["major_colour"]
					part = item["attributes"][detail_doc.set_item_attribute]
					alter_incomplete_items.setdefault(colour, {})[part] = item["values"]

			for cls_doc in cls_docs:
				if not detail_doc.is_set_item:
					for item in cls_doc.cutting_laysheet_bundles:
						_add_non_set_bundle(alter_incomplete_items, item)
				else:
					stich_details = get_stich_details(detail_doc)
					for item in cls_doc.cutting_laysheet_bundles:
						_add_set_bundle(alter_incomplete_items, item, stich_details)

			if not detail_doc.is_set_item:
				for item in cutter_items["items"]:
					colour = item["attributes"][detail_doc.packing_attribute]
					item["values"] = alter_incomplete_items[colour]
			else:
				for item in cutter_items["items"]:
					set_combination = update_if_string_instance(item["item_keys"])
					colour = set_combination["major_colour"]
					part = item["attributes"][detail_doc.set_item_attribute]
					item["values"] = alter_incomplete_items[colour][part]

			for item in cutter_items["items"]:
				item["cutter"] = cutter
				item["total_panel_qty"] = {}
				add_item = False
				for size in item["values"]:
					for panel in item["values"][size]:
						if item["values"][size][panel] > 0:
							add_item = True
							item["total_panel_qty"].setdefault(panel, 0)
							item["total_panel_qty"][panel] += item["values"][size][panel]
				if add_item:
					items_list.append(item)

		if len(items_list) == 0:
			continue

		report_items = copy.deepcopy(incomplete_items)
		report_items["items"] = items_list
		report_items["style_no"] = parent_item
		report_items["lot_no"] = parent_lot
		report_items["location"] = parent_location
		report.append(report_items)

	return report


def _lots_in_category(rows, category):
	names = list(dict.fromkeys(row.get("item") for row in rows if row.get("item")))
	categories = {}
	for offset in range(0, len(names), 500):
		categories.update({row.name: row.product_category for row in frappe.get_all(
			"Item", filters={"name": ["in", names[offset:offset + 500]]},
			fields=["name", "product_category"], limit_page_length=0,
		)})
	return [row for row in rows if (
		categories.get(row.get("item")) if row.get("item") else frappe.db.get_value("Item", row.get("item"), "product_category")
	) == category]


@frappe.whitelist()
def get_multiccr(open_status=None, lot_list=None, item_list=None, category=None, location=None):
	require_cutting_report_access()
	from essdee_yrp.essdee_yrp.doctype.sd_yrp_cutting_plan.sd_yrp_cutting_plan import (
		_get_recut_print_panel_details,
		build_ccr,
	)

	lot_list = update_if_string_instance(lot_list)
	item_list = update_if_string_instance(item_list)
	lot_filters = {"production_detail": ["is", "set"]}
	if lot_list:
		lot_filters["name"] = ["in", list(lot_list)]
	if item_list:
		lot_filters["item"] = ["in", list(item_list)]
	if open_status:
		lot_filters["status"] = open_status
	lot_rows = frappe.get_list(
		"SD YRP Lot",
		filters=lot_filters,
		fields=["name", "item"],
		limit_page_length=0,
	)
	if category:
		lot_rows = _lots_in_category(lot_rows, category)
	lot_data = {}
	output_lots = []
	output_items = []
	for lot in lot_rows:
		lot = lot["name"]
		cp_filters = {"lot": lot, "docstatus": 1}
		if location:
			cp_filters["cutting_location"] = location
		cp_list = frappe.get_list(
			"SD YRP Cutting Plan",
			filters=cp_filters,
			pluck="name",
			limit_page_length=0,
		)
		total_qty = 0
		panel_groups = []
		recut_rows = {}
		for cp in cp_list:
			if lot not in output_lots:
				output_lots.append(lot)
			cp_doc = frappe.get_doc("SD YRP Cutting Plan", cp)
			item_name = cp_doc.item
			lay_no = cp_doc.lay_no
			no_of_colours = cp_doc.no_of_colours
			completed = cp_doc.completed_items_json
			version = cp_doc.version
			production_detail = cp_doc.production_detail
			if item_name not in output_items:
				output_items.append(item_name)
			completed = [update_if_string_instance(completed)]
			for row in completed:
				if not row["is_set_item"]:
					for item in row["items"]:
						total = 0
						for size in item["values"]:
							total += item["values"][size]
						item["total_qty"] = total
						total_qty += total
				else:
					set_attribute = row.get("set_item_attr") or attribute_db.get_cached_value(
						"YRP Item Production Detail",
						production_detail,
						"set_item_attribute",
					)
					for part in row["Panel"]:
						for item in row["items"]:
							if item["attributes"][set_attribute] == part:
								total = 0
								for size in item["values"]:
									total += item["values"][size]
								item["total_qty"] = total
								total_qty += total
			cloth_details = attribute_db.get_all(
				"SD YRP Cutting Plan Cloth Detail",
				filters={
					"parent": cp,
					"parenttype": "SD YRP Cutting Plan",
					"parentfield": "cutting_plan_cloth_details",
				},
				fields=[
					"cloth_item_variant",
					"cloth_type",
					"dia",
					"colour",
					"required_weight",
					"weight",
					"used_weight",
					"balance_weight",
				],
			)
			lot_data = get_lot_data(
				lot, lot_data, cloth_details, completed, item_name, lay_no, no_of_colours, version, total_qty
			)
			ccr_data = build_ccr(cp_doc)
			panel_groups.extend(serialize_multiccr_panel_groups(cp, ccr_data))
			recut_details = (
				ccr_data.get("recut_details")
				if ccr_data
				else _get_recut_print_panel_details(cp_doc, "Recut")
			)
			merge_multiccr_recut_rows(recut_rows, recut_details)

		if lot in lot_data:
			lot_data[lot]["panel_groups"] = panel_groups
			lot_data[lot]["recut_summary"] = serialize_multiccr_recut_summary(recut_rows)

	item_data = get_item_data(lot_data)

	d = {
		"output_lots": output_lots,
		"output_items": output_items,
		"data": lot_data,
		"item_data": item_data,
	}
	return d


def serialize_multiccr_panel_groups(cutting_plan, ccr_data):
	"""Convert CCR marker data into JSON-safe, frontend-ready table groups."""

	if not ccr_data or not ccr_data.get("marker_data"):
		return []

	sizes = ccr_data.get("sizes") or []
	panel_groups = []
	for panels, marker_rows in ccr_data["marker_data"].items():
		rows = []
		totals = {
			"received_weight": 0,
			"used_weight": 0,
			"balance_weight": 0,
			"total_pieces": 0,
			"required_weight": 0,
			"sizes": {size: 0 for size in sizes},
		}

		for (colour, cloth_type), marker_row in marker_rows.items():
			total_pieces = flt(marker_row.get("total_pieces"))
			used_weight = flt(marker_row.get("used_weight"))
			required_weight = flt(marker_row.get("reqd_weight"))
			size_values = {
				size: flt((marker_row.get(size) or {}).get("bits")) for size in sizes
			}
			rows.append(
				{
					"colour": colour,
					"cloth_type": cloth_type,
					"received_weight": flt(marker_row.get("received_weight")),
					"used_weight": used_weight,
					"balance_weight": flt(marker_row.get("balance_weight")),
					"sizes": size_values,
					"total_pieces": total_pieces,
					"piece_weight": used_weight / total_pieces if total_pieces else 0,
					"required_weight": required_weight,
				}
			)

			totals["received_weight"] += flt(marker_row.get("received_weight"))
			totals["used_weight"] += used_weight
			totals["balance_weight"] += flt(marker_row.get("balance_weight"))
			totals["total_pieces"] += total_pieces
			totals["required_weight"] += required_weight
			for size in sizes:
				totals["sizes"][size] += size_values[size]

		if not rows:
			continue
		totals["piece_weight"] = (
			totals["used_weight"] / totals["total_pieces"] if totals["total_pieces"] else 0
		)
		totals["required_weight"] /= len(rows)
		panel_groups.append(
			{
				"cutting_plan": cutting_plan,
				"panels": panels,
				"sizes": sizes,
				"rows": rows,
				"totals": totals,
			}
		)

	return panel_groups


def merge_multiccr_recut_rows(target, recut_details):
	"""Merge Cutting Plan recut rows into a lot-wise summary."""

	for row in (recut_details or {}).values():
		key = (row.get("cloth_type"), row.get("colour"), row.get("dia"), row.get("shade"))
		target.setdefault(
			key,
			{
				"cloth_type": row.get("cloth_type"),
				"colour": row.get("colour"),
				"dia": row.get("dia"),
				"shade": row.get("shade"),
				"weight": 0,
				"no_of_rolls": 0,
			},
		)
		target[key]["weight"] += flt(row.get("weight"))
		target[key]["no_of_rolls"] += flt(row.get("no_of_rolls"))


def serialize_multiccr_recut_summary(recut_rows):
	rows = list(recut_rows.values())
	return {
		"rows": rows,
		"totals": {
			"weight": sum(row["weight"] for row in rows),
			"no_of_rolls": sum(row["no_of_rolls"] for row in rows),
		},
	}


def get_item_data(lot_data):
	item_data = {}
	lot_details = copy.deepcopy(lot_data)
	for lot in lot_details:
		item_name = lot_details[lot]["item"]
		if item_name not in item_data:
			item_data[item_name] = {
				"completed_json": lot_details[lot]["completed_json"],
				"total_qty": lot_details[lot]["total_qty"],
				"cloth_details": lot_details[lot]["cloth_details"],
				"cloth_total": lot_details[lot]["cloth_total"],
				"piece_weight_by_colour": {},
				"required_weight_by_colour": {},
			}
		else:
			item_data[item_name]["total_qty"] += lot_details[lot]["total_qty"]
			d = {}
			old_details = item_data[item_name]["cloth_details"]
			for row in old_details:
				key = (row["cloth_item_variant"], row["cloth_type"])
				d[key] = row

			for row in lot_details[lot]["cloth_details"]:
				key = (row["cloth_item_variant"], row["cloth_type"])
				if key in d:
					d[key]["used_weight"] += row["used_weight"]
					d[key]["weight"] += row["weight"]
					d[key]["required_weight"] += row["required_weight"]
				else:
					d[key] = row
			item_data[item_name]["cloth_total"]["balance"] = 0
			item_data[item_name]["cloth_total"]["received"] = 0
			item_data[item_name]["cloth_total"]["used"] = 0
			item_data[item_name]["cloth_total"]["required"] = 0
			for key in d:
				row = d[key]
				row["balance_weight"] = round(row["weight"] - row["used_weight"], 3)
				item_data[item_name]["cloth_total"]["balance"] += row["balance_weight"]
				item_data[item_name]["cloth_total"]["received"] += row["weight"]
				item_data[item_name]["cloth_total"]["used"] += row["used_weight"]
				item_data[item_name]["cloth_total"]["required"] += row["required_weight"]

			item_data[item_name]["cloth_details"] = list(d.values())

			old_json = item_data[item_name]["completed_json"][0]
			new_json = lot_details[lot]["completed_json"][0]
			old_items = {
				(
					json.dumps(item.get("attributes") or {}, sort_keys=True),
					json.dumps(item.get("item_keys") or {}, sort_keys=True),
				): item
				for item in old_json["items"]
			}
			for new_item in new_json["items"]:
				key = (
					json.dumps(new_item.get("attributes") or {}, sort_keys=True),
					json.dumps(new_item.get("item_keys") or {}, sort_keys=True),
				)
				old_item = old_items.get(key)
				if old_item is None:
					old_item = copy.deepcopy(new_item)
					old_json["items"].append(old_item)
					old_items[key] = old_item
				else:
					for size, quantity in new_item["values"].items():
						old_item["values"][size] = old_item["values"].get(size, 0) + quantity
				old_item["total_qty"] = sum(old_item["values"].values())

			for size in new_json["total_qty"]:
				old_json["total_qty"][size] = old_json["total_qty"].get(size, 0) + new_json["total_qty"][size]

			item_data[item_name]["completed_json"] = [old_json]

		for group in lot_details[lot].get("panel_groups") or []:
			for row in group.get("rows") or []:
				colour = row.get("colour")
				if not colour:
					continue
				colour_totals = item_data[item_name]["piece_weight_by_colour"].setdefault(
					colour, {"used_weight": 0, "total_pieces": 0}
				)
				colour_totals["used_weight"] += flt(row.get("used_weight"))
				colour_totals["total_pieces"] += flt(row.get("total_pieces"))

				required_weight = flt(row.get("required_weight"))
				total_pieces = flt(row.get("total_pieces"))
				if required_weight and total_pieces:
					required_totals = item_data[item_name]["required_weight_by_colour"].setdefault(
						colour, {"weighted_weight": 0, "total_pieces": 0}
					)
					required_totals["weighted_weight"] += required_weight * total_pieces
					required_totals["total_pieces"] += total_pieces

	for item in item_data.values():
		item["average_piece_weight_by_colour"] = {
			colour: totals["used_weight"] / totals["total_pieces"]
			for colour, totals in item.pop("piece_weight_by_colour").items()
			if totals["total_pieces"]
		}
		item["average_required_weight_by_colour"] = {
			colour: totals["weighted_weight"] / totals["total_pieces"]
			for colour, totals in item.pop("required_weight_by_colour").items()
			if totals["total_pieces"]
		}

	return item_data


def get_lot_data(
	lot, lot_data, cloth_details, completed, item_name, lay_no, no_of_colours, version, total_qty
):
	cloth_total = {
		"required": 0,
		"used": 0,
		"balance": 0,
		"received": 0,
	}
	if lot in lot_data:
		old_cloth_details = lot_data[lot]["cloth_details"]
		for row1 in old_cloth_details:
			for row2 in cloth_details:
				if row1["cloth_item_variant"] == row2["cloth_item_variant"]:
					row1["used_weight"] += row2["used_weight"]
					row1["required_weight"] += row2["required_weight"]
					row1["weight"] += row2["weight"]

		for row1 in old_cloth_details:
			row1["balance_weight"] = round(row1["weight"] - row1["used_weight"], 3)
			cloth_total["balance"] += row1["balance_weight"]
			cloth_total["received"] += row1["weight"]
			cloth_total["used"] += row1["used_weight"]
			cloth_total["required"] += row1["required_weight"]

		lot_data[lot]["cloth_total"] = cloth_total
		lot_data[lot]["cloth_details"] = old_cloth_details

		old_completed = lot_data[lot]["completed_json"]
		for row1, row2 in zip(old_completed, completed, strict=False):
			for item1, item2 in zip(row1["items"], row2["items"], strict=False):
				for size1, size2 in zip(item1["values"], item2["values"], strict=False):
					item1["values"][size1] += item2["values"][size2]
				item1["total_qty"] += item2["total_qty"]
		lot_data[lot]["completed_json"] = old_completed
	else:
		for row in cloth_details:
			cloth_total["required"] += row["required_weight"]
			cloth_total["used"] += row["used_weight"]
			cloth_total["balance"] += row["balance_weight"]
			cloth_total["received"] += row["weight"]

		lot_data[lot] = {
			"item": item_name,
			"lay_no": lay_no,
			"no_of_colours": no_of_colours,
			"completed_json": completed,
			"version": version,
			"total_qty": total_qty,
			"cloth_details": cloth_details,
			"cloth_total": cloth_total,
		}
	return lot_data
