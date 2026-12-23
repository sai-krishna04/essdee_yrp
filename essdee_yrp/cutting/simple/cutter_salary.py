"""Cutter Salary Generation Report (per-employee cut qty, rate, total salary, and Excel export)."""

from __future__ import annotations

import re
from collections import defaultdict
from io import BytesIO

import frappe
import openpyxl
from frappe import _
from frappe.utils import flt, getdate
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from yrp.attribute_links import value as attribute_value
from yrp.yrp.doctype.yrp_item_production_detail.yrp_item_production_detail import get_ipd_primary_values

from essdee_yrp.cutter_filter import get_cutter_records
from essdee_yrp.cutting.simple.add_lot import get_flat_rate

INVALID_SHEET_CHARS = re.compile(r"[:\\/?*\[\]]+")
SIZE_HEADER_PALETTE = ("FFCC99", "A5A5A5", "FFFFCC", "D7E4BD", "DBEEF4", "95B3D7", "F2DCDB")


def require_cutter_salary_access() -> None:
	frappe.has_permission("SD YRP Cutting LaySheet", ptype="read", throw=True)


def _safe_sheet_name(base_title: str, used: set[str]) -> str:
	cleaned = INVALID_SHEET_CHARS.sub(" ", str(base_title or "Employee")).strip() or "Employee"
	candidate = cleaned[:31].strip() or "Employee"
	if candidate.lower() not in used:
		used.add(candidate.lower())
		return candidate
	idx = 2
	while True:
		suffix = f" ({idx})"
		trimmed = f"{cleaned[: 31 - len(suffix)].strip()}{suffix}"
		if trimmed.lower() not in used:
			used.add(trimmed.lower())
			return trimmed
		idx += 1


def _ipd_panel_count(ipd_name: str, cache: dict[str, float]) -> float:
	if not ipd_name:
		return 1.0
	if ipd_name in cache:
		return cache[ipd_name]
	rows = frappe.get_all(
		"SD YRP Stiching Item Detail",
		filters={"parent": ipd_name, "parenttype": "YRP Item Production Detail"},
		fields=["quantity"],
		limit_page_length=0,
	)
	total = sum(flt(r.quantity) for r in rows)
	cache[ipd_name] = total if total > 0 else 1.0
	return cache[ipd_name]


def _process_cost_rate(item: str, process_cost: str, cache: dict[tuple[str, str], float | None]) -> float | None:
	if not item or not process_cost:
		return None
	key = (item, process_cost)
	if key not in cache:
		try:
			cache[key] = get_flat_rate(item, process_cost)
		except Exception:
			cache[key] = None
	return cache[key]


def compute_entry_salary(
	*,
	cut_qty: float,
	panel_qty: float,
	grn_total: float,
	process_cost_rate: float | None,
) -> tuple[float, float, float]:
	"""Return (cut_qty, rate_per_piece, salary_amount) from Process Cost cutting rate (falling back to GRN total)."""
	qty = flt(cut_qty, 3)
	pc_rate = flt(process_cost_rate, 3) if process_cost_rate is not None and flt(process_cost_rate) > 0 else 0.0
	total = flt(grn_total, 2)

	if pc_rate > 0 and qty > 0:
		rate = pc_rate
		salary = flt(qty * rate, 2)
	elif total > 0:
		salary = total
		rate = flt(salary / qty, 3) if qty > 0 else 0.0
	else:
		rate = 0.0
		salary = 0.0

	return qty, rate, salary


