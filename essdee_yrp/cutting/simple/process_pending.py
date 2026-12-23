"""Lot-wise Process Pending Report for Simple Cutting and Cutting Reports."""

from __future__ import annotations

import json
from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import cint, date_diff, flt, getdate, nowdate

from essdee_yrp.cutting.simple.config import (
	SIMPLE_CUTTING_WO_FIELD,
	get_simple_cutting_users,
	is_simple_cutting_work_order,
)
from essdee_yrp.overrides.work_order import PROCESS_COST_PENDING_FIELD


def can_view_process_pending() -> bool:
	return bool(
		frappe.has_permission("SD YRP Lot", ptype="read")
		and frappe.has_permission("YRP Work Order", ptype="read")
	)


def _ordered_unique(values):
	seen = set()
	result = []
	for value in values:
		name = (value or "").strip()
		if name and name not in seen:
			seen.add(name)
			result.append(name)
	return result


def get_expected_lot_processes(ipd_doc, work_orders) -> tuple[list[str], set[str]]:
	"""Ordered list of processes for a lot (from IPD + any active Work Orders) and the garment-qty process set."""
	ipd_order = []
	garment_processes = set()
	if ipd_doc:
		for row in ipd_doc.get("fabric_processes") or []:
			if row.get("process_name"):
				ipd_order.append(row.process_name)
		for row in ipd_doc.get("ipd_processes") or []:
			if row.get("process_name"):
				ipd_order.append(row.process_name)
		for fieldname in ("cutting_process", "stiching_process", "packing_process"):
			proc = ipd_doc.get(fieldname)
			if proc:
				ipd_order.append(proc)
				garment_processes.add(proc)
	wo_processes = [wo.get("process_name") for wo in work_orders or [] if wo.get("process_name")]
	return _ordered_unique([*ipd_order, *wo_processes]), garment_processes


