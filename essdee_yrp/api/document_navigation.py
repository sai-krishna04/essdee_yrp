"""Permission-aware Previous/Next adjacent document lookup for /web document pages."""

from __future__ import annotations

import frappe


def _simple_lot_adjacent(name: str) -> dict:
	from essdee_yrp.cutting.simple.lot_workspace import get_simple_lots

	payload = get_simple_lots() or {}
	rows = payload.get("lots", []) if isinstance(payload, dict) else payload
	lots = [row["lot"] for row in rows if isinstance(row, dict) and row.get("lot")]
	if name not in lots:
		return {"previous_name": None, "next_name": None}
	idx = lots.index(name)
	return {
		"previous_name": lots[idx - 1] if idx > 0 else None,
		"next_name": lots[idx + 1] if idx + 1 < len(lots) else None,
	}


@frappe.whitelist()
def get_adjacent_documents(doctype: str, name: str, scope: str | None = None) -> dict:
	"""Return {previous_name, next_name} around `name` in default newest-first (`creation desc, name desc`) order."""
	if not doctype or not name:
		return {"previous_name": None, "next_name": None}
	if scope == "simple_lots" and doctype == "SD YRP Lot":
		return _simple_lot_adjacent(name)

	if not frappe.db.exists("DocType", doctype):
		return {"previous_name": None, "next_name": None}
	frappe.has_permission(doctype, ptype="read", throw=True)

	current_rows = frappe.get_list(
		doctype,
		filters={"name": name},
		fields=["name", "creation"],
		limit_page_length=1,
	)
	if not current_rows:
		return {"previous_name": None, "next_name": None}

	cur_creation = current_rows[0].creation

	# Previous (index - 1 in creation desc, name desc) = immediately newer record
	prev_rows = frappe.get_list(
		doctype,
		filters=[["creation", "=", cur_creation], ["name", ">", name]],
		fields=["name"],
		order_by="name asc",
		limit_page_length=1,
	)
	if not prev_rows:
		prev_rows = frappe.get_list(
			doctype,
			filters=[["creation", ">", cur_creation]],
			fields=["name"],
			order_by="creation asc, name asc",
			limit_page_length=1,
		)

	# Next (index + 1 in creation desc, name desc) = immediately older record
	next_rows = frappe.get_list(
		doctype,
		filters=[["creation", "=", cur_creation], ["name", "<", name]],
		fields=["name"],
		order_by="name desc",
		limit_page_length=1,
	)
	if not next_rows:
		next_rows = frappe.get_list(
			doctype,
			filters=[["creation", "<", cur_creation]],
			fields=["name"],
			order_by="creation desc, name desc",
			limit_page_length=1,
		)

	return {
		"previous_name": prev_rows[0].name if prev_rows else None,
		"next_name": next_rows[0].name if next_rows else None,
	}
