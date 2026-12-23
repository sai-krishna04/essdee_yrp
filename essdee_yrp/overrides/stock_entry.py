"""Essdee YRP Stock Entry override supporting GRN Completion for Loose Piece items."""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import flt
from yrp.yrp_stock.doctype.yrp_stock_entry.yrp_stock_entry import YRPStockEntry

GRN_ITEM_TABLES = {
	"YRP Goods Received Note Item": "items",
	"SD YRP GRN Loose Piece Item": "sd_loose_piece_items",
}


class EssdeeYRPStockEntry(YRPStockEntry):
	def validate_grn_completion_pending(self):
		if (
			self.purpose != "GRN Completion"
			or self.against != "YRP Goods Received Note"
			or not self.against_id
		):
			return
		for row in self.items:
			if not row.against_id_detail:
				frappe.throw(_("Row {0}: against_id_detail is required for GRN Completion.").format(row.idx))
			source_doctype = (
				row.against
				if row.against in GRN_ITEM_TABLES
				else "YRP Goods Received Note Item"
			)
			received, ste_done = frappe.db.get_value(
				source_doctype,
				row.against_id_detail,
				["quantity", "ste_received_quantity"],
			) or (0, 0)
			pending = flt(received) - flt(ste_done)
			if flt(row.qty) > pending + 1e-6:
				frappe.throw(
					_(
						"Row {0}: qty {1} exceeds remaining pending {2} on {3} {4}."
					).format(row.idx, flt(row.qty), pending, source_doctype, row.against_id_detail)
				)

	def update_grn_completion(self, cancel=False):
		"""Update completion progress on both main GRN items and Loose Piece GRN items."""
		if (
			self.purpose != "GRN Completion"
			or self.against != "YRP Goods Received Note"
			or not self.against_id
		):
			return

		sign = -1 if cancel else 1
		grn_name = self.against_id
		grn = frappe.get_doc("YRP Goods Received Note", grn_name, for_update=True)

		rows_by_doctype = {
			doctype: {item.name: item for item in (grn.get(table_field) or [])}
			for doctype, table_field in GRN_ITEM_TABLES.items()
		}

		transferred_delta = 0.0
		for row in self.items:
			if not row.against_id_detail:
				continue
			source_doctype = (
				row.against
				if row.against in GRN_ITEM_TABLES
				else "YRP Goods Received Note Item"
			)
			grn_item = rows_by_doctype[source_doctype].get(row.against_id_detail)
			if not grn_item:
				continue
			new_val = flt(grn_item.get("ste_received_quantity")) + sign * flt(row.qty)
			frappe.db.set_value(
				source_doctype,
				grn_item.name,
				"ste_received_quantity",
				new_val,
				update_modified=False,
			)
			grn_item.ste_received_quantity = new_val
			transferred_delta += sign * flt(row.qty)

		new_ste_transferred = flt(grn.ste_transferred) + transferred_delta
		total = flt(grn.total_received_quantity) or 0
		new_percent = (new_ste_transferred / total * 100) if total else 0
		new_complete = 1 if total and (new_ste_transferred + 1e-6) >= total else 0

		frappe.db.set_value(
			"YRP Goods Received Note",
			grn_name,
			{
				"ste_transferred": new_ste_transferred,
				"ste_transferred_percent": new_percent,
				"transfer_complete": new_complete,
			},
			update_modified=False,
		)