def summarize_work_order_progress(
	wo,
	calc_rows,
	deliverable_rows,
	receivable_rows,
	dcs,
	grns,
	*,
	today=None,
) -> dict:
	"""Compute ordered, delivered, received, pending quantities and progress % for one Work Order."""
	today_date = getdate(today or nowdate())
	del_qty = flt(sum(flt(r.get("qty")) for r in deliverable_rows), 3)
	del_pending = flt(sum(max(flt(r.get("pending_quantity")), 0) for r in deliverable_rows), 3)
	deliverable_delivered = flt(max(del_qty - del_pending, 0), 3)

	has_calc = bool(calc_rows)
	if has_calc:
		ordered_qty = flt(sum(flt(r.get("quantity")) for r in calc_rows), 3)
		delivered_qty = flt(sum(flt(r.get("delivered_quantity")) for r in calc_rows), 3)
		received_qty = flt(sum(flt(r.get("received_qty")) for r in calc_rows), 3)
		uom = "Pieces"
	else:
		rec_qty = flt(sum(flt(r.get("qty")) for r in receivable_rows), 3)
		rec_pending = flt(sum(max(flt(r.get("pending_quantity")), 0) for r in receivable_rows), 3)
		ordered_qty = rec_qty or flt(wo.get("planned_quantity") or wo.get("total_quantity"), 3)
		delivered_qty = deliverable_delivered
		received_qty = flt(max(rec_qty - rec_pending, 0), 3)
		uoms = sorted({r.get("uom") for r in receivable_rows if r.get("uom")})
		uom = uoms[0] if len(uoms) == 1 else (", ".join(uoms) or "Pieces")

	pending_qty = flt(max(ordered_qty - received_qty, 0), 3)
	in_hand_qty = flt(max(delivered_qty - received_qty, 0), 3)
	progress_pct = round(min((received_qty / ordered_qty) * 100.0, 100.0), 1) if ordered_qty > 0 else 0.0

	docstatus = cint(wo.get("docstatus"))
	open_status = wo.get("open_status") or ("Draft" if docstatus == 0 else "Open")
	has_started = bool(
		delivered_qty > 0.0001
		or deliverable_delivered > 0.0001
		or received_qty > 0.0001
		or len(dcs) > 0
		or len(grns) > 0
	)
	if docstatus == 0:
		stage = "Pending"
	elif open_status == "Close" or (ordered_qty > 0 and pending_qty <= 0.0001):
		stage = "Completed"
	elif has_started:
		stage = "Ongoing"
	else:
		stage = "Pending"

	last_dc_date = max((str(dc.get("posting_date")) for dc in dcs if dc.get("posting_date")), default="")
	last_grn_date = max((str(grn.get("posting_date")) for grn in grns if grn.get("posting_date")), default="")
	expected = wo.get("expected_delivery_date")
	overdue_days = 0
	if stage in {"Ongoing", "Pending"} and expected and getdate(expected) < today_date:
		overdue_days = max(date_diff(today_date, getdate(expected)), 0)

	return {
		"work_order": wo.get("name"),
		"process_name": wo.get("process_name"),
		"supplier": wo.get("supplier") or "",
		"supplier_name": wo.get("supplier_name") or wo.get("supplier") or "",
		"docstatus": docstatus,
		"open_status": open_status,
		"status": wo.get("status") or ("Draft" if docstatus == 0 else open_status),
		"stage": stage,
		"is_rework": cint(wo.get("is_rework")),
		"is_process_cost_pending": cint(wo.get(PROCESS_COST_PENDING_FIELD)),
		"wo_date": str(wo.get("wo_date")) if wo.get("wo_date") else "",
		"expected_delivery_date": str(expected) if expected else "",
		"overdue_days": overdue_days,
		"uom": uom,
		"uses_pieces": has_calc,
		"ordered_qty": ordered_qty,
		"delivered_qty": delivered_qty,
		"received_qty": received_qty,
		"pending_qty": pending_qty,
		"in_hand_qty": in_hand_qty,
		"progress_pct": progress_pct,
		"dc_count": len(dcs),
		"grn_count": len(grns),
		"last_dc_date": last_dc_date,
		"last_grn_date": last_grn_date,
		"dcs": [dc.get("name") for dc in dcs],
		"grns": [grn.get("name") for grn in grns],
	}


def _parse_name_list(*values) -> list[str]:
	"""Parse single string, comma-separated string, JSON list, or Python list into unique names."""
	raw_items = []
	for value in values:
		if value in (None, ""):
			continue
		if isinstance(value, str):
			text = value.strip()
			if not text:
				continue
			if text.startswith("["):
				try:
					parsed = json.loads(text)
				except (TypeError, ValueError):
					parsed = [text]
				if isinstance(parsed, list):
					raw_items.extend(parsed)
				else:
					raw_items.append(parsed)
			elif "," in text:
				raw_items.extend(part.strip() for part in text.split(","))
			else:
				raw_items.append(text)
		elif isinstance(value, (list, tuple, set)):
			raw_items.extend(value)
		else:
			raw_items.append(str(value))
	return _ordered_unique(str(item) for item in raw_items if item not in (None, ""))


def _parse_lot_names(lot=None, lots=None) -> list[str]:
	return _parse_name_list(lots, lot)


