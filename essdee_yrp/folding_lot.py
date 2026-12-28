"""Folding Lot rules: role-gated Lots whose Work Orders carry manual rows without an IPD."""

import frappe
from frappe import _
from frappe.utils import flt
from yrp.yrp.doctype.yrp_item.yrp_item import get_parent_item

FOLDING_LOT_ROLE = "Folding Lot Manager"
QTY_TOLERANCE = 1e-6


def get_folding_lot_role() -> str | None:
	return frappe.db.get_single_value("SD YRP MRP Settings", "folding_lot_role")


def has_folding_lot_role(user: str | None = None) -> bool:
	role = get_folding_lot_role()
	return bool(role and role in frappe.get_roles(user or frappe.session.user))


def is_folding_lot(lot: str | None) -> bool:
	return bool(lot and frappe.db.get_value("SD YRP Lot", lot, "is_folding_lot"))


def check_folding_lot_role(message: str) -> None:
	if not has_folding_lot_role():
		role = get_folding_lot_role() or _("(not configured in MRP Settings)")
		frappe.throw(_("{0} Required role: {1}.").format(message, role), frappe.PermissionError)


def validate_lot(doc) -> None:
	"""Only the configured role may set or clear the Folding Lot flag."""
	changed = bool(doc.get("is_folding_lot")) if doc.is_new() else doc.has_value_changed("is_folding_lot")
	if changed:
		check_folding_lot_role(_("You are not allowed to change Folding Lot."))


def validate_work_order(doc) -> None:
	"""Folding Work Orders keep the user's manual rows and never link an IPD."""
	if not is_folding_lot(doc.get("lot")):
		return
	doc.production_detail = None
	if not doc.get("item"):
		doc.item = get_work_order_item(doc)


def validate_work_order_submit(doc) -> None:
	if is_folding_lot(doc.get("lot")):
		check_folding_lot_role(
			_("Only Folding Lot users can submit Work Orders for Folding Lot {0}.").format(doc.lot)
		)


def get_work_order_item(doc) -> str | None:
	"""The parent Item of the first receivable (or deliverable) row."""
	for row in (doc.get("receivables") or []) + (doc.get("deliverables") or []):
		if row.get("item_variant"):
			return get_parent_item(row.item_variant) or row.item_variant
	return None


def get_folding_excess_percentage(work_order) -> float:
	"""Allowed excess % for a Folding Lot Work Order's process."""
	process = work_order.get("process_name")
	if not process:
		return 0.0
	wo_excess = flt(frappe.get_cached_value("YRP Process", process, "wo_excess_allowed_percentage"))
	default_excess = flt(frappe.get_cached_value("YRP Process", process, "default_excess"))
	return max(wo_excess, default_excess, 0.0)


def _scale_folding_rows(rows: list[dict], required_qty: float, available_qty: float) -> None:
	"""Shrink one deliverable's plan rows pro rata so total consumed quantity equals ``available_qty``."""
	remaining = flt(available_qty, 6)
	for position, row in enumerate(rows):
		is_last = position == len(rows) - 1
		quantity = remaining if is_last else flt(flt(row["quantity"]) * available_qty / required_qty, 6)
		remaining = flt(remaining - quantity, 6)
		row["quantity"] = quantity
		row["stock_qty"] = flt(quantity * (flt(row.get("conversion_factor")) or 1), 6)


def calculate_folding_consumption_plan(grn) -> list[dict]:
	"""Consume each delivered input in proportion to the received share of the Work Order output.

	When the Work Order's process configures an excess percentage (``wo_excess_allowed_percentage`` or
	``default_excess``), a receipt within that cumulative excess over delivered input is accepted as
	process weight gain and consumes up to the remaining unconsumed delivered quantity.
	"""
	work_order = frappe.get_doc("YRP Work Order", grn.against_id)
	total_output = sum(flt(row.qty) for row in work_order.get("receivables") or [])
	if total_output <= 0:
		return []

	excess_percentage = get_folding_excess_percentage(work_order)
	sources = list(work_order.get("deliverables") or [])
	source_by_name = {row.name: row for row in sources}
	delivered_by_name = {row.name: max(flt(row.qty) - flt(row.pending_quantity), 0.0) for row in sources}
	consumed_by_name = {row.name: flt(row.stock_update) for row in sources}
	available_by_name = {
		row.name: max(delivered_by_name[row.name] - consumed_by_name[row.name], 0.0) for row in sources
	}

	plan = []
	rows_by_source = {}
	needed_by_source = {}
	for received in grn.get("items") or []:
		share = flt(received.get("quantity")) / total_output
		if share <= 0:
			continue
		for source in sources:
			quantity = flt(flt(source.qty) * share, 6)
			if quantity <= 0:
				continue
			row = get_consumption_row(grn, work_order, received, source, quantity)
			plan.append(row)
			rows_by_source.setdefault(source.name, []).append(row)
			needed_by_source[source.name] = flt(needed_by_source.get(source.name, 0.0) + quantity, 6)

	for source_name, required_qty in needed_by_source.items():
		source = source_by_name[source_name]
		available = available_by_name[source_name]
		if required_qty <= available + QTY_TOLERANCE:
			continue
		delivered = delivered_by_name[source_name]
		consumed = consumed_by_name[source_name]
		allowed = (
			max(flt(delivered * (1 + excess_percentage / 100.0) - consumed, 6), 0.0)
			if available > QTY_TOLERANCE
			else 0.0
		)
		if available > QTY_TOLERANCE and required_qty <= allowed + QTY_TOLERANCE:
			_scale_folding_rows(rows_by_source[source_name], required_qty, available)
			continue
		frappe.throw(
			_(
				"Work Order {0} has only {1} of {2} delivered and not yet consumed, but this receipt needs {3}."
			).format(work_order.name, flt(available, 6), source.item_variant, required_qty)
		)
	return plan


def get_consumption_row(grn, work_order, received, source, quantity) -> dict:
	from yrp.stock.utils import get_conversion_factor, get_stock_balance
	from yrp.yrp.doctype.yrp_work_order.yrp_work_order import _stock_dimension_values

	conversion = get_conversion_factor(source.item_variant, source.uom)
	factor = flt(conversion.get("conversion_factor")) or 1
	dimensions = _stock_dimension_values(work_order, source)
	_balance, balance_rate = get_stock_balance(
		source.item_variant,
		grn.from_warehouse,
		posting_date=grn.posting_date,
		posting_time=grn.posting_time,
		with_valuation_rate=True,
		**dimensions,
	)
	return {
		"goods_received_note_item": received.name,
		"received_item_variant": received.item_variant,
		"item_variant": source.item_variant,
		"quantity": quantity,
		"stock_qty": flt(quantity * factor, 6),
		"uom": source.uom,
		"stock_uom": conversion.get("stock_uom") or source.uom,
		"conversion_factor": factor,
		"work_order_deliverable": source.name,
		"valuation_rate": flt(source.get("valuation_rate") or source.get("rate") or balance_rate),
		"dimensions": dimensions,
		"set_combination": received.get("set_combination") or {},
	}
