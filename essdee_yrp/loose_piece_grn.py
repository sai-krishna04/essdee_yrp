"""Loose piece item receipts attached to a regular Work Order GRN."""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import cint, flt
from yrp.stock.api import get_stock_dimensions_for_ui
from yrp.stock.save_stock_items import group_items_for_ui, ungroup_items_from_ui
from yrp.stock.stock_ledger import make_sl_entries
from yrp.yrp.doctype.yrp_delivery_challan.yrp_delivery_challan import _sle_base

LOOSE_PIECE_TABLE = "sd_loose_piece_items"
LOOSE_PIECE_FIELDS = (
	"item_variant",
	"lot",
	"received_type",
	"quantity",
	"uom",
	"stock_uom",
	"conversion_factor",
	"stock_qty",
	"rate",
	"amount",
	"comments",
	"table_index",
	"row_index",
	"set_combination",
)


def has_loose_piece_table(doc) -> bool:
	meta = getattr(doc, "meta", None) or frappe.get_meta("YRP Goods Received Note")
	return bool(meta.get_field(LOOSE_PIECE_TABLE))


def can_use_loose_piece_grn(doc) -> bool:
	"""Regular draft Work Order GRNs (non-return, non-rework, non-source-managed) may add loose piece items."""
	if not doc or not has_loose_piece_table(doc):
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


def _default_grn_lot(doc) -> str:
	lot = doc.get("lot") or ""
	if not lot and doc.get("against") == "YRP Work Order" and doc.get("against_id"):
		lot = frappe.db.get_value("YRP Work Order", doc.get("against_id"), "lot") or ""
	return lot


def _default_received_type() -> str:
	default = frappe.db.get_single_value("YRP Stock Settings", "default_received_type")
	if default:
		return default
	if frappe.db.exists("YRP Received Type", "Accepted"):
		return "Accepted"
	return ""


def get_loose_piece_editor(doc) -> dict:
	"""StockItemComposer configuration for adding loose piece items on a Work Order GRN."""
	raw_dimensions = get_stock_dimensions_for_ui() or []
	dimensions = []
	for dim in raw_dimensions:
		entry = dict(dim)
		if entry.get("fieldname") == "received_type":
			entry["label"] = _("Accepted Type")
			entry["mandatory"] = 1
		dimensions.append(entry)
	if not any(d.get("fieldname") == "received_type" for d in dimensions):
		dimensions.append(
			{
				"fieldname": "received_type",
				"label": _("Accepted Type"),
				"options": "YRP Received Type",
				"mandatory": 1,
			}
		)
	# Put Accepted Type first so operators see Accepted Type + Lot + Item right in order.
	dimensions.sort(key=lambda d: (0 if d.get("fieldname") == "received_type" else 1))

	default_dimensions = {}
	default_rt = _default_received_type()
	if default_rt:
		default_dimensions["received_type"] = default_rt
	default_lot = _default_grn_lot(doc)
	if default_lot:
		default_dimensions["lot"] = default_lot

	return {
		"doctype": "YRP Goods Received Note",
		"dimensions": dimensions,
		"default_dimensions": default_dimensions,
		"locked_dimensions": [],
		"item_filters": {
			"is_stock_item": 1,
			"disabled": 0,
			"variant_of": ["is", "not set"],
		},
	}


def group_loose_piece_items(doc) -> list:
	rows = doc.get(LOOSE_PIECE_TABLE) or []
	if not rows:
		return []
	return group_items_for_ui(rows, "YRP Goods Received Note")