def filter_process_pending_by_suppliers(payload: dict, suppliers: list[str]) -> dict:
	"""Filter a multi-lot Process Pending payload to rows belonging to `suppliers` and recompute summary."""
	if not suppliers:
		return payload
	supplier_set = set(suppliers)
	filtered_processes = [
		proc
		for proc in payload.get("processes") or []
		if any(s in supplier_set for s in (proc.get("supplier_ids") or []))
		or any(s in supplier_set for s in (proc.get("suppliers") or []))
	]
	filtered_rows = [
		row
		for row in payload.get("rows") or []
		if row.get("supplier") in supplier_set or row.get("supplier_name") in supplier_set
	]
	matching_lot_names = _ordered_unique(
		[*(p.get("lot") for p in filtered_processes), *(r.get("lot") for r in filtered_rows)]
	)
	matching_lot_set = set(matching_lot_names)
	filtered_lots = [
		entry for entry in payload.get("lots") or [] if entry.get("lot", {}).get("name") in matching_lot_set
	]
	overall_progress_pct = (
		round(sum(p["progress_pct"] for p in filtered_processes) / len(filtered_processes), 1)
		if filtered_processes
		else 0.0
	)
	first_lot = (
		filtered_lots[0]["lot"]
		if filtered_lots
		else {"name": "", "item": "", "production_detail": "", "status": "", "order_qty": 0.0, "uom": "Pieces"}
	)
	return {
		"lot": first_lot,
		"lots": filtered_lots,
		"summary": {
			"lot_count": len(filtered_lots),
			"total_order_qty": flt(sum(flt(p["lot"].get("order_qty")) for p in filtered_lots), 3),
			"total_processes": len(filtered_processes),
			"ongoing_processes": sum(1 for p in filtered_processes if p["stage"] == "Ongoing"),
			"pending_processes": sum(1 for p in filtered_processes if p["stage"] == "Pending"),
			"completed_processes": sum(1 for p in filtered_processes if p["stage"] == "Completed"),
			"overall_progress_pct": overall_progress_pct,
			"total_work_orders": sum(1 for r in filtered_rows if r.get("work_order")),
			"open_work_orders": sum(1 for r in filtered_rows if r.get("work_order") and r.get("stage") == "Ongoing"),
			"total_dcs": sum(cint(r.get("dc_count")) for r in filtered_rows),
			"total_grns": sum(cint(r.get("grn_count")) for r in filtered_rows),
		},
		"processes": filtered_processes,
		"rows": filtered_rows,
	}


def build_multi_lot_process_pending_payload(lot_payloads: list[dict]) -> dict:
	"""Combine one or more per-lot Process Pending payloads into a unified multi-lot response."""
	if not lot_payloads:
		return {
			"lot": {"name": "", "item": "", "production_detail": "", "status": "", "order_qty": 0.0, "uom": "Pieces"},
			"lots": [],
			"summary": {
				"lot_count": 0,
				"total_order_qty": 0.0,
				"total_processes": 0,
				"ongoing_processes": 0,
				"pending_processes": 0,
				"completed_processes": 0,
				"overall_progress_pct": 0.0,
				"total_work_orders": 0,
				"open_work_orders": 0,
				"total_dcs": 0,
				"total_grns": 0,
			},
			"processes": [],
			"rows": [],
		}

	all_processes = [proc for payload in lot_payloads for proc in payload.get("processes") or []]
	all_rows = [row for payload in lot_payloads for row in payload.get("rows") or []]
	overall_progress_pct = (
		round(sum(p["progress_pct"] for p in all_processes) / len(all_processes), 1)
		if all_processes
		else 0.0
	)
	return {
		"lot": lot_payloads[0]["lot"],
		"lots": lot_payloads,
		"summary": {
			"lot_count": len(lot_payloads),
			"total_order_qty": flt(sum(flt(p["lot"].get("order_qty")) for p in lot_payloads), 3),
			"total_processes": sum(p["summary"]["total_processes"] for p in lot_payloads),
			"ongoing_processes": sum(p["summary"]["ongoing_processes"] for p in lot_payloads),
			"pending_processes": sum(p["summary"]["pending_processes"] for p in lot_payloads),
			"completed_processes": sum(p["summary"]["completed_processes"] for p in lot_payloads),
			"overall_progress_pct": overall_progress_pct,
			"total_work_orders": sum(p["summary"]["total_work_orders"] for p in lot_payloads),
			"open_work_orders": sum(p["summary"]["open_work_orders"] for p in lot_payloads),
			"total_dcs": sum(p["summary"]["total_dcs"] for p in lot_payloads),
			"total_grns": sum(p["summary"]["total_grns"] for p in lot_payloads),
		},
		"processes": all_processes,
		"rows": all_rows,
	}


