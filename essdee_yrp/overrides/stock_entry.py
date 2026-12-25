"""Essdee YRP Stock Entry override for Loose Piece GRN Completion and weight-adjusted DC Completion."""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import flt
from yrp.stock.job_worker_variant import get_job_worker_stock_variant
from yrp.yrp_stock.doctype.yrp_stock_entry.yrp_stock_entry import YRPStockEntry

from essdee_yrp.dc_weight_excess import (
	QTY_TOLERANCE,
	post_dc_weight_comment,
	validate_dc_completion_row_secondary,
)
from essdee_yrp.secondary_uom.rule import read_secondary_quantities

GRN_ITEM_TABLES = {
	"YRP Goods Received Note Item": "items",
	"SD YRP GRN Loose Piece Item": "sd_loose_piece_items",
}


class EssdeeYRPStockEntry(YRPStockEntry):
	def validate_dc_completion_pending(self):
		if self.purpose != "DC Completion" or self.against != "YRP Delivery Challan" or not self.against_id:
			return
		for row in self.items:
			if not row.against_id_detail:
				frappe.throw(_("Row {0}: against_id_detail is required for DC Completion.").format(row.idx))
			dc_row = frappe.db.get_value(
				"YRP Delivery Challan Item",
				row.against_id_detail,
				["item_variant", "delivered_quantity", "ste_delivered_quantity", "secondary_quantities", "secondary_uom", "secondary_qty"],
				as_dict=True,
			)
			if not dc_row:
				frappe.throw(
					_("Row {0}: Delivery Challan Item {1} does not exist.").format(row.idx, row.against_id_detail)
				)
			pending = flt(dc_row.delivered_quantity) - flt(dc_row.ste_delivered_quantity)
			if pending <= 1e-6:
				frappe.throw(
					_("Row {0}: Delivery Challan Item {1} has no remaining pending quantity.").format(
						row.idx, row.against_id_detail
					)
				)
			if flt(row.qty) <= QTY_TOLERANCE:
				frappe.throw(
					_("Row {0}: Actual received quantity must be greater than zero.").format(row.idx)
				)
			if abs(flt(row.qty) - pending) > 1e-6:
				validate_dc_completion_row_secondary(
					dc_row,
					read_secondary_quantities(row),
					item_variant=row.item,
				)

	def _dc_completion_pending_map(self) -> tuple[dict[str, float], bool]:
		if self.purpose != "DC Completion" or self.against != "YRP Delivery Challan" or not self.against_id:
			return {}, False
		pending_by_row = {}
		has_adjustment = False
		for row in self.items:
			if not row.against_id_detail:
				continue
			delivered, ste_done = frappe.db.get_value(
				"YRP Delivery Challan Item",
				row.against_id_detail,
				["delivered_quantity", "ste_delivered_quantity"],
			) or (0, 0)
			pending = flt(delivered) - flt(ste_done)
			pending_by_row[row.name] = pending
			if abs(flt(row.qty) - pending) > 1e-6:
				has_adjustment = True
		return pending_by_row, has_adjustment

	def on_submit(self):
		pending_by_row, has_adjustment = self._dc_completion_pending_map()
		if not has_adjustment:
			return super().on_submit()

		from yrp.stock.dimensions import get_stock_dimensions
		from yrp.stock.stock_ledger import make_sl_entries

		transit_warehouse = frappe.db.get_single_value("YRP Stock Settings", "transit_warehouse")
		if not transit_warehouse:
			frappe.throw(
				_("Transit Warehouse must be set in YRP Stock Settings for purpose DC Completion.")
			)

		dim_fields = [d["fieldname"] for d in get_stock_dimensions()]
		outgoing_entries = []
		row_context = []
		for row in self.items:
			pending_qty = pending_by_row.get(row.name, flt(row.qty))
			conversion_factor = flt(row.conversion_factor) or 1.0
			transit_stock_qty = flt(pending_qty * conversion_factor)
			actual_stock_qty = flt(row.stock_qty) or flt(row.qty * conversion_factor)
			stock_item = get_job_worker_stock_variant(self, row.item)
			base = {
				"item": stock_item,
				"uom": row.stock_uom or row.uom,
				"voucher_type": "YRP Stock Entry",
				"voucher_no": self.name,
				"voucher_detail_no": row.name,
				"posting_date": self.posting_date,
				"posting_time": self.posting_time,
			}
			for fn in dim_fields:
				base[fn] = row.get(fn)

			outgoing_entries.append(
				{
					**base,
					"warehouse": transit_warehouse,
					"qty": -transit_stock_qty,
					"rate": 0,
					"outgoing_rate": row.rate or 0,
					"_result_key": row.name,
				}
			)
			row_context.append(
				{
					"row": row,
					"base": base,
					"pending_qty": pending_qty,
					"conversion_factor": conversion_factor,
					"transit_stock_qty": transit_stock_qty,
					"actual_stock_qty": actual_stock_qty,
				}
			)

		out_result = make_sl_entries(outgoing_entries, return_details=True, force_inline=True)
		out_details = out_result.get("entries") or {}

		incoming_entries = []
		adjustments = []
		total_amount = 0.0
		for ctx in row_context:
			row = ctx["row"]
			detail = out_details.get(row.name) or {}
			outgoing_value = flt(detail.get("value"))
			old_stock_rate = flt(detail.get("rate"))
			actual_stock_qty = ctx["actual_stock_qty"]
			transit_stock_qty = ctx["transit_stock_qty"]
			is_adjusted = abs(actual_stock_qty - transit_stock_qty) > 1e-6

			if is_adjusted and old_stock_rate <= 0:
				frappe.throw(
					_(
						"Row {0}: Valuation rate for {1} must be greater than zero when adjusting "
						"DC Completion quantity."
					).format(row.idx, row.item),
					title=_("Positive Valuation Rate Required"),
				)

			# Keep the unit rate unchanged; total value scales with actual received qty (actual_qty * rate).
			new_stock_rate = old_stock_rate
			incoming_entries.append(
				{
					**ctx["base"],
					"warehouse": self.to_warehouse,
					"qty": actual_stock_qty,
					"rate": new_stock_rate,
					"_result_key": row.name,
				}
			)
			ctx["outgoing_sle"] = detail.get("sle")
			ctx["old_stock_rate"] = old_stock_rate
			ctx["new_stock_rate"] = new_stock_rate
			ctx["is_adjusted"] = is_adjusted

		in_result = make_sl_entries(incoming_entries, return_details=True, force_inline=True)
		in_details = in_result.get("entries") or {}

		for ctx in row_context:
			row = ctx["row"]
			out_sle = ctx.get("outgoing_sle")
			in_sle = (in_details.get(row.name) or {}).get("sle")
			if out_sle and in_sle:
				frappe.db.set_value(
					"YRP Stock Ledger Entry",
					out_sle,
					"paired_stock_ledger_entry",
					in_sle,
					update_modified=False,
				)
				frappe.db.set_value(
					"YRP Stock Ledger Entry",
					in_sle,
					"paired_stock_ledger_entry",
					out_sle,
					update_modified=False,
				)

			conversion_factor = ctx["conversion_factor"]
			new_stock_rate = ctx["new_stock_rate"]
			new_row_rate = flt(new_stock_rate * conversion_factor, 6)
			new_amount = flt(flt(row.qty) * new_row_rate, 6)
			row.stock_uom_rate = flt(new_stock_rate, 6)
			row.rate = new_row_rate
			row.amount = new_amount
			total_amount += new_amount
			frappe.db.set_value(
				"YRP Stock Entry Detail",
				row.name,
				{
					"rate": row.rate,
					"stock_uom_rate": row.stock_uom_rate,
					"amount": row.amount,
				},
				update_modified=False,
			)

			if ctx["is_adjusted"]:
				adjustments.append(
					{
						"item": row.item,
						"uom": row.uom,
						"dc_qty": ctx["pending_qty"],
						"actual_qty": flt(row.qty),
						"rate": new_row_rate,
						"dc_amount": flt(ctx["pending_qty"] * new_row_rate, 6),
						"actual_amount": new_amount,
					}
				)

		self.total_amount = flt(total_amount, 6)
		frappe.db.set_value(
			"YRP Stock Entry",
			self.name,
			"total_amount",
			self.total_amount,
			update_modified=False,
		)

		self._dc_transit_qty_by_row = pending_by_row
		try:
			self.update_transferred_qty()
			self.update_dc_completion(cancel=False)
			self.update_grn_completion(cancel=False)
		finally:
			self._dc_transit_qty_by_row = None

		if adjustments:
			post_dc_weight_comment(self.against_id, self.name, adjustments)

	def on_cancel(self):
		if self.purpose != "DC Completion" or self.against != "YRP Delivery Challan" or not self.against_id:
			return super().on_cancel()

		from yrp.stock.dimensions import get_stock_dimensions
		from yrp.stock.stock_ledger import (
			make_sl_entries,
			validate_ledger_reversal,
			validate_ledger_reversed,
		)

		dim_fields = [d["fieldname"] for d in get_stock_dimensions()]
		live_sles = frappe.get_all(
			"YRP Stock Ledger Entry",
			filters={"voucher_type": "YRP Stock Entry", "voucher_no": self.name, "is_cancelled": 0},
			fields=[
				"name",
				"item",
				"warehouse",
				"uom",
				"voucher_type",
				"voucher_no",
				"voucher_detail_no",
				"posting_date",
				"posting_time",
				"qty",
				"rate",
				"outgoing_rate",
				*dim_fields,
			],
			order_by="creation asc, name asc",
		)
		row_by_name = {row.name: row for row in self.items}
		has_asymmetric_sle = False
		transit_qty_by_row = {}
		for sle in live_sles:
			row = row_by_name.get(sle.voucher_detail_no)
			if not row or flt(sle.qty) >= 0:
				continue
			conversion_factor = flt(row.conversion_factor) or 1.0
			transit_qty_by_row[row.name] = abs(flt(sle.qty)) / conversion_factor
			if abs(abs(flt(sle.qty)) - flt(row.stock_qty)) > 1e-6:
				has_asymmetric_sle = True

		if not has_asymmetric_sle:
			return super().on_cancel()

		sl_entries = []
		for sle in live_sles:
			reversed_qty = -flt(sle.qty)
			entry = {
				"item": sle.item,
				"warehouse": sle.warehouse,
				"uom": sle.uom,
				"voucher_type": "YRP Stock Entry",
				"voucher_no": self.name,
				"voucher_detail_no": sle.voucher_detail_no,
				"posting_date": sle.posting_date,
				"posting_time": sle.posting_time,
				"qty": reversed_qty,
				"rate": flt(sle.outgoing_rate) if reversed_qty > 0 else 0,
				"outgoing_rate": flt(sle.rate) if reversed_qty < 0 else 0,
				"is_cancelled": 1,
			}
			for fn in dim_fields:
				entry[fn] = sle.get(fn)
			sl_entries.append(entry)

		validate_ledger_reversal(self.doctype, self.name, sl_entries)
		make_sl_entries(sl_entries, cancel=True)
		validate_ledger_reversed(self.doctype, self.name)

		self._dc_transit_qty_by_row = transit_qty_by_row
		try:
			self.update_transferred_qty()
			self.update_dc_completion(cancel=True)
			self.update_grn_completion(cancel=True)
		finally:
			self._dc_transit_qty_by_row = None

	def update_dc_completion(self, cancel=False):
		"""Roll DC transit completion qty back into the source Delivery Challan."""
		if self.purpose != "DC Completion" or self.against != "YRP Delivery Challan" or not self.against_id:
			return

		transit_map = getattr(self, "_dc_transit_qty_by_row", None) or {}
		if not transit_map:
			return super().update_dc_completion(cancel=cancel)

		sign = -1 if cancel else 1
		dc_name = self.against_id
		dc = frappe.get_doc("YRP Delivery Challan", dc_name, for_update=True)

		transferred_delta = 0.0
		for row in self.items:
			if not row.against_id_detail:
				continue
			dc_item = next((i for i in (dc.get("items") or []) if i.name == row.against_id_detail), None)
			if not dc_item:
				continue
			qty_delta = flt(transit_map.get(row.name, flt(row.qty)))
			new_val = flt(dc_item.ste_delivered_quantity) + sign * qty_delta
			frappe.db.set_value(
				"YRP Delivery Challan Item",
				dc_item.name,
				"ste_delivered_quantity",
				new_val,
				update_modified=False,
			)
			transferred_delta += sign * qty_delta

		new_ste_transferred = flt(dc.ste_transferred) + transferred_delta
		total = flt(dc.total_delivered_qty) or 0
		new_percent = (new_ste_transferred / total * 100) if total else 0
		new_complete = 1 if total and (new_ste_transferred + 1e-6) >= total else 0

		frappe.db.set_value(
			"YRP Delivery Challan",
			dc_name,
			{
				"ste_transferred": new_ste_transferred,
				"ste_transferred_percent": new_percent,
				"transfer_complete": new_complete,
			},
			update_modified=False,
		)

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