def unpack_loose_piece_groups(groups, doc) -> list[dict]:
	if not groups:
		return []
	if isinstance(groups, str):
		groups = frappe.parse_json(groups) or []
	raw_rows = ungroup_items_from_ui(groups, "YRP Goods Received Note", keep_zero=False)
	default_lot = _default_grn_lot(doc)
	default_rt = _default_received_type()
	cleaned = []
	for row in raw_rows:
		qty = flt(row.get("quantity"))
		if qty <= 0:
			continue
		item_variant = row.get("item_variant")
		stock_uom = row.get("stock_uom") or (
			frappe.db.get_value("Item", item_variant, "stock_uom") if item_variant else None
		)
		uom = row.get("uom") or stock_uom
		conversion_factor = flt(row.get("conversion_factor")) or 1.0
		stock_qty = qty * conversion_factor
		rate = flt(row.get("rate"))
		entry = {
			"item_variant": item_variant,
			"lot": row.get("lot") or default_lot or None,
			"received_type": row.get("received_type") or default_rt or None,
			"quantity": qty,
			"uom": uom,
			"stock_uom": stock_uom,
			"conversion_factor": conversion_factor,
			"stock_qty": stock_qty,
			"rate": rate,
			"amount": stock_qty * rate,
			"comments": row.get("comments") or "",
			"table_index": row.get("table_index"),
			"row_index": str(row.get("row_index")) if row.get("row_index") is not None else "",
			"set_combination": row.get("set_combination"),
		}
		cleaned.append(entry)
	return cleaned


def set_loose_piece_item_defaults(doc) -> None:
	rows = doc.get(LOOSE_PIECE_TABLE) or []
	if not rows:
		return
	default_lot = _default_grn_lot(doc)
	is_draft = cint(doc.get("docstatus")) == 0
	for row in rows:
		if not row.get("lot") and default_lot:
			row.lot = default_lot
		stock_uom = row.get("stock_uom") or (
			frappe.db.get_value("Item", row.item_variant, "stock_uom") if row.get("item_variant") else None
		)
		if stock_uom:
			row.stock_uom = stock_uom
			if not row.get("uom"):
				row.uom = stock_uom
		row.conversion_factor = flt(row.get("conversion_factor")) or 1.0
		row.stock_qty = flt(row.get("quantity")) * flt(row.conversion_factor)
		row.rate = flt(row.get("rate"))
		row.amount = flt(row.stock_qty) * flt(row.rate)
		if is_draft:
			row.ste_received_quantity = 0


def validate_loose_piece_items(doc) -> None:
	rows = doc.get(LOOSE_PIECE_TABLE) or []
	if not rows:
		return
	if doc.get("against") != "YRP Work Order" or doc.get("is_return") or doc.get("is_rework"):
		frappe.throw(_("Loose Piece items are only supported on regular Work Order Goods Received Notes."))
	for idx, row in enumerate(rows, start=1):
		if not row.get("item_variant"):
			frappe.throw(_("Loose Piece row {0}: Item Variant is required.").format(idx))
		if not row.get("received_type"):
			frappe.throw(_("Loose Piece row {0}: Accepted Type is required.").format(idx))
		if flt(row.get("quantity")) <= 0:
			frappe.throw(_("Loose Piece row {0}: Quantity must be greater than zero.").format(idx))


def _resolve_receipt_destination(doc) -> str:
	if doc.get("is_internal_unit"):
		transit = frappe.db.get_single_value("YRP Stock Settings", "transit_warehouse")
		if not transit:
			frappe.throw(
				_(
					"Transit Warehouse must be set in YRP Stock Settings for internal-unit Goods Received Note."
				)
			)
		return transit
	destination = doc.get("to_warehouse")
	if not destination:
		frappe.throw(_("To Warehouse is required to post Loose Piece stock."))
	return destination


def make_loose_piece_stock_ledger_entries(doc, *, cancel: bool = False) -> None:
	rows = doc.get(LOOSE_PIECE_TABLE) or []
	if not rows:
		return
	destination = _resolve_receipt_destination(doc)
	entries = []
	for row in rows:
		qty = flt(row.get("stock_qty")) or flt(row.get("quantity"))
		if qty <= 0:
			continue
		base = _sle_base(doc, row)
		entries.append(
			{
				**base,
				"warehouse": destination,
				"qty": qty,
				"rate": flt(row.get("rate")),
			}
		)
	if entries:
		make_sl_entries(entries, cancel=cancel)


