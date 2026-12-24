import frappe
from frappe import _
from frappe.utils import flt, nowdate, nowtime
from yrp.stock.dimensions import get_dimension_fieldnames
from yrp.yrp.doctype.yrp_delivery_challan.yrp_delivery_challan import _get_warehouse_for_supplier

from essdee_yrp.cutting.simple.secondary_uom import (
	apply_managed_secondary_to_row,
	format_secondary_entries,
	get_bucket_secondary_balances,
	get_managed_secondary_rule,
	sum_secondary_entries,
)
from essdee_yrp.secondary_uom.rule import set_secondary_quantities

QTY_PRECISION = 6
DISPLAY_PRECISION = 3


@frappe.whitelist()
def get_supplier_warehouse(supplier):
	"""Return the active Warehouse for a Supplier location."""
	if not supplier:
		return {"supplier": "", "warehouse": ""}
	frappe.get_doc("Supplier", supplier).check_permission("read")
	warehouse = _get_warehouse_for_supplier(supplier)
	if not warehouse:
		frappe.throw(_("No active Warehouse found for supplier {0}.").format(supplier))
	return {"supplier": supplier, "warehouse": warehouse}


def parse_lots(lots):
	if not lots:
		frappe.throw(_("Select at least one lot."))
	parsed = frappe.parse_json(lots) if isinstance(lots, str) else lots
	if not isinstance(parsed, list | tuple | set):
		frappe.throw(_("Select at least one lot."))
	unique_lots = list(dict.fromkeys(str(lot).strip() for lot in parsed if lot and str(lot).strip()))
	if not unique_lots:
		frappe.throw(_("Select at least one lot."))
	return unique_lots


def query_positive_lot_stock(warehouse, lots, item=None):
	"""Live positive stock buckets at `warehouse` for `lots`, grouped by item and stock dimensions."""
	dim_fields = get_dimension_fieldnames()
	if "lot" not in dim_fields:
		frappe.throw(_("Lot stock dimension is not configured."))
	group_cols = ["item", *[f"`{field}`" for field in dim_fields]]
	group_sql = ", ".join(group_cols)
	conditions = ["warehouse = %(warehouse)s", "lot IN %(lots)s", "is_cancelled = 0"]
	params = {"warehouse": warehouse, "lots": tuple(lots)}
	if item:
		conditions.append("item = %(item)s")
		params["item"] = item
	rows = frappe.db.sql(
		f"""
		SELECT {group_sql}, SUM(qty) AS qty, MAX(uom) AS uom
		FROM `tabYRP Stock Ledger Entry`
		WHERE {' AND '.join(conditions)}
		GROUP BY {group_sql}
		HAVING ROUND(SUM(qty), 6) > 0
		ORDER BY item ASC, lot ASC
		""",
		params,
		as_dict=True,
	)
	for row in rows:
		row["warehouse"] = warehouse
		row["qty"] = flt(row.qty, QTY_PRECISION)
		stock_uom = frappe.get_cached_value("Item", row.item, "stock_uom")
		row["uom"] = stock_uom or row.uom
		rule = get_managed_secondary_rule(row.item)
		extra_dims = {
			field: row.get(field)
			for field in dim_fields
			if field not in ("lot", "received_type") and row.get(field) is not None
		}
		balances = (
			get_bucket_secondary_balances(
				row.item,
				warehouse,
				lot=row.get("lot"),
				received_type=row.get("received_type"),
				extra_dimensions=extra_dims,
			)
			if rule
			else []
		)
		row["secondary_uoms"] = rule
		row["secondary_balances"] = balances
		row["secondary_balance_display"] = format_secondary_entries(balances)
	return rows


def summarize_reducible_items(rows):
	"""Group positive stock rows into selectable item summaries sorted by item code."""
	by_item = {}
	for row in rows:
		item = row["item"]
		entry = by_item.setdefault(
			item,
			{
				"item": item,
				"parent_item": row.get("parent_item") or item,
				"item_name": row.get("item_name") or item,
				"uom": row.get("uom") or "",
				"total_qty": 0.0,
				"lots": set(),
				"secondary_uoms": row.get("secondary_uoms"),
				"_secondary_lists": [],
			},
		)
		entry["total_qty"] = flt(entry["total_qty"] + flt(row["qty"]), DISPLAY_PRECISION)
		if row.get("lot"):
			entry["lots"].add(row["lot"])
		if row.get("secondary_balances"):
			entry["_secondary_lists"].append(row["secondary_balances"])
	items = []
	for entry in by_item.values():
		lots = sorted(entry.pop("lots"))
		sec_rule = entry.pop("secondary_uoms", None)
		sec_totals = sum_secondary_entries(entry.pop("_secondary_lists"))
		summary = {**entry, "lots": lots, "lot_count": len(lots)}
		if sec_rule:
			summary["secondary_uoms"] = sec_rule
			summary["secondary_totals"] = sec_totals
			summary["secondary_total_display"] = format_secondary_entries(sec_totals)
		items.append(summary)
	return sorted(items, key=lambda row: row["item"])


