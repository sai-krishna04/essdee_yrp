"""Filter SD YRP Cutter records by linked Employee's branch, department, and designation."""

from __future__ import annotations

import re

import frappe
from frappe import _

LOCATION_FIELD = "sd_yrp_cutting_location"


def get_unit_location(supplier):
	"""Cutting Location of a supplier when configured on Supplier, else None."""
	if not supplier or not frappe.get_meta("Supplier").has_field(LOCATION_FIELD):
		return None
	return frappe.db.get_value("Supplier", supplier, LOCATION_FIELD) or None

INACTIVE_EMPLOYEE_STATUSES = {"Left", "Inactive"}
UNIT_NOISE_WORDS = {
	"cutting",
	"cutter",
	"unit",
	"factory",
	"branch",
	"department",
	"dept",
	"division",
	"location",
	"store",
	"warehouse",
	"seed",
	"simple",
	"essdee",
	"sd",
	"yrp",
	"plant",
	"section",
	"work",
	"works",
}


def normalize_unit_text(value) -> str:
	"""Lowercase, strip ERPNext company suffix (' - EKMPL'), normalize punctuation and double letters."""
	text = str(value or "").strip()
	if not text:
		return ""
	# Strip standard ERPNext company suffix like "Cutting - EKMPL"
	text = re.sub(r"\s+-\s+[A-Za-z0-9]{2,10}$", "", text)
	text = re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()
	# Collapse repeated characters so chengappalli / chengappali / chengapalli / chengapali all match
	return re.sub(r"([a-z])\1+", r"\1", text)


NORMALIZED_NOISE_WORDS = {normalize_unit_text(word) for word in UNIT_NOISE_WORDS}


def extract_unit_tokens(cutting_location=None, supplier=None, supplier_name=None) -> tuple[list[str], list[str]]:
	"""Return (significant_tokens, full_normalized_targets) for a cutting unit context."""
	primary = (cutting_location or "").strip()
	candidates = [primary] if primary else [supplier_name or "", supplier or ""]
	full_targets = []
	tokens = []
	for raw in candidates:
		norm = normalize_unit_text(raw)
		if not norm:
			continue
		if norm not in full_targets:
			full_targets.append(norm)
		for word in norm.split():
			if len(word) >= 3 and word not in NORMALIZED_NOISE_WORDS and word not in tokens:
				tokens.append(word)
	return tokens, full_targets


def resolve_cutting_unit_context(
	*,
	cutting_location=None,
	supplier=None,
	work_order=None,
	cutting_plan=None,
	cutting_order=None,
) -> dict:
	"""Resolve cutting_location, supplier, and supplier_name from any cutting context."""
	loc = (cutting_location or "").strip()
	sup = (supplier or "").strip()
	sup_name = ""

	if work_order and not sup and frappe.db.exists("YRP Work Order", work_order):
		sup = frappe.db.get_value("YRP Work Order", work_order, "supplier") or ""

	if cutting_plan and not loc and frappe.db.exists("SD YRP Cutting Plan", cutting_plan):
		plan = frappe.db.get_value(
			"SD YRP Cutting Plan", cutting_plan, ["cutting_location", "work_order"], as_dict=True
		)
		if plan:
			loc = (plan.get("cutting_location") or "").strip()
			if not sup and plan.get("work_order"):
				sup = frappe.db.get_value("YRP Work Order", plan.work_order, "supplier") or ""

	if cutting_order and not loc and frappe.db.exists("SD YRP Cutting Order", cutting_order):
		co_loc = frappe.db.get_value("SD YRP Cutting Order", cutting_order, "cutting_location")
		if co_loc:
			loc = str(co_loc).strip()

	if sup and frappe.db.exists("Supplier", sup):
		sup_name = frappe.db.get_value("Supplier", sup, "supplier_name") or sup
		if not loc:
			loc = get_unit_location(sup) or ""

	return {"cutting_location": loc, "supplier": sup, "supplier_name": sup_name}


def _cutter_description(record: dict) -> str:
	parts = []
	for key in ("employee_name", "branch", "department", "designation"):
		val = (record.get(key) or "").strip()
		if val and val not in parts:
			parts.append(val)
	return " · ".join(parts)


def get_cutter_records() -> list[dict]:
	"""Return all active SD YRP Cutter records enriched with live Employee department, branch, and designation."""
	meta = frappe.get_meta("SD YRP Cutter")
	fields = ["name"]
	for fieldname in ("employee", "employee_name", "branch", "department", "designation"):
		if meta.has_field(fieldname):
			fields.append(fieldname)

	rows = frappe.get_all("SD YRP Cutter", fields=fields, order_by="name asc", limit_page_length=0)
	emp_ids = sorted({row.get("employee") for row in rows if row.get("employee")})
	emp_map = {}
	if emp_ids:
		for emp in frappe.get_all(
			"Employee",
			filters={"name": ["in", emp_ids]},
			fields=["name", "employee_name", "branch", "department", "designation", "status"],
			limit_page_length=0,
		):
			emp_map[emp.name] = emp

	records = []
	for row in rows:
		emp_id = row.get("employee") or ""
		emp = emp_map.get(emp_id) or {}
		if emp and emp.get("status") in INACTIVE_EMPLOYEE_STATUSES:
			continue
		rec = {
			"name": row.name,
			"employee": emp_id,
			"employee_name": emp.get("employee_name") or row.get("employee_name") or "",
			"branch": emp.get("branch") or row.get("branch") or "",
			"department": emp.get("department") or row.get("department") or "",
			"designation": emp.get("designation") or row.get("designation") or "",
		}
		rec["description"] = _cutter_description(rec)
		records.append(rec)
	return records