def build_process_pending_payload(
	lot_info: dict,
	expected_processes: list[str],
	garment_processes: set[str],
	wo_summaries: list[dict],
) -> dict:
	"""Aggregate per-WO summaries into process-level pipeline rows, detail rows, and lot KPIs."""
	lot_name = lot_info.get("name") or ""
	lot_item = lot_info.get("item") or ""
	lot_order_qty = flt(lot_info.get("order_qty"), 3)
	by_process = defaultdict(list)
	for row in wo_summaries:
		by_process[row["process_name"]].append(row)

	processes = []
	detail_rows = []
	sequence = 0
	for process_name in expected_processes:
		proc_wos = by_process.get(process_name, [])
		if not proc_wos:
			continue
		sequence += 1
		non_rework = [row for row in proc_wos if not row["is_rework"]]
		primary_wos = non_rework or proc_wos

		assigned_qty = flt(sum(row["ordered_qty"] for row in primary_wos), 3)
		delivered_qty = flt(sum(row["delivered_qty"] for row in primary_wos), 3)
		received_qty = flt(sum(row["received_qty"] for row in primary_wos), 3)

		is_garment_stage = process_name in garment_processes or any(row["uses_pieces"] for row in primary_wos)
		if is_garment_stage:
			uom = "Pieces"
		else:
			uoms = _ordered_unique([row["uom"] for row in primary_wos])
			uom = uoms[0] if uoms else "Pieces"

		target_qty = assigned_qty
		unassigned_qty = 0.0
		pending_qty = flt(max(assigned_qty - received_qty, 0), 3)
		in_hand_qty = flt(sum(row["in_hand_qty"] for row in primary_wos), 3)
		progress_pct = round(min((received_qty / target_qty) * 100.0, 100.0), 1) if target_qty > 0 else 0.0

		suppliers = _ordered_unique([row["supplier_name"] or row["supplier"] for row in proc_wos])
		supplier_ids = _ordered_unique([row["supplier"] for row in proc_wos])
		if all(row["stage"] == "Completed" for row in primary_wos) and (
			pending_qty <= 0.0001 or all(row["open_status"] == "Close" for row in primary_wos)
		):
			stage = "Completed"
		elif all(row["stage"] == "Pending" for row in primary_wos):
			stage = "Pending"
		else:
			stage = "Ongoing"

		dc_count = sum(row["dc_count"] for row in proc_wos)
		grn_count = sum(row["grn_count"] for row in proc_wos)
		last_dc_date = max((row["last_dc_date"] for row in proc_wos if row["last_dc_date"]), default="")
		last_grn_date = max((row["last_grn_date"] for row in proc_wos if row["last_grn_date"]), default="")
		overdue_days = max((row["overdue_days"] for row in proc_wos), default=0)

		processes.append(
			{
				"lot": lot_name,
				"lot_item": lot_item,
				"sequence": sequence,
				"process_name": process_name,
				"stage": stage,
				"suppliers": suppliers,
				"supplier_ids": supplier_ids,
				"supplier_display": ", ".join(suppliers) if suppliers else "Not Assigned",
				"work_order_count": len(proc_wos),
				"uom": uom,
				"target_qty": target_qty,
				"assigned_qty": assigned_qty,
				"unassigned_qty": unassigned_qty,
				"delivered_qty": delivered_qty,
				"received_qty": received_qty,
				"pending_qty": pending_qty,
				"in_hand_qty": in_hand_qty,
				"progress_pct": progress_pct,
				"dc_count": dc_count,
				"grn_count": grn_count,
				"last_dc_date": last_dc_date,
				"last_grn_date": last_grn_date,
				"overdue_days": overdue_days,
				"work_orders": proc_wos,
			}
		)

		for row in proc_wos:
			detail_rows.append(
				{
					**row,
					"lot": lot_name,
					"lot_item": lot_item,
					"sequence": sequence,
					"process_stage": stage,
					"target_qty": target_qty,
				}
			)

	ongoing_count = sum(1 for p in processes if p["stage"] == "Ongoing")
	pending_count = sum(1 for p in processes if p["stage"] == "Pending")
	completed_count = sum(1 for p in processes if p["stage"] == "Completed")
	overall_progress_pct = (
		round(sum(p["progress_pct"] for p in processes) / len(processes), 1) if processes else 0.0
	)

	return {
		"lot": {
			"name": lot_info.get("name"),
			"item": lot_info.get("item") or "",
			"production_detail": lot_info.get("production_detail") or "",
			"status": lot_info.get("status") or "Open",
			"order_qty": lot_order_qty,
			"uom": lot_info.get("uom") or "Pieces",
		},
		"summary": {
			"total_processes": len(processes),
			"ongoing_processes": ongoing_count,
			"pending_processes": pending_count,
			"completed_processes": completed_count,
			"overall_progress_pct": overall_progress_pct,
			"total_work_orders": len(wo_summaries),
			"open_work_orders": sum(1 for row in wo_summaries if row["stage"] == "Ongoing"),
			"total_dcs": sum(row["dc_count"] for row in wo_summaries),
			"total_grns": sum(row["grn_count"] for row in wo_summaries),
		},
		"processes": processes,
		"rows": detail_rows,
	}