def build_cutter_salary_report(
	entries: list[dict],
	*,
	from_date: str,
	to_date: str,
) -> dict:
	"""Group cutting entries by employee (or cutter when unlinked) with totals and grand summary."""
	grouped = defaultdict(list)
	meta_by_group = {}

	for entry in entries:
		emp_id = (entry.get("employee") or "").strip()
		cutter_name = (entry.get("cutter") or "").strip()
		group_key = f"emp:{emp_id}" if emp_id else f"cutter:{cutter_name or 'Unassigned'}"
		grouped[group_key].append(entry)
		if group_key not in meta_by_group:
			meta_by_group[group_key] = {
				"key": group_key,
				"employee": emp_id,
				"employee_name": (entry.get("employee_name") or "").strip() or cutter_name or "Unassigned",
				"branch": (entry.get("branch") or "").strip(),
				"department": (entry.get("department") or "").strip(),
				"designation": (entry.get("designation") or "").strip(),
				"cutters": set(),
			}
		if cutter_name:
			meta_by_group[group_key]["cutters"].add(cutter_name)

	employees = []
	for key, rows in grouped.items():
		info = meta_by_group[key]
		rows_sorted = sorted(rows, key=lambda r: (r.get("entry_date") or "", r.get("laysheet") or ""))
		total_cut_qty = flt(sum(flt(r.get("cut_qty")) for r in rows_sorted), 3)
		total_panel_qty = flt(sum(flt(r.get("panel_qty")) for r in rows_sorted), 3)
		total_salary = flt(sum(flt(r.get("salary")) for r in rows_sorted), 2)
		avg_rate = flt(total_salary / total_cut_qty, 3) if total_cut_qty > 0 else 0.0
		cutters_list = sorted(info["cutters"])

		item_buckets = {}
		for row in rows_sorted:
			item_name = (row.get("item") or "Unknown Item").strip()
			rate_val = flt(row.get("rate"), 3)
			bucket_key = (item_name, rate_val)
			bucket = item_buckets.setdefault(
				bucket_key,
				{
					"item": item_name,
					"rate": rate_val,
					"cut_qty": 0.0,
					"panel_qty": 0.0,
					"total_amount": 0.0,
					"entry_count": 0,
					"lots": set(),
				},
			)
			bucket["cut_qty"] = flt(bucket["cut_qty"] + flt(row.get("cut_qty")), 3)
			bucket["panel_qty"] = flt(bucket["panel_qty"] + flt(row.get("panel_qty")), 3)
			bucket["total_amount"] = flt(bucket["total_amount"] + flt(row.get("salary")), 2)
			bucket["entry_count"] += 1
			if row.get("lot"):
				bucket["lots"].add(row["lot"])

		items_list = [
			{
				"item": b["item"],
				"rate": b["rate"],
				"cut_qty": b["cut_qty"],
				"panel_qty": b["panel_qty"],
				"total_amount": b["total_amount"],
				"entry_count": b["entry_count"],
				"lots": sorted(b["lots"]),
				"lots_display": ", ".join(sorted(b["lots"])),
			}
			for b in sorted(item_buckets.values(), key=lambda x: (x["item"].lower(), x["rate"]))
		]

		size_order = []
		seen_sizes = set()
		for row in rows_sorted:
			for sz in row.get("size_order") or list((row.get("sizes") or {}).keys()):
				if sz and sz not in seen_sizes:
					seen_sizes.add(sz)
					size_order.append(sz)

		employees.append(
			{
				"key": key,
				"employee": info["employee"],
				"employee_name": info["employee_name"],
				"cutter_names": cutters_list,
				"cutter_display": ", ".join(cutters_list),
				"branch": info["branch"],
				"department": info["department"],
				"designation": info["designation"],
				"entry_count": len(rows_sorted),
				"item_count": len(items_list),
				"total_cut_qty": total_cut_qty,
				"total_panel_qty": total_panel_qty,
				"avg_rate": avg_rate,
				"total_salary": total_salary,
				"sizes": size_order,
				"items": items_list,
				"entries": rows_sorted,
			}
		)

	employees.sort(key=lambda row: (row["employee_name"].lower(), row["employee"].lower()))

	grand_cut_qty = flt(sum(e["total_cut_qty"] for e in employees), 3)
	grand_panel_qty = flt(sum(e["total_panel_qty"] for e in employees), 3)
	grand_salary = flt(sum(e["total_salary"] for e in employees), 2)
	grand_entries = sum(e["entry_count"] for e in employees)
	grand_avg_rate = flt(grand_salary / grand_cut_qty, 3) if grand_cut_qty > 0 else 0.0

	return {
		"period": {"from_date": str(from_date), "to_date": str(to_date)},
		"summary": {
			"employee_count": len(employees),
			"entry_count": grand_entries,
			"total_cut_qty": grand_cut_qty,
			"total_panel_qty": grand_panel_qty,
			"avg_rate": grand_avg_rate,
			"total_salary": grand_salary,
		},
		"employees": employees,
	}