def has_any_employee_mapping(records: list[dict]) -> bool:
	return any(
		r.get("employee") or r.get("branch") or r.get("department") or r.get("designation")
		for r in records
	)


def cutter_matches_unit(record: dict, tokens: list[str], full_targets: list[str]) -> bool:
	"""True when the cutter's Employee branch, department, or designation matches the cutting unit."""
	haystacks = [
		normalize_unit_text(record.get("branch")),
		normalize_unit_text(record.get("department")),
		normalize_unit_text(record.get("designation")),
	]
	combined = " ".join(part for part in haystacks if part).strip()
	if not combined:
		return False
	for target in full_targets:
		if target and any(target == part or target in part for part in haystacks if part):
			return True
	if tokens and all(token in combined for token in tokens):
		return True
	return False


def filter_cutters_for_unit(
	records: list[dict],
	*,
	cutting_location=None,
	supplier=None,
	supplier_name=None,
) -> list[dict]:
	"""Filter cutter records to those matching the cutting unit via Employee branch/department/designation."""
	tokens, full_targets = extract_unit_tokens(
		cutting_location=cutting_location,
		supplier=supplier,
		supplier_name=supplier_name,
	)
	if not tokens and not full_targets:
		return list(records)
	# Preserve legacy behavior when no SD YRP Cutter has Employee details mapped yet.
	if not has_any_employee_mapping(records):
		return list(records)
	return [rec for rec in records if cutter_matches_unit(rec, tokens, full_targets)]


def get_cutters_for_unit(
	*,
	cutting_location=None,
	supplier=None,
	work_order=None,
	cutting_plan=None,
	cutting_order=None,
	with_details: bool = False,
):
	"""Return cutter names (or detail dicts) eligible for the given cutting unit context."""
	ctx = resolve_cutting_unit_context(
		cutting_location=cutting_location,
		supplier=supplier,
		work_order=work_order,
		cutting_plan=cutting_plan,
		cutting_order=cutting_order,
	)
	records = get_cutter_records()
	filtered = filter_cutters_for_unit(
		records,
		cutting_location=ctx["cutting_location"],
		supplier=ctx["supplier"],
		supplier_name=ctx["supplier_name"],
	)
	if with_details:
		return filtered
	return [rec["name"] for rec in filtered]


def validate_cutter_for_unit(
	cutter: str,
	*,
	cutting_location=None,
	supplier=None,
	work_order=None,
	cutting_plan=None,
	cutting_order=None,
) -> None:
	"""Ensure `cutter` belongs to the cutting unit when employee mapping is configured."""
	if not cutter:
		return
	ctx = resolve_cutting_unit_context(
		cutting_location=cutting_location,
		supplier=supplier,
		work_order=work_order,
		cutting_plan=cutting_plan,
		cutting_order=cutting_order,
	)
	tokens, full_targets = extract_unit_tokens(
		cutting_location=ctx["cutting_location"],
		supplier=ctx["supplier"],
		supplier_name=ctx["supplier_name"],
	)
	if not tokens and not full_targets:
		return
	records = get_cutter_records()
	if not has_any_employee_mapping(records):
		return
	allowed = {rec["name"] for rec in filter_cutters_for_unit(records, **ctx)}
	if cutter not in allowed:
		unit_label = ctx["cutting_location"] or ctx["supplier_name"] or ctx["supplier"]
		frappe.throw(
			_("Cutter {0} is not mapped to cutting unit {1}.").format(
				frappe.bold(cutter), frappe.bold(unit_label)
			)
		)


def _extract_context_from_filters(filters) -> dict:
	ctx = {}
	if isinstance(filters, dict):
		for key in ("cutting_location", "supplier", "work_order", "cutting_plan", "cutting_order"):
			if filters.get(key):
				ctx[key] = filters[key]
	elif isinstance(filters, list | tuple):
		for row in filters:
			if isinstance(row, list | tuple) and len(row) >= 3:
				field = row[-3]
				val = row[-1]
				if field in ("cutting_location", "supplier", "work_order", "cutting_plan", "cutting_order") and val:
					ctx[field] = val
	return ctx


def _matches_search_text(record: dict, txt: str) -> bool:
	needle = (txt or "").strip().lower()
	if not needle:
		return True
	haystack = " ".join(
		str(record.get(key) or "")
		for key in ("name", "employee", "employee_name", "branch", "department", "designation")
	).lower()
	return needle in haystack


def search_cutters_for_link(txt="", filters=None, page_length=20) -> list[dict]:
	"""Return /web link_search options for SD YRP Cutter filtered by unit context."""
	frappe.has_permission("SD YRP Cutter", "select", throw=True)
	ctx = _extract_context_from_filters(filters)
	records = get_cutters_for_unit(**ctx, with_details=True)
	matches = [rec for rec in records if _matches_search_text(rec, txt)]
	limit = int(page_length or 20)
	return [
		{
			"name": rec["name"],
			"label": rec["name"],
			**({"description": rec["description"]} if rec.get("description") else {}),
		}
		for rec in matches[:limit]
	]


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def cutter_query(doctype, txt, searchfield, start, page_len, filters):
	"""Desk standard query for SD YRP Cutter filtered by Employee branch/department/designation."""
	ctx = _extract_context_from_filters(filters)
	records = get_cutters_for_unit(**ctx, with_details=True)
	matches = [rec for rec in records if _matches_search_text(rec, txt)]
	sliced = matches[int(start or 0) : int(start or 0) + int(page_len or 20)]
	return [
		(rec["name"], rec["description"]) if rec.get("description") else (rec["name"],)
		for rec in sliced
	]