@frappe.whitelist()
def get_lot_process_pending_report(lot=None, lots=None, supplier=None, suppliers=None, process=None):
	"""Return ongoing & pending process breakdown, suppliers, Work Orders, and qty progress for Lots and/or Suppliers."""
	frappe.has_permission("SD YRP Lot", ptype="read", throw=True)
	frappe.has_permission("YRP Work Order", ptype="read", throw=True)
	lot_names = _parse_lot_names(lot=lot, lots=lots)
	supplier_names = _parse_name_list(suppliers, supplier)
	process_name = (process or "").strip()
	if not lot_names and not supplier_names:
		frappe.throw(_("Select at least one Lot or Supplier."))

	simple_users = get_simple_cutting_users()
	has_simple_field = bool(frappe.get_meta("YRP Work Order").has_field(SIMPLE_CUTTING_WO_FIELD))
	extra_simple_fields = [SIMPLE_CUTTING_WO_FIELD] if has_simple_field else []

	supplier_only = not lot_names and bool(supplier_names)
	if supplier_only:
		wo_filters = {
			"supplier": ["in", supplier_names],
			"docstatus": ["<", 2],
			"lot": ["is", "set"],
		}
		if process_name:
			wo_filters["process_name"] = process_name
		matched_wos = frappe.get_all(
			"YRP Work Order",
			filters=wo_filters,
			fields=["lot", "owner", PROCESS_COST_PENDING_FIELD, *extra_simple_fields],
			order_by="creation desc, name desc",
			limit_page_length=0,
		)
		matched_wos = [row for row in matched_wos if is_simple_cutting_work_order(row, simple_users)]
		lot_names = _ordered_unique(row.get("lot") for row in matched_wos)
		if not lot_names:
			return build_multi_lot_process_pending_payload([])

	lot_docs = []
	for lot_name in lot_names:
		if not frappe.db.exists("SD YRP Lot", lot_name):
			if supplier_only:
				continue
			frappe.throw(_("Lot {0} does not exist.").format(lot_name))
		lot_doc = frappe.get_doc("SD YRP Lot", lot_name)
		if supplier_only:
			if not frappe.has_permission("SD YRP Lot", ptype="read", doc=lot_doc):
				continue
		else:
			lot_doc.check_permission("read")
		lot_docs.append(lot_doc)

	if not lot_docs:
		return build_multi_lot_process_pending_payload([])
	lot_names = [lot_doc.name for lot_doc in lot_docs]

	work_orders = frappe.get_all(
		"YRP Work Order",
		filters={"lot": ["in", lot_names], "docstatus": ["<", 2]},
		fields=[
			"name",
			"lot",
			"owner",
			"process_name",
			"supplier",
			"supplier_name",
			"docstatus",
			"open_status",
			"status",
			"wo_date",
			"expected_delivery_date",
			"planned_quantity",
			"total_quantity",
			"is_rework",
			PROCESS_COST_PENDING_FIELD,
			*extra_simple_fields,
		],
		order_by="creation asc, name asc",
		limit_page_length=0,
	)
	work_orders = [wo for wo in work_orders if is_simple_cutting_work_order(wo, simple_users)]
	wo_names = [wo.name for wo in work_orders]
	wos_by_lot = defaultdict(list)
	for wo in work_orders:
		wos_by_lot[wo.lot].append(wo)

	calc_by_wo = defaultdict(list)
	del_by_wo = defaultdict(list)
	rec_by_wo = defaultdict(list)
	dcs_by_wo = defaultdict(list)
	grns_by_wo = defaultdict(list)

	if wo_names:
		for row in frappe.get_all(
			"YRP Work Order Calculated Item",
			filters={"parent": ["in", wo_names], "parenttype": "YRP Work Order"},
			fields=["parent", "quantity", "delivered_quantity", "received_qty"],
			limit_page_length=0,
		):
			calc_by_wo[row.parent].append(row)
		for row in frappe.get_all(
			"YRP Work Order Deliverables",
			filters={"parent": ["in", wo_names], "parenttype": "YRP Work Order"},
			fields=["parent", "qty", "pending_quantity", "uom"],
			limit_page_length=0,
		):
			del_by_wo[row.parent].append(row)
		for row in frappe.get_all(
			"YRP Work Order Receivables",
			filters={"parent": ["in", wo_names], "parenttype": "YRP Work Order"},
			fields=["parent", "qty", "pending_quantity", "uom"],
			limit_page_length=0,
		):
			rec_by_wo[row.parent].append(row)
		for dc in frappe.get_all(
			"YRP Delivery Challan",
			filters={"work_order": ["in", wo_names], "docstatus": 1},
			fields=["name", "work_order", "posting_date"],
			order_by="posting_date desc, creation desc",
			limit_page_length=0,
		):
			dcs_by_wo[dc.work_order].append(dc)
		for grn in frappe.get_all(
			"YRP Goods Received Note",
			filters={"against": "YRP Work Order", "against_id": ["in", wo_names], "docstatus": 1},
			fields=["name", "against_id", "posting_date"],
			order_by="posting_date desc, creation desc",
			limit_page_length=0,
		):
			grns_by_wo[grn.against_id].append(grn)

	lot_payloads = []
	for lot_doc in lot_docs:
		ipd_doc = (
			frappe.get_cached_doc("YRP Item Production Detail", lot_doc.production_detail)
			if lot_doc.get("production_detail")
			else None
		)
		lot_wos = wos_by_lot.get(lot_doc.name, [])
		wo_summaries = [
			summarize_work_order_progress(
				wo,
				calc_by_wo.get(wo.name, []),
				del_by_wo.get(wo.name, []),
				rec_by_wo.get(wo.name, []),
				dcs_by_wo.get(wo.name, []),
				grns_by_wo.get(wo.name, []),
			)
			for wo in lot_wos
		]
		expected_processes, garment_processes = get_expected_lot_processes(ipd_doc, lot_wos)
		order_qty = flt(sum(flt(row.quantity) for row in lot_doc.get("lot_order_details") or []), 3)
		if not order_qty:
			order_qty = flt(lot_doc.get("total_order_quantity"), 3)

		lot_info = {
			"name": lot_doc.name,
			"item": lot_doc.item,
			"production_detail": lot_doc.get("production_detail") or "",
			"status": lot_doc.get("status") or "Open",
			"order_qty": order_qty,
			"uom": "Pieces",
		}
		lot_payloads.append(
			build_process_pending_payload(lot_info, expected_processes, garment_processes, wo_summaries)
		)

	payload = build_multi_lot_process_pending_payload(lot_payloads)
	if supplier_only:
		return filter_process_pending_by_suppliers(payload, supplier_names)
	return payload