def _parse_multi_values(value) -> set[str]:
	"""Parse a single string, comma/JSON list string, or sequence into a normalized set of non-empty IDs."""
	if not value:
		return set()
	if isinstance(value, str):
		raw = value.strip()
		if not raw:
			return set()
		if raw.startswith("["):
			try:
				parsed = frappe.parse_json(raw)
				if isinstance(parsed, list | tuple | set):
					return {str(item).strip() for item in parsed if item and str(item).strip()}
			except Exception:
				pass
		return {part.strip() for part in raw.split(",") if part.strip()}
	if isinstance(value, list | tuple | set):
		return {str(item).strip() for item in value if item and str(item).strip()}
	return {str(value).strip()} if str(value).strip() else set()


def _collect_salary_entries(
	from_date: str,
	to_date: str,
	*,
	supplier: str | None = None,
	cutter: str | None = None,
	employee: str | list[str] | None = None,
	lot: str | None = None,
) -> list[dict]:
	start = getdate(from_date)
	end = getdate(to_date)
	if start > end:
		frappe.throw(_("From Date cannot be after To Date."))

	employee_filter = _parse_multi_values(employee)
	cutter_records = {rec["name"]: rec for rec in get_cutter_records()}

	ls_filters: dict = {"status": "Label Printed", "cutter": ["is", "set"]}
	if cutter:
		ls_filters["cutter"] = cutter
	if lot:
		ls_filters["lot"] = lot

	laysheets = frappe.get_all(
		"SD YRP Cutting LaySheet",
		filters=ls_filters,
		fields=[
			"name",
			"lot",
			"cutting_plan",
			"cutter",
			"posting_date",
			"bundle_generated_date",
			"total_no_of_pieces",
			"goods_received_note",
			"lay_no",
		],
		order_by="posting_date asc, creation asc",
		limit_page_length=0,
	)
	if not laysheets:
		return []

	grn_names = [row.goods_received_note for row in laysheets if row.goods_received_note]
	grn_map = {}
	if grn_names:
		for grn in frappe.get_all(
			"YRP Goods Received Note",
			filters={"name": ["in", grn_names], "docstatus": 1},
			fields=[
				"name",
				"against_id",
				"posting_date",
				"actual_date",
				"total_received_quantity",
				"total",
				"item",
				"supplier",
				"production_detail",
			],
			limit_page_length=0,
		):
			grn_map[grn.name] = grn

	plan_names = list({row.cutting_plan for row in laysheets if row.cutting_plan})
	plan_map = {}
	if plan_names:
		for plan in frappe.get_all(
			"SD YRP Cutting Plan",
			filters={"name": ["in", plan_names]},
			fields=["name", "work_order", "item", "production_detail", "cutting_location"],
			limit_page_length=0,
		):
			plan_map[plan.name] = plan

	wo_names = list(
		{
			*(grn.against_id for grn in grn_map.values() if grn.get("against_id")),
			*(plan.work_order for plan in plan_map.values() if plan.get("work_order")),
		}
	)
	wo_map = {}
	if wo_names:
		for wo in frappe.get_all(
			"YRP Work Order",
			filters={"name": ["in", wo_names]},
			fields=["name", "supplier", "supplier_name", "item", "process_cost", "production_detail"],
			limit_page_length=0,
		):
			wo_map[wo.name] = wo

	ls_names = [row.name for row in laysheets]
	manual_by_ls: dict[str, dict[str, dict[str, float]]] = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))
	for mrow in frappe.get_all(
		"SD YRP Cutting LaySheet Manual Item",
		filters={"parent": ["in", ls_names], "multiplier": [">", 0]},
		fields=["parent", "colour", "size", "quantity"],
		limit_page_length=0,
	):
		colour_val = attribute_value(mrow.colour) or ""
		size_val = attribute_value(mrow.size) or ""
		manual_by_ls[mrow.parent][colour_val][size_val] += flt(mrow.quantity)

	bundle_by_ls: dict[str, dict[str, dict[str, float]]] = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))
	non_manual_ls = [name for name in ls_names if name not in manual_by_ls]
	if non_manual_ls:
		for brow in frappe.get_all(
			"SD YRP Cutting LaySheet Bundle",
			filters={"parent": ["in", non_manual_ls]},
			fields=["parent", "colour", "size", "quantity"],
			limit_page_length=0,
		):
			colour_val = attribute_value(brow.colour) or ""
			size_val = attribute_value(brow.size) or ""
			bundle_by_ls[brow.parent][colour_val][size_val] += flt(brow.quantity)

	ipd_panel_cache: dict[str, float] = {}
	ipd_sizes_cache: dict[str, list[str]] = {}
	pc_rate_cache: dict[tuple[str, str], float | None] = {}

	def _ipd_sizes(ipd_name: str) -> list[str]:
		if not ipd_name:
			return []
		if ipd_name not in ipd_sizes_cache:
			try:
				ipd_sizes_cache[ipd_name] = list(get_ipd_primary_values(ipd_name) or [])
			except Exception:
				ipd_sizes_cache[ipd_name] = []
		return ipd_sizes_cache[ipd_name]

	entries = []
	for ls in laysheets:
		grn = grn_map.get(ls.goods_received_note) if ls.goods_received_note else None
		if ls.goods_received_note and not grn:
			# Linked GRN was cancelled or not submitted
			continue
		entry_date_raw = (
			(grn.get("actual_date") if grn else None)
			or (grn.get("posting_date") if grn else None)
			or ls.get("bundle_generated_date")
			or ls.get("posting_date")
		)
		if not entry_date_raw:
			continue
		entry_date = getdate(entry_date_raw)
		if entry_date < start or entry_date > end:
			continue

		plan = plan_map.get(ls.cutting_plan) or {}
		wo_name = (grn.get("against_id") if grn else None) or plan.get("work_order") or ""
		wo = wo_map.get(wo_name) or {}

		unit_supplier = (grn.get("supplier") if grn else None) or wo.get("supplier") or ""
		if supplier and unit_supplier != supplier:
			continue

		cutter_info = cutter_records.get(ls.cutter) or {}
		emp_id = cutter_info.get("employee") or ""
		if employee_filter and emp_id not in employee_filter:
			continue

		item = (grn.get("item") if grn else None) or wo.get("item") or plan.get("item") or ""
		ipd_name = (
			(grn.get("production_detail") if grn else None)
			or wo.get("production_detail")
			or plan.get("production_detail")
			or ""
		)

		panel_qty = flt(
			(grn.get("total_received_quantity") if grn else None) or ls.get("total_no_of_pieces"), 3
		)
		panels_per_garment = _ipd_panel_count(ipd_name, ipd_panel_cache)
		size_order = _ipd_sizes(ipd_name)
		pc_rate = _process_cost_rate(item, wo.get("process_cost") or "", pc_rate_cache)

		# Build colour + size breakdowns (one row per colour on this LaySheet)
		colour_breakdowns: list[tuple[str, dict[str, float], float]] = []
		if ls.name in manual_by_ls:
			for col_name, sz_map in manual_by_ls[ls.name].items():
				clean_sizes = {k: flt(v, 3) for k, v in sz_map.items() if flt(v) > 0}
				total_col_qty = flt(sum(clean_sizes.values()), 3)
				if total_col_qty > 0:
					colour_breakdowns.append((col_name, clean_sizes, total_col_qty))
		elif ls.name in bundle_by_ls:
			for col_name, sz_map in bundle_by_ls[ls.name].items():
				clean_sizes = {
					k: flt(flt(v) / panels_per_garment, 3) for k, v in sz_map.items() if flt(v) > 0
				}
				total_col_qty = flt(sum(clean_sizes.values()), 3)
				if total_col_qty > 0:
					colour_breakdowns.append((col_name, clean_sizes, total_col_qty))

		# Scale breakdown qtys if partial panels were cut so sum matches panel_qty / panels_per_garment
		effective_total_qty = (
			flt(panel_qty / panels_per_garment, 3)
			if panel_qty > 0 and panels_per_garment > 0
			else flt(ls.get("total_no_of_pieces"), 3)
		)
		if not colour_breakdowns:
			colour_breakdowns = [("", {}, effective_total_qty)]
		else:
			breakdown_sum = flt(sum(row[2] for row in colour_breakdowns), 3)
			if breakdown_sum > 0 and effective_total_qty > 0 and abs(breakdown_sum - effective_total_qty) > 0.01:
				scale = effective_total_qty / breakdown_sum
				colour_breakdowns = [
					(
						col_name,
						{k: flt(v * scale, 3) for k, v in sz_map.items()},
						flt(col_qty * scale, 3),
					)
					for col_name, sz_map, col_qty in colour_breakdowns
				]

		total_grn_amount = flt(grn.get("total")) if grn else 0.0
		total_effective_sum = flt(sum(row[2] for row in colour_breakdowns), 3) or 1.0

		for col_name, sz_map, col_qty in colour_breakdowns:
			share = col_qty / total_effective_sum if total_effective_sum > 0 else 1.0
			qty, rate, salary = compute_entry_salary(
				cut_qty=col_qty,
				panel_qty=flt(panel_qty * share, 3),
				grn_total=flt(total_grn_amount * share, 2),
				process_cost_rate=pc_rate,
			)
			entries.append(
				{
					"entry_date": str(entry_date),
					"laysheet": ls.name,
					"lay_no": ls.get("lay_no"),
					"lot": ls.get("lot") or "",
					"item": item,
					"colour": col_name,
					"sizes": sz_map,
					"size_order": size_order,
					"supplier": unit_supplier,
					"supplier_name": wo.get("supplier_name") or unit_supplier,
					"work_order": wo_name,
					"grn": grn.get("name") if grn else "",
					"cutter": ls.cutter,
					"employee": emp_id,
					"employee_name": cutter_info.get("employee_name") or "",
					"branch": cutter_info.get("branch") or "",
					"department": cutter_info.get("department") or "",
					"designation": cutter_info.get("designation") or "",
					"cut_qty": qty,
					"panel_qty": flt(panel_qty * share, 3),
					"rate": rate,
					"salary": salary,
				}
			)

	return entries


