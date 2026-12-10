import frappe
from frappe import _
from frappe.utils import escape_html, flt
from yrp.yrp.doctype.yrp_work_order.yrp_work_order import _is_wo_close_manager

from essdee_yrp.cutting.simple import summary
from essdee_yrp.cutting.simple.config import as_system_user, check_simple_user, get_simple_work_order

QTY_PRECISION = 3


@frappe.whitelist()
def close_simple_cutting(work_order, fabric_used):
	"""Record the total fabric used per deliverable, then close the cutting Work Order."""
	from essdee_yrp.cutting.simple.lot_workspace import get_lot_work_orders, get_simple_lot

	check_simple_user()
	lot = frappe.db.get_value("YRP Work Order", work_order, "lot")
	wo = get_simple_work_order(lot, work_order)
	if wo.open_status != "Open":
		frappe.throw(_("Work Order {0} is {1}.").format(wo.name, wo.open_status))
	frappe.db.sql("SELECT name FROM `tabYRP Work Order` WHERE name = %s FOR UPDATE", (wo.name,))
	is_manager = _is_wo_close_manager()
	row = next(row for row in get_lot_work_orders(lot) if row.name == wo.name)
	with as_system_user():
		rows = get_used_rows(summary.get_close_rows(lot, row), frappe.parse_json(fabric_used) or [])
		release_unused_fabric(wo.name, rows)
		add_close_comment(wo.name, rows)
		status = close(wo.name, is_manager)
	return {"status": status, "lot": get_simple_lot(lot)}


def get_used_rows(close_rows, fabric_used):
	used = {row.get("deliverable_row"): row.get("used") for row in fabric_used}
	for row in close_rows:
		value = used.get(row["deliverable_row"])
		row["used"] = flt(
			value if value not in (None, "") else row["used_in_entries"] + row["balance_at_unit"],
			QTY_PRECISION,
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
		f"<td>{row['balance_at_unit']}</td><td>{row['used']}</td></tr>"
		for row in rows
	)
	frappe.get_doc("YRP Work Order", work_order).add_comment(
		"Comment",
		"<b>Close Cutting</b><table><tr><th>Fabric</th><th>Delivered</th><th>Used in entries</th>"
		f"<th>Balance at unit</th><th>Fabric used</th></tr>{lines}</table>",
	)


def close(work_order, is_manager):
	if is_manager:
		from essdee_yrp.work_order_close import close_work_order

		return close_work_order(work_order, sd_close_reason="NA")["status"]
	doc = frappe.get_doc("YRP Work Order", work_order)
	doc.open_status = "Close Request"
	doc.sd_close_reason = "NA"
	doc.save(ignore_permissions=True)
	return doc.open_status
