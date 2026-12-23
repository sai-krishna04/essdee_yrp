import frappe
from frappe import _
from frappe.utils import escape_html, flt

from essdee_yrp.cutting.simple import summary
from essdee_yrp.cutting.simple.config import as_system_user, check_simple_user, get_simple_work_order

QTY_PRECISION = 3


@frappe.whitelist()
def close_simple_cutting(work_order, fabric_remaining=None, fabric_used=None):
	"""Record the remaining fabric stock per deliverable, calculate usage, then close the cutting Work Order."""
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
		rows = get_used_rows(summary.get_close_rows(lot, row), frappe.parse_json(payload) or [])
		release_unused_fabric(wo.name, rows)
		add_close_comment(wo.name, rows)
		status = close(wo.name)
	return {"status": status, "lot": get_simple_lot(lot)}


def get_used_rows(close_rows, fabric_entries):
	entries = {row.get("deliverable_row"): row for row in fabric_entries}
	for row in close_rows:
		entry = entries.get(row["deliverable_row"]) or {}
		remaining_value = entry.get("remaining")
		used_value = entry.get("used")
		if remaining_value not in (None, ""):
			remaining = flt(remaining_value, QTY_PRECISION)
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
			row["remaining"] = remaining
			written_off = flt(row["balance_at_unit"] - remaining, QTY_PRECISION)
			row["used"] = flt(flt(row["used_in_entries"], 6) + written_off, 6)
		elif used_value not in (None, ""):
			row["used"] = flt(used_value, QTY_PRECISION)
			row["remaining"] = flt(
				row["used_in_entries"] + row["balance_at_unit"] - row["used"], QTY_PRECISION
			)
		else:
			row["remaining"] = 0.0
			row["used"] = flt(
				flt(row["used_in_entries"], 6) + flt(row["balance_at_unit"], QTY_PRECISION), 6
			)
		if row["used"] + 0.0005 < row["used_in_entries"]:
			frappe.throw(
				_("{0}: Fabric used {1} is below the {2} already used in entries.").format(
					row["item_variant"], row["used"], row["used_in_entries"]
				)
			)
	return close_rows


def release_unused_fabric(work_order, rows):
	"""Raise pending by the fabric not used, as a return GRN does, so the close writes off only real usage."""
	for row in rows:
		pending, delivered = frappe.db.get_value(
			"YRP Work Order Deliverables", row["deliverable_row"], ["pending_quantity", "qty"]
		)
		new_pending = flt(pending) + row["delivered"] - row["used"]
		if new_pending < -0.0005 or new_pending > flt(delivered) + 0.0005:
			frappe.throw(
				_("{0}: Fabric used {1} does not fit the delivered quantity.").format(
					row["item_variant"], row["used"]
				)
			)
		frappe.db.set_value(
			"YRP Work Order Deliverables", row["deliverable_row"], "pending_quantity", flt(new_pending, 6)
		)


def add_close_comment(work_order, rows):
	lines = "".join(
		f"<tr><td>{escape_html(row['item_variant'])}</td><td>{row['delivered']}</td><td>{row['used_in_entries']}</td>"
		f"<td>{row['balance_at_unit']}</td><td>{row['remaining']}</td><td>{flt(row['used'], QTY_PRECISION)}</td></tr>"
		for row in rows
	)
	frappe.get_doc("YRP Work Order", work_order).add_comment(
		"Comment",
		"<b>Close Cutting</b><table><tr><th>Fabric</th><th>Delivered</th><th>Used in entries</th>"
		f"<th>Balance at unit</th><th>Remaining stock</th><th>Fabric used</th></tr>{lines}</table>",
	)


def close(work_order):
	"""Close directly; the unit's close needs no Close Request approval."""
	from essdee_yrp.work_order_close import close_work_order

	return close_work_order(work_order, sd_close_reason="NA")["status"]