@frappe.whitelist()
def get_cutter_salary_filter_options():
	"""Return selectable Cutters and mapped Employees for Cutter Salary Report filters."""
	require_cutter_salary_access()
	records = get_cutter_records()
	cutters = [
		{
			"value": rec["name"],
			"label": f"{rec['name']} ({rec['employee_name']})" if rec.get("employee_name") else rec["name"],
			"employee": rec.get("employee") or "",
			"branch": rec.get("branch") or "",
		}
		for rec in records
	]
	emp_seen = {}
	for rec in records:
		if rec.get("employee") and rec["employee"] not in emp_seen:
			desc = " · ".join(part for part in (rec.get("branch"), rec.get("department"), rec.get("designation")) if part)
			emp_seen[rec["employee"]] = {
				"value": rec["employee"],
				"label": f"{rec['employee_name']} ({rec['employee']})" if rec.get("employee_name") else rec["employee"],
				"branch": rec.get("branch") or "",
				**({"description": desc} if desc else {}),
			}
	employees = sorted(emp_seen.values(), key=lambda r: r["label"].lower())
	return {"cutters": cutters, "employees": employees}


@frappe.whitelist()
def get_cutter_salary_report(from_date, to_date, supplier=None, cutter=None, employee=None, lot=None):
	"""Generate Cutter Salary report grouped per employee with cut qty, rate, and total salary."""
	require_cutter_salary_access()
	if not from_date or not to_date:
		frappe.throw(_("From Date and To Date are required."))
	entries = _collect_salary_entries(
		from_date,
		to_date,
		supplier=supplier or None,
		cutter=cutter or None,
		employee=employee or None,
		lot=lot or None,
	)
	return build_cutter_salary_report(entries, from_date=str(getdate(from_date)), to_date=str(getdate(to_date)))


