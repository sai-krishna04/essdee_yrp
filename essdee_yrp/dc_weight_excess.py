"""Validate and apply inline weight adjustments on DC Completion Stock Entries."""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import escape_html, flt
from yrp.stock.dimensions import get_dimension_fieldnames

from essdee_yrp.secondary_uom.editor import ungroup_items_from_ui
from essdee_yrp.secondary_uom.rule import get_variant_secondary_uoms, read_secondary_quantities

QTY_PRECISION = 3
QTY_TOLERANCE = 0.0005


def _secondary_map(entries, allowed_uoms) -> dict[str, float]:
	result = {}
	if isinstance(entries, str):
		entries = frappe.parse_json(entries) or []
	for entry in entries or []:
		if not isinstance(entry, dict):
			continue
		uom = (entry.get("uom") or "").strip()
		if not uom or (allowed_uoms and uom not in allowed_uoms):
			continue
		qty = flt(entry.get("qty"), QTY_PRECISION)
		if qty < -QTY_TOLERANCE:
			frappe.throw(_("Actual {0} quantity cannot be negative.").format(uom))
		result[uom] = flt(result.get(uom, 0.0) + max(qty, 0.0), QTY_PRECISION)
	return result


def validate_dc_completion_row_secondary(dc_row, actual_secondary, item_variant: str | None = None) -> None:
	"""Ensure Manage Stock secondary UOM is unchanged when primary weight is edited on DC Completion."""
	variant = item_variant or (dc_row.get("item_variant") if dc_row else None)
	if not variant:
		return
	rule = get_variant_secondary_uoms(variant)
	if not rule.has_mandatory:
		return
	allowed = set(rule.mandatory)
	dc_sec = _secondary_map(read_secondary_quantities(dc_row) if dc_row else [], allowed)
	actual_sec = _secondary_map(actual_secondary, allowed)
	for uom in allowed:
		dc_u = dc_sec.get(uom, 0.0)
		actual_u = actual_sec.get(uom, 0.0)
		if actual_u > dc_u + QTY_TOLERANCE:
			frappe.throw(
				_(
					"{0}: Actual {1} ({2:g}) exceeds DC {1} ({3:g}). "
					"Create a second Delivery Challan for the extra {1} instead of editing weight."
				).format(variant, uom, actual_u, dc_u),
				title=_("Second Delivery Challan Required"),
			)
		if actual_u < dc_u - QTY_TOLERANCE:
			frappe.throw(
				_(
					"{0}: Actual {1} ({2:g}) is below DC {1} ({3:g}). "
					"Weight adjustment only applies when secondary UOM quantity is unchanged."
				).format(variant, uom, actual_u, dc_u),
				title=_("Secondary UOM Changed"),
			)


def apply_dc_completion_weight_edits(doc, item_details) -> bool:
	"""Apply edited primary quantities from the Complete Transfer UI onto a draft DC Completion.

	Only existing rows' ``qty`` may change; rows, items, dimensions, and managed secondary UOMs
	remain locked to the Delivery Challan. Returns True if any row's ``qty`` was modified.
	"""
	if not item_details:
		return False

	dim_fields = list(get_dimension_fieldnames())
	requested_rows = ungroup_items_from_ui(item_details, "YRP Stock Entry", keep_zero=True)
	if not requested_rows:
		return False

	by_key: dict[tuple, list[dict]] = {}
	for req in requested_rows:
		key = (req.get("item"), *(req.get(fn) or "" for fn in dim_fields))
		by_key.setdefault(key, []).append(req)

	dc_items = {}
	if doc.get("against") == "YRP Delivery Challan" and doc.get("against_id"):
		dc_doc = frappe.get_doc("YRP Delivery Challan", doc.against_id)
		dc_items = {row.name: row for row in (dc_doc.get("items") or [])}

	changed = False
	for row in doc.get("items") or []:
		key = (row.get("item"), *(row.get(fn) or "" for fn in dim_fields))
		candidates = by_key.get(key) or []
		if not candidates:
			continue
		req = candidates.pop(0)
		actual_qty = flt(req.get("qty"), QTY_PRECISION)
		if actual_qty <= QTY_TOLERANCE:
			frappe.throw(
				_("Row {0}: Actual received quantity for {1} must be greater than zero.").format(
					row.idx, row.get("item")
				)
			)

		dc_row = dc_items.get(row.get("against_id_detail"))
		actual_sec = req.get("secondary_quantities")
		if actual_sec is None and req.get("secondary_uom"):
			actual_sec = [{"uom": req.get("secondary_uom"), "qty": flt(req.get("secondary_qty"))}]
		if actual_sec is not None:
			validate_dc_completion_row_secondary(dc_row, actual_sec, item_variant=row.get("item"))

		if abs(actual_qty - flt(row.get("qty"), QTY_PRECISION)) > QTY_TOLERANCE:
			row.qty = actual_qty
			changed = True

	if changed:
		# Prevent YRPStockEntry.before_validate from wiping against_id_detail / secondary_quantities.
		doc.item_details = None
	return changed


def post_dc_weight_comment(dc_name: str, completion_name: str, adjustments: list[dict]) -> None:
	"""Record an audit trail comment on the Delivery Challan after a weight-adjusted DC Completion."""
	if not dc_name or not adjustments:
		return
	dc = frappe.get_doc("YRP Delivery Challan", dc_name)
	rows_html = "".join(
		f"<tr>"
		f"<td>{escape_html(r['item'])}</td>"
		f"<td>{flt(r['dc_qty'], QTY_PRECISION):g} {escape_html(r.get('uom') or '')}</td>"
		f"<td>{flt(r['actual_qty'], QTY_PRECISION):g} {escape_html(r.get('uom') or '')}</td>"
		f"<td>{flt(r.get('rate'), 4):g}</td>"
		f"<td>{flt(r.get('dc_amount'), 2):g} → {flt(r.get('actual_amount'), 2):g}</td>"
		f"</tr>"
		for r in adjustments
	)
	link = frappe.utils.get_link_to_form("YRP Stock Entry", completion_name)
	dc.add_comment(
		"Comment",
		_(
			"<b>Weight Adjusted</b> on Completion {0}"
			"<table><tr><th>Item</th><th>DC Qty</th><th>Actual Received</th>"
			"<th>Rate</th><th>Total Value</th></tr>{1}</table>"
		).format(link, rows_html),
	)