@frappe.whitelist()
def make_grn_completion(doc_name: str) -> str:
	"""Create a GRN Completion Stock Entry covering both main GRN items and loose piece items."""
	frappe.has_permission("YRP Stock Entry", "create", throw=True)
	grn = frappe.get_doc("YRP Goods Received Note", doc_name)
	if grn.docstatus != 1:
		frappe.throw(_("Goods Received Note must be submitted."))
	if not grn.is_internal_unit:
		frappe.throw(_("Goods Received Note is not an internal unit transfer."))
	if grn.transfer_complete:
		frappe.throw(_("Transfer is already complete for this Goods Received Note."))
	pending_draft = frappe.db.exists(
		"YRP Stock Entry",
		{
			"against": "YRP Goods Received Note",
			"against_id": doc_name,
			"purpose": "GRN Completion",
			"docstatus": 0,
		},
	)
	if pending_draft:
		frappe.throw(
			_(
				"A draft GRN Completion Stock Entry already exists ({0}). Submit or delete it before creating a new one."
			).format(pending_draft)
		)

	from yrp.stock.dimensions import get_dimension_fieldnames

	dim_fields = get_dimension_fieldnames()
	transit_warehouse = frappe.db.get_single_value("YRP Stock Settings", "transit_warehouse")
	if not transit_warehouse:
		frappe.throw(_("Transit Warehouse must be set in YRP Stock Settings."))

	def _build_completion_row(item, against_doctype, table_index, row_index):
		pending = flt(item.quantity) - flt(item.get("ste_received_quantity"))
		if pending <= 0:
			return None
		conv = flt(item.conversion_factor) or 1
		row_data = {
			"item": item.item_variant,
			"qty": pending,
			"stock_qty": pending * conv,
			"uom": item.uom,
			"stock_uom": item.stock_uom or item.uom,
			"conversion_factor": conv,
			"rate": flt(item.rate),
			"table_index": table_index,
			"row_index": row_index,
			"against": against_doctype,
			"against_id_detail": item.name,
			"remarks": item.comments,
		}
		for fn in dim_fields:
			if item.meta.get_field(fn):
				row_data[fn] = item.get(fn)
		return row_data

	items = []
	main_rows = grn.get("items") or []
	max_table_index = -1
	for item in main_rows:
		t_idx = cint(item.get("table_index"))
		if t_idx > max_table_index:
			max_table_index = t_idx
		row_data = _build_completion_row(item, "YRP Goods Received Note Item", item.table_index, item.row_index)
		if row_data:
			items.append(row_data)

	table_offset = max_table_index + 1
	for idx, item in enumerate(grn.get(LOOSE_PIECE_TABLE) or []):
		t_idx = table_offset + cint(item.get("table_index"))
		r_idx = item.get("row_index") if item.get("row_index") not in (None, "") else idx
		row_data = _build_completion_row(
			item, "SD YRP GRN Loose Piece Item", t_idx, f"lp-{r_idx}"
		)
		if row_data:
			items.append(row_data)

	if not items:
		frappe.throw(_("Nothing left to transfer."))

	ste = frappe.new_doc("YRP Stock Entry")
	ste.purpose = "GRN Completion"
	ste.against = "YRP Goods Received Note"
	ste.against_id = doc_name
	ste.from_warehouse = transit_warehouse
	ste.to_warehouse = grn.to_warehouse
	for row_data in items:
		ste.append("items", row_data)
	ste.flags.allow_from_grn = True
	ste.insert(ignore_permissions=True)
	return ste.name


@frappe.whitelist()
def get_loose_piece_item_schema(item: str) -> dict:
	"""Return item schema for the GRN Loose Piece composer for any user who can create/write GRNs."""
	if not (
		frappe.has_permission("YRP Goods Received Note", ptype="create")
		or frappe.has_permission("YRP Goods Received Note", ptype="write")
	):
		frappe.throw(_("You do not have permission to edit Goods Received Notes."), frappe.PermissionError)
	frappe.has_permission("Item", ptype="read", throw=True)
	if not item:
		frappe.throw(_("Item is required."))
	from essdee_yrp.cutting.web_workspace import _get_stock_item_schema_data

	return _get_stock_item_schema_data(item)
