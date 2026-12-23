"""Create SD YRP FG Stock Entry automatically when a GRN is submitted with saved FG Stock details."""

from __future__ import annotations

import json
from collections.abc import Mapping

import frappe
from frappe import _
from frappe.utils import cint, flt, nowdate, nowtime
from yrp.stock.save_stock_items import _resolve_or_create_variant

FG_STOCK_PAYLOAD_FIELD = "sd_fg_stock_entry_payload"
FG_STOCK_LINK_FIELD = "sd_fg_stock_entry"


def has_fg_stock_fields(doc) -> bool:
	meta = getattr(doc, "meta", None) or frappe.get_meta("YRP Goods Received Note")
	return bool(meta.get_field(FG_STOCK_PAYLOAD_FIELD) and meta.get_field(FG_STOCK_LINK_FIELD))


def can_create_fg_stock(doc) -> bool:
	"""Regular draft GRNs may configure an SD YRP FG Stock Entry to be created upon submission."""
	if not doc or not has_fg_stock_fields(doc):
		return False
	if cint(doc.get("docstatus")) != 0:
		return False
	if doc.get("against") != "YRP Work Order" or not doc.get("against_id"):
		return False
	for flag in (
		"is_return",
		"is_rework",
		"includes_packing",
		"cutting_laysheet",
		"cut_panel_movement",
		"from_closed_wo_sewing_details",
		"from_finishing",
	):
		if doc.get(flag):
			return False
	return True


def parse_fg_stock_payload(value) -> dict | None:
	if value in (None, "", "null"):
		return None
	if isinstance(value, str):
		try:
			value = frappe.parse_json(value)
		except Exception:
			return None
	if not isinstance(value, Mapping):
		return None
	return dict(value)


def normalize_and_validate_fg_stock_payload(value) -> dict | None:
	"""Validate popup FG Stock payload; return None when cleared, else normalized dict."""
	payload = parse_fg_stock_payload(value)
	if not payload:
		return None

	warehouse = (payload.get("warehouse") or "").strip()
	if not warehouse:
		frappe.throw(_("FG Stock: Warehouse is required."))
	if not frappe.db.exists("Warehouse", warehouse):
		frappe.throw(_("FG Stock: Warehouse {0} does not exist.").format(warehouse))

	posting_date = (payload.get("posting_date") or "").strip()
	if not posting_date:
		frappe.throw(_("FG Stock: Posting Date is required."))

	posting_time = (payload.get("posting_time") or "").strip()
	if not posting_time:
		frappe.throw(_("FG Stock: Posting Time is required."))

	raw_items = payload.get("items") or []
	if isinstance(raw_items, str):
		raw_items = frappe.parse_json(raw_items) or []

	items = []
	for idx, row in enumerate(raw_items, start=1):
		if not isinstance(row, Mapping):
			continue
		qty = flt(row.get("qty"))
		if qty < 0:
			frappe.throw(_("FG Stock row {0}: Quantity cannot be negative.").format(idx))
		if qty <= 0:
			continue
		item_variant = (row.get("item_variant") or "").strip()
		item = (row.get("item") or "").strip()
		if not item_variant and not item:
			frappe.throw(_("FG Stock row {0}: Item is required.").format(idx))
		attributes = row.get("attributes") or {}
		if isinstance(attributes, str):
			attributes = frappe.parse_json(attributes) or {}
		items.append(
			{
				"item": item,
				"item_variant": item_variant,
				"label": (row.get("label") or item_variant or item).strip(),
				"attributes": dict(attributes) if isinstance(attributes, Mapping) else {},
				"lot": (row.get("lot") or "").strip(),
				"received_type": (row.get("received_type") or "").strip(),
				"uom": (row.get("uom") or "").strip(),
				"rate": flt(row.get("rate")),
				"qty": qty,
			}
		)

	if not items:
		frappe.throw(_("FG Stock: Enter a quantity greater than zero for at least one item."))

	return {
		"warehouse": warehouse,
		"posting_date": posting_date,
		"posting_time": posting_time,
		"supplier": (payload.get("supplier") or "").strip(),
		"lot": (payload.get("lot") or "").strip(),
		"dc_number": (payload.get("dc_number") or "").strip(),
		"received_by": (payload.get("received_by") or "").strip(),
		"comments": (payload.get("comments") or "").strip(),
		"items": items,
	}