def _format_period_banner(from_date: str, to_date: str) -> str:
	start = getdate(from_date).strftime("%d/%m/%Y") if from_date else ""
	end = getdate(to_date).strftime("%d/%m/%Y") if to_date else ""
	return f"{start}  -  {end}" if start and end else (start or end)


def build_cutter_salary_workbook(report: dict) -> bytes:
	"""Build Excel workbook matching DAILY CUTTING AND WEEKLY SALARY format: RATE sheet + one sheet per cutter."""
	wb = openpyxl.Workbook()
	used_names: set[str] = set()

	thin_side = Side(style="thin", color="000000")
	medium_side = Side(style="medium", color="000000")
	cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)
	header_border = Border(left=medium_side, right=medium_side, top=medium_side, bottom=medium_side)
	center = Alignment(horizontal="center", vertical="center")
	left_center = Alignment(horizontal="left", vertical="center")

	period = report.get("period") or {}
	period_banner = _format_period_banner(period.get("from_date", ""), period.get("to_date", ""))

	# Sheet 1: RATE (matching reference "RATE" sheet: HAND CUTTING RATE | STYLE | UOM | RATE)
	rate_ws = wb.active
	rate_ws.title = _safe_sheet_name("RATE", used_names)
	rate_ws.merge_cells("A1:C1")
	rate_ws["A1"] = "HAND CUTTING RATE"
	rate_ws["A1"].font = Font(name="Times New Roman", size=12, bold=True)
	rate_ws["A1"].alignment = center
	for col in range(1, 4):
		rate_ws.cell(row=1, column=col).border = header_border

	rate_rows_seen = {}
	for emp in report.get("employees") or []:
		for item_row in emp.get("items") or []:
			key = (item_row.get("item") or "", flt(item_row.get("rate"), 3))
			if key[0] and key not in rate_rows_seen:
				rate_rows_seen[key] = (key[0].upper(), "PCS", key[1])

	for row_idx, (style_name, uom, rate_val) in enumerate(sorted(rate_rows_seen.values()), start=2):
		rate_ws.cell(row=row_idx, column=1, value=style_name).alignment = left_center
		rate_ws.cell(row=row_idx, column=2, value=uom).alignment = center
		rate_ws.cell(row=row_idx, column=3, value=rate_val).alignment = center
		for col in range(1, 4):
			c = rate_ws.cell(row=row_idx, column=col)
			c.font = Font(name="Times New Roman", size=11)
			c.border = header_border
	rate_ws.column_dimensions["A"].width = 32
	rate_ws.column_dimensions["B"].width = 12
	rate_ws.column_dimensions["C"].width = 12

	# One sheet per Cutter / Employee matching reference layout:
	# Row 1: merged yellow banner "DD/MM/YYYY  -  DD/MM/YYYY"
	# Row 2: DATE | STYLE | COLOUR | <sizes...> | TOTAL | DUZON/PCS | RATE | VALUE
	# Rows 3..N: entries with =SUM(...) for TOTAL, =<total> for DUZON/PCS, =<qty>*<rate> for VALUE
	# Final Row: [CUTTER NAME] | ... | [TOTAL] | =SUM(VALUE column)
	banner_font = Font(name="Times New Roman", size=22, bold=True)
	banner_fill = PatternFill(start_color="FFFF99", end_color="FFFF99", fill_type="solid")
	col_header_font = Font(name="Calibri", size=13, bold=True)
	data_font = Font(name="Times New Roman", size=11, bold=True)
	total_font = Font(name="Times New Roman", size=12, bold=True)

	for emp in report.get("employees") or []:
		cutter_title = (emp.get("cutter_display") or emp.get("employee_name") or "CUTTER").strip().upper()
		ws = wb.create_sheet(title=_safe_sheet_name(cutter_title, used_names))

		sizes = list(emp.get("sizes") or [])
		if not sizes:
			sizes = ["QTY"]

		headers = ["DATE", "STYLE", "COLOUR", *sizes, "TOTAL", "DUZON/PCS", "RATE", "VALUE"]
		header_colors = [
			"FFC7CE",  # DATE
			"C6EFCE",  # STYLE
			"FFEB9C",  # COLOUR
			*[SIZE_HEADER_PALETTE[idx % len(SIZE_HEADER_PALETTE)] for idx in range(len(sizes))],
			"E6E0EC",  # TOTAL
			"C3D69B",  # DUZON/PCS
			"4BACC6",  # RATE
			"D99694",  # VALUE
		]
		total_cols = len(headers)
		first_size_col = 4
		last_size_col = 3 + len(sizes)
		total_col_idx = last_size_col + 1
		pcs_col_idx = last_size_col + 2
		rate_col_idx = last_size_col + 3
		value_col_idx = last_size_col + 4

		first_size_letter = get_column_letter(first_size_col)
		last_size_letter = get_column_letter(last_size_col)
		total_letter = get_column_letter(total_col_idx)
		pcs_letter = get_column_letter(pcs_col_idx)
		rate_letter = get_column_letter(rate_col_idx)
		value_letter = get_column_letter(value_col_idx)

		# Row 1: Period banner
		ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=total_cols)
		ws.row_dimensions[1].height = 32
		banner_cell = ws.cell(row=1, column=1, value=period_banner)
		banner_cell.font = banner_font
		banner_cell.alignment = center
		for col in range(1, total_cols + 1):
			c = ws.cell(row=1, column=col)
			c.fill = banner_fill
			c.border = Border(
				top=medium_side,
				bottom=medium_side,
				left=medium_side if col == 1 else None,
				right=medium_side if col == total_cols else None,
			)

		# Row 2: Colored headers
		ws.row_dimensions[2].height = 26
		for col, (label, color_hex) in enumerate(zip(headers, header_colors, strict=True), start=1):
			c = ws.cell(row=2, column=col, value=label)
			c.font = col_header_font
			c.fill = PatternFill(start_color=color_hex, end_color=color_hex, fill_type="solid")
			c.alignment = center
			c.border = header_border

		# Data rows
		entries = emp.get("entries") or []
		row_cursor = 3
		for entry in entries:
			ws.row_dimensions[row_cursor].height = 20
			date_val = getdate(entry["entry_date"]) if entry.get("entry_date") else None
			date_cell = ws.cell(row=row_cursor, column=1, value=date_val)
			if date_val:
				date_cell.number_format = "D-MMM"
			ws.cell(row=row_cursor, column=2, value=(entry.get("item") or "").upper())
			ws.cell(row=row_cursor, column=3, value=(entry.get("colour") or "").upper())

			entry_sizes = entry.get("sizes") or {}
			if entry_sizes:
				for s_idx, size_label in enumerate(sizes):
					val = flt(entry_sizes.get(size_label), 3)
					if val > 0:
						ws.cell(row=row_cursor, column=first_size_col + s_idx, value=val)
			else:
				qty_val = flt(entry.get("cut_qty"), 3)
				if qty_val > 0:
					ws.cell(row=row_cursor, column=first_size_col, value=qty_val)

			ws.cell(
				row=row_cursor,
				column=total_col_idx,
				value=f"=SUM({first_size_letter}{row_cursor}:{last_size_letter}{row_cursor})",
			)
			ws.cell(row=row_cursor, column=pcs_col_idx, value=f"={total_letter}{row_cursor}")
			ws.cell(row=row_cursor, column=rate_col_idx, value=flt(entry.get("rate"), 3))
			val_cell = ws.cell(
				row=row_cursor,
				column=value_col_idx,
				value=f"={pcs_letter}{row_cursor}*{rate_letter}{row_cursor}",
			)
			val_cell.number_format = "#,##0.##"

			for col in range(1, total_cols + 1):
				c = ws.cell(row=row_cursor, column=col)
				c.font = data_font
				c.alignment = center
				c.border = Border(
					left=medium_side if col == 1 else thin_side,
					right=medium_side if col == total_cols else thin_side,
					top=thin_side,
					bottom=thin_side,
				)
			row_cursor += 1

		last_data_row = max(row_cursor - 1, 3)

		# Final Total row matching reference: [CUTTER NAME (A:B)] ... [TOTAL (D/E : RATE)] [VALUE =SUM(...)]
		total_row = row_cursor
		ws.row_dimensions[total_row].height = 24
		ws.merge_cells(start_row=total_row, start_column=1, end_row=total_row, end_column=2)
		ws.cell(row=total_row, column=1, value=cutter_title)

		total_label_start = min(5, rate_col_idx) if rate_col_idx >= 5 else min(4, rate_col_idx)
		ws.merge_cells(
			start_row=total_row,
			start_column=total_label_start,
			end_row=total_row,
			end_column=rate_col_idx,
		)
		ws.cell(row=total_row, column=total_label_start, value="TOTAL")

		sum_cell = ws.cell(
			row=total_row,
			column=value_col_idx,
			value=f"=SUM({value_letter}3:{value_letter}{last_data_row})" if entries else 0,
		)
		sum_cell.number_format = "#,##0.##"

		for col in range(1, total_cols + 1):
			c = ws.cell(row=total_row, column=col)
			c.font = total_font
			c.alignment = center
			if col in (1, 2):
				c.fill = banner_fill
			c.border = Border(
				top=medium_side,
				bottom=medium_side,
				left=medium_side if col in (1, 3, value_col_idx) else None,
				right=medium_side if col in (2, total_cols) else None,
			)

		# Column widths matching clean readable proportions
		ws.column_dimensions["A"].width = 12
		ws.column_dimensions["B"].width = 24
		ws.column_dimensions["C"].width = 16
		for s_idx in range(len(sizes)):
			ws.column_dimensions[get_column_letter(first_size_col + s_idx)].width = 11
		ws.column_dimensions[total_letter].width = 12
		ws.column_dimensions[pcs_letter].width = 14
		ws.column_dimensions[rate_letter].width = 11
		ws.column_dimensions[value_letter].width = 13

	output = BytesIO()
	wb.save(output)
	return output.getvalue()


@frappe.whitelist()
def download_cutter_salary_excel(from_date, to_date, supplier=None, cutter=None, employee=None, lot=None):
	"""Download the Cutter Salary Generation Report as an Excel (.xlsx) workbook."""
	report = get_cutter_salary_report(
		from_date=from_date,
		to_date=to_date,
		supplier=supplier,
		cutter=cutter,
		employee=employee,
		lot=lot,
	)
	content = build_cutter_salary_workbook(report)
	filename = f"Cutter_Salary_{report['period']['from_date']}_to_{report['period']['to_date']}.xlsx"
	frappe.local.response.filename = filename
	frappe.local.response.filecontent = content
	frappe.local.response.type = "binary"
