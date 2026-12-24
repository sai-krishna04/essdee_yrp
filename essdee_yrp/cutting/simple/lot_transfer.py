import frappe
from frappe import _
from frappe.utils import flt, nowdate, nowtime

from essdee_yrp.cutting.simple import summary
from essdee_yrp.cutting.simple.config import as_system_user, check_simple_user
from essdee_yrp.cutting.simple.secondary_uom import (
	apply_managed_secondary_to_row,
	get_bucket_secondary_balances,
	get_managed_secondary_rule,
)
from essdee_yrp.secondary_uom.rule import set_secondary_quantities


@frappe.whitelist()
def make_lot_transfer(lot, to_lot, rows):
	"""Move leftover fabric of the lot to another lot; only the qty comes from the browser."""
	from essdee_yrp.cutting.simple.lot_workspace import get_lot_work_orders, get_simple_lot

	check_simple_user()
	work_orders = get_lot_work_orders(lot)
	if not to_lot or not frappe.db.exists("SD YRP Lot", to_lot):
		frappe.throw(_("Select the To Lot."))
	if to_lot == lot:
		frappe.throw(_("To Lot must be a different lot."))
	with as_system_user() as user:
		items = get_transfer_items(lot, to_lot, work_orders, frappe.parse_json(rows) or [])
		doc = frappe.new_doc("SD YRP Lot Transfer")
		doc.update(
			{
				"posting_date": nowdate(),
				"posting_time": nowtime(),
				"comments": _("Simple Cutting leftover of {0}").format(lot),
			}
		)
		doc.set("items", items)
		doc.insert()
		doc.submit()
		frappe.db.set_value(doc.doctype, doc.name, "owner", user, update_modified=False)
	return {"name": doc.name, "lot": get_simple_lot(lot)}


def get_transfer_items(lot, to_lot, work_orders, rows):
	stock = {
		(row.item, row.warehouse, row.received_type): row
		for row in summary.get_fabric_stock(lot, work_orders)
	}
	items = []
	for row in rows:
		source = stock.get((row.get("item"), row.get("warehouse"), row.get("received_type")))
		qty = flt(row.get("qty"), 3)
		if not source or qty <= 0:
			continue
		item_row = {
			"item": source.item,
			"from_lot": lot,
			"to_lot": to_lot,
			"warehouse": source.warehouse,
			"received_type": source.received_type,
			"qty": qty,
			"uom": source.uom,
		}
		if get_managed_secondary_rule(source.item):
			entered = apply_managed_secondary_to_row(
				item_row, row.get("secondary_quantities"), source.item
			)
			if not entered:
				balances = get_bucket_secondary_balances(
					source.item,
					source.warehouse,
					lot=lot,
					received_type=source.received_type,
				)
				positive = [entry for entry in balances if flt(entry.get("qty")) > 0]
				if positive:
					share = min(qty / flt(source.qty), 1.0) if flt(source.qty) > 0 else 1.0
					scaled = [{"uom": entry["uom"], "qty": flt(entry["qty"] * share, 3)} for entry in positive]
					set_secondary_quantities(item_row, scaled)
		items.append(item_row)
	if not items:
		frappe.throw(_("Enter a quantity for at least one fabric in the lot."))
	return items