def serialize_fg_stock_payload(payload: dict | None) -> str | None:
	if not payload:
		return None
	return json.dumps(payload, separators=(",", ":"), sort_keys=True)


def _resolve_fg_item_variant(row: Mapping) -> str:
	variant = (row.get("item_variant") or "").strip()
	if variant and frappe.db.exists("Item", variant):
		return variant
	parent_item = (row.get("item") or "").strip()
	if not parent_item:
		frappe.throw(_("FG Stock item is missing."))
	attributes = row.get("attributes") or {}
	return _resolve_or_create_variant(parent_item, dict(attributes))


def create_fg_stock_entry_for_grn(grn) -> str | None:
	"""Create an SD YRP FG Stock Entry when a GRN with saved FG Stock details is submitted."""
	if not has_fg_stock_fields(grn) or grn.get(FG_STOCK_LINK_FIELD):
		return grn.get(FG_STOCK_LINK_FIELD)

	payload = normalize_and_validate_fg_stock_payload(grn.get(FG_STOCK_PAYLOAD_FIELD))
	if not payload:
		return None

	fg_doc = frappe.new_doc("SD YRP FG Stock Entry")
	fg_doc.update(
		{
			"warehouse": payload["warehouse"],
			"posting_date": payload.get("posting_date") or grn.get("posting_date") or nowdate(),
			"posting_time": payload.get("posting_time") or grn.get("posting_time") or nowtime(),
			"supplier": payload.get("supplier") or grn.get("supplier") or "",
			"lot": payload.get("lot") or grn.get("lot") or "",
			"dc_number": payload.get("dc_number") or grn.get("dc_no") or grn.get("supplier_document_no") or "",
			"received_by": payload.get("received_by") or frappe.session.user,
			"comments": payload.get("comments") or _("Created from Goods Received Note {0}").format(grn.name),
			"consumed": 0,
		}
	)
	for idx, source in enumerate(payload["items"]):
		variant = _resolve_fg_item_variant(source)
		uom = source.get("uom") or frappe.db.get_value("Item", variant, "stock_uom")
		row = {
			"item_variant": variant,
			"lot": source.get("lot") or fg_doc.lot or None,
			"received_type": source.get("received_type") or None,
			"qty": flt(source["qty"]),
			"uom": uom,
			"rate": flt(source.get("rate")),
			"allow_zero_valuation_rate": 1,
			"row": idx,
			"col": 0,
		}
		fg_doc.append("items", row)

	fg_doc.flags.ignore_permissions = True
	fg_doc.insert(ignore_permissions=True)
	fg_doc.flags.ignore_permissions = True
	fg_doc.submit()
	grn.db_set(FG_STOCK_LINK_FIELD, fg_doc.name, update_modified=False)
	setattr(grn, FG_STOCK_LINK_FIELD, fg_doc.name)
	return fg_doc.name


def cancel_fg_stock_entry_for_grn(grn) -> None:
	"""Cancel the linked SD YRP FG Stock Entry when its source GRN is cancelled."""
	if not has_fg_stock_fields(grn):
		return
	fg_name = grn.get(FG_STOCK_LINK_FIELD)
	if not fg_name or not frappe.db.exists("SD YRP FG Stock Entry", fg_name):
		return
	fg_doc = frappe.get_doc("SD YRP FG Stock Entry", fg_name)
	if fg_doc.docstatus == 1:
		fg_doc.ignore_linked_doctypes = tuple(
			{*tuple(getattr(fg_doc, "ignore_linked_doctypes", ()) or ()), "YRP Goods Received Note"}
		)
		fg_doc.flags.ignore_permissions = True
		fg_doc.cancel()