@frappe.whitelist()
def get_reducible_items(warehouse, lots):
	"""Items with positive stock across `lots` at `warehouse`, plus per-lot rows for the Reduce Stock popup."""
	frappe.has_permission("YRP Stock Ledger Entry", "read", throw=True)
	if not warehouse or not frappe.db.exists("Warehouse", warehouse):
		frappe.throw(_("Select a valid Supplier Location or Warehouse."))
	selected_lots = parse_lots(lots)
	rows = query_positive_lot_stock(warehouse, selected_lots)
	for row in rows:
		meta = frappe.get_cached_value("Item", row["item"], ["variant_of", "item_name"], as_dict=True) or {}
		row["parent_item"] = meta.get("variant_of") or row["item"]
		row["item_name"] = meta.get("item_name") or row["item"]
	return {
		"warehouse": warehouse,
		"lots": selected_lots,
		"items": summarize_reducible_items(rows),
		"rows": rows,
	}


def build_stock_update_rows(rows, dim_fields, secondary_overrides=None):
	"""Convert live positive SLE rows into YRP Stock Update Detail dicts that zero out each bucket."""
	overrides = {}
	for entry in frappe.parse_json(secondary_overrides) or [] if isinstance(secondary_overrides, str | list) else []:
		if not isinstance(entry, dict):
			continue
		key = (entry.get("lot") or "", entry.get("received_type") or "")
		overrides[key] = entry.get("secondary_quantities")
	details = []
	for row in rows:
		qty = flt(row["qty"], QTY_PRECISION)
		if qty <= 0:
			continue
		detail = {
			"item_variant": row["item"],
			"uom": row["uom"],
			"update_diff_qty": qty,
		}
		for field in dim_fields:
			detail[field] = row.get(field)
		if row.get("secondary_uoms"):
			key = (row.get("lot") or "", row.get("received_type") or "")
			entered = apply_managed_secondary_to_row(detail, overrides.get(key), row["item"])
			if not entered:
				positive = [entry for entry in (row.get("secondary_balances") or []) if flt(entry.get("qty")) > 0]
				if positive:
					set_secondary_quantities(detail, positive)
		details.append(detail)
	return details


@frappe.whitelist(methods=["POST"])
def reduce_lot_stock(warehouse, lots, item, supplier=None, comments=None, secondary_quantities=None):
	"""Reduce stock of `item` to zero across all selected `lots` at `warehouse` via YRP Stock Update."""
	frappe.has_permission("YRP Stock Update", "create", throw=True)
	frappe.has_permission("YRP Stock Update", "submit", throw=True)
	if not warehouse or not frappe.db.exists("Warehouse", warehouse):
		frappe.throw(_("Select a valid Supplier Location or Warehouse."))
	if not item or not frappe.db.exists("Item", item):
		frappe.throw(_("Select a valid Item."))
	selected_lots = parse_lots(lots)
	dim_fields = get_dimension_fieldnames()
	rows = query_positive_lot_stock(warehouse, selected_lots, item=item)
	details = build_stock_update_rows(rows, dim_fields, secondary_overrides=secondary_quantities)
	if not details:
		frappe.throw(
			_("No positive stock found for {0} in the selected lots at {1}.").format(item, warehouse)
		)
	affected_lots = sorted({row["lot"] for row in rows if row.get("lot")})
	total_qty = flt(sum(flt(row["update_diff_qty"]) for row in details), DISPLAY_PRECISION)
	uom = details[0]["uom"]
	resolved_supplier = supplier or frappe.db.get_value("Warehouse", warehouse, "supplier")
	note = (comments or "").strip() or _("Reduced {0} to zero across lots: {1}").format(
		item, ", ".join(affected_lots)
	)
	doc = frappe.new_doc("YRP Stock Update")
	doc.update(
		{
			"warehouse": warehouse,
			"supplier": resolved_supplier,
			"update_type": "Reduce",
			"posting_date": nowdate(),
			"posting_time": nowtime(),
			"comments": note,
		}
	)
	doc.set("stock_update_details", details)
	doc.insert()
	doc.submit()
	return {
		"stock_update": doc.name,
		"warehouse": warehouse,
		"item": item,
		"lots": affected_lots,
		"total_qty": total_qty,
		"uom": uom,
		"rows_reduced": len(details),
	}
