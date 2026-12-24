import frappe
from frappe import _
from frappe.utils import cint, escape_html, flt

from essdee_yrp.cutting.simple import summary
from essdee_yrp.cutting.simple.config import as_system_user, check_simple_user, get_simple_work_order
from essdee_yrp.cutting.simple.secondary_uom import extract_managed_secondary_entries, format_secondary_entries

QTY_PRECISION = 3


@frappe.whitelist()
def close_simple_cutting(work_order, fabric_remaining=None, fabric_used=None):
	"""Close the cutting Work Order using the standard Work Order close flow.

	For each fabric deliverable, only `balance_at_unit - remaining` is written off and
	allocated into GRN valuation; `remaining` (and any entered remaining Manage Stock
	secondary UOM quantities) stay in the cutting unit. Whenever any deliverable keeps
	remaining stock, `no_stock_reduce` (read-only) is checked on the Work Order.
	"""
	from essdee_yrp.cutting.simple.lot_workspace import get_lot_work_orders, get_simple_lot

	check_simple_user()
	lot = frappe.db.get_value("YRP Work Order", work_order, "lot")
	wo = get_simple_work_order(lot, work_order)
	if wo.open_status != "Open":
		frappe.throw(_("Work Order {0} is {1}.").format(wo.name, wo.open_status))
	frappe.db.sql("SELECT name FROM `tabYRP Work Order` WHERE name = %s FOR UPDATE", (wo.name,))
	row = next(row for row in get_lot_work_orders(lot) if row.name == wo.name)
	payload = fabric_remaining if fabric_remaining is not None else fabric_used
	with as_system_user():
		rows = get_remaining_rows(summary.get_close_rows(lot, row), frappe.parse_json(payload) or [])
		keep_remaining_by_row = {
			r["deliverable_row"]: flt(r["remaining"], QTY_PRECISION)
			for r in rows
			if flt(r["remaining"], QTY_PRECISION) > 0
		}
		keep_secondary_by_row = {
			r["deliverable_row"]: {entry["uom"]: flt(entry["qty"], QTY_PRECISION) for entry in r["remaining_secondary"]}
			for r in rows
			if r.get("remaining_secondary")
		}
		no_stock_reduce = 1 if (keep_remaining_by_row or keep_secondary_by_row) else 0
		add_close_comment(wo.name, rows, no_stock_reduce=no_stock_reduce)
		status = close(
			wo.name,
			no_stock_reduce=no_stock_reduce,
			keep_remaining_by_row=keep_remaining_by_row or None,
			keep_secondary_by_row=keep_secondary_by_row or None,
		)
	return {"status": status, "no_stock_reduce": no_stock_reduce, "lot": get_simple_lot(lot)}


def get_remaining_rows(close_rows, fabric_entries):
	entries = {row.get("deliverable_row"): row for row in fabric_entries}
	for row in close_rows:
		entry = entries.get(row["deliverable_row"]) or {}
		remaining_value = entry.get("remaining")
		used_value = entry.get("used")
		if remaining_value not in (None, ""):
			remaining = flt(remaining_value, QTY_PRECISION)
		elif used_value not in (None, ""):
			remaining = flt(
				flt(row["used_in_entries"]) + flt(row["balance_at_unit"]) - flt(used_value, QTY_PRECISION),
				QTY_PRECISION,
			)
		else:
			remaining = 0.0
		if remaining < -0.0005:
			frappe.throw(
				_("{0}: Remaining stock {1} cannot be negative.").format(row["item_variant"], remaining)
			)
		if remaining > flt(row["balance_at_unit"]) + 0.0005:
			frappe.throw(
				_("{0}: Remaining stock {1} exceeds the {2} balance at unit.").format(
					row["item_variant"], remaining, row["balance_at_unit"]
				)
			)
		row["remaining"] = max(remaining, 0.0)
		row["written_off"] = max(flt(row["balance_at_unit"] - row["remaining"], QTY_PRECISION), 0.0)
		row["used"] = flt(flt(row["used_in_entries"], 6) + row["written_off"], 6)

		sec_balances = {
			item["uom"]: flt(item["qty"], QTY_PRECISION)
			for item in (row.get("secondary_balances") or [])
		}
		sec_entries = extract_managed_secondary_entries(
			entry.get("secondary_quantities"), row["item_variant"]
		)
		remaining_secondary = []
		for sec in sec_entries:
			uom = sec["uom"]
			sec_qty = flt(sec["qty"], QTY_PRECISION)
			sec_bal = sec_balances.get(uom, 0.0)
			if sec_qty < -0.0005:
				frappe.throw(
					_("{0}: Remaining {1} {2} cannot be negative.").format(row["item_variant"], uom, sec_qty)
				)
			if sec_qty > sec_bal + 0.0005:
				frappe.throw(
					_("{0}: Remaining {1} {2} exceeds the {3} {1} balance at unit.").format(
						row["item_variant"], uom, sec_qty, sec_bal
					)
				)
			if sec_qty > 0:
				remaining_secondary.append({"uom": uom, "qty": sec_qty})
		row["remaining_secondary"] = remaining_secondary
	return close_rows


def add_close_comment(work_order, rows, no_stock_reduce=0):
	skip = bool(cint(no_stock_reduce))
	lines = []
	for row in rows:
		sec_kept = format_secondary_entries(row.get("remaining_secondary"))
		kept_text = f"{flt(row['remaining'], QTY_PRECISION)}" + (f" ({escape_html(sec_kept)})" if sec_kept else "")
		lines.append(
			f"<tr><td>{escape_html(row['item_variant'])}</td><td>{row['delivered']}</td><td>{row['used_in_entries']}</td>"
			f"<td>{row['balance_at_unit']}</td><td>{row['remaining']}</td>"
			f"<td>{flt(row['written_off'], QTY_PRECISION)}</td>"
			f"<td>{kept_text}</td></tr>"
		)
	mode = (
		"No Stock Reduce (remaining stock kept in unit; only consumed balance valued to GRNs)"
		if skip
		else "Standard Close (full balance written off to GRN items)"
	)
	frappe.get_doc("YRP Work Order", work_order).add_comment(
		"Comment",
		f"<b>Close Cutting</b> — {escape_html(mode)}<table><tr><th>Fabric</th><th>Delivered</th>"
		f"<th>Used in entries</th><th>Balance at unit</th><th>Remaining stock</th>"
		f"<th>Written off</th><th>Kept in unit</th></tr>{''.join(lines)}</table>",
	)


def close(work_order, no_stock_reduce=0, keep_remaining_by_row=None, keep_secondary_by_row=None):
	"""Close directly; the unit's close needs no Close Request approval."""
	from essdee_yrp.work_order_close import close_work_order

	return close_work_order(
		work_order,
		sd_close_reason="NA",
		no_stock_reduce=no_stock_reduce,
		keep_remaining_by_row=keep_remaining_by_row,
		keep_secondary_by_row=keep_secondary_by_row,
	)["status"]
