import re
from collections import Counter

import frappe
from frappe import _
from yrp.yrp.doctype.yrp_purchase_invoice.yrp_purchase_invoice import get_eligible_grns

from essdee_yrp.supplier_bill.extraction import delete_page_files, read_supplier_bill
from essdee_yrp.supplier_bill.reading import DONE, get_stored_reading, start_reading, store_reading

BILL_TRACKING_DOCTYPE = "YRP Bill Tracking"
GRN_DOCTYPE = "YRP Goods Received Note"
SUPPLIER_BILL_FIELD = "sd_yrp_supplier_bill"
AGAINST_OPTIONS = ("Purchase Order", "YRP Work Order")
GRN_NUMBER = re.compile(r"(?<![A-Z])(YRP-)?GRN-(\d{4})-(\d{1,5})(-\d{1,2})?(?!\d)")


def normalize_grn_number(text: str | None) -> str | None:
	"""Canonical GRN name from model text, such as `yrp grn 2026 1363` -> `YRP-GRN-2026-01363`."""
	compact = re.sub(r"[\s_./]+", "-", str(text or "").strip().upper())
	match = GRN_NUMBER.search(re.sub(r"-{2,}", "-", compact))
	if not match:
		return None
	prefix, year, number, amendment = match.groups()
	return f"{prefix or ''}GRN-{year}-{int(number):05d}{amendment or ''}"


def _resolve_supplier(bill, references) -> str | None:
	if bill.supplier:
		return bill.supplier
	gstin = references.get("supplier_gstin")
	return frappe.db.get_value("Supplier", {"gstin": gstin, "disabled": 0}, "name") if gstin else None


def _is_same_grn(name, number) -> bool:
	"""Same GRN or its amendment; a misread number without the YRP- prefix also matches."""
	return any(name == base or name.startswith(base + "-") for base in (number, "YRP-" + number))


def _eligible_match(supplier, number):
	for against in AGAINST_OPTIONS:
		for row in get_eligible_grns(supplier, against, search_text=number, limit=20):
			if _is_same_grn(row.name, number):
				return row.name, against
	return None, None


def _unmatched_reason(supplier, number) -> str:
	if frappe.db.exists(GRN_DOCTYPE, {"name": ["like", f"%{number}%"], "supplier": supplier}):
		return _("Already billed on another Purchase Invoice, or not submitted.")
	return _("Not found for supplier {0}.").format(supplier)


@frappe.whitelist()
def get_supplier_bill_grns(bill_tracking: str) -> dict:
	"""Supplier, Against and unbilled GRNs read from a Bill Tracking's uploaded supplier bill."""
	bill = frappe.get_doc(BILL_TRACKING_DOCTYPE, bill_tracking)
	bill.check_permission("read")
	file_url = bill.get(SUPPLIER_BILL_FIELD)
	if not file_url:
		frappe.throw(_("Upload the supplier bill on Bill Tracking {0} first.").format(bill.name))
	stored = get_stored_reading(bill.name)
	is_stored = stored.get("status") == DONE and stored.get("file_url") == file_url
	references = stored if is_stored else read_supplier_bill(file_url, bill.name)
	supplier = _resolve_supplier(bill, references)
	if not supplier:
		frappe.throw(_("Set the supplier on Bill Tracking {0}.").format(bill.name))
	numbers = list(dict.fromkeys(filter(None, map(normalize_grn_number, references["grn_numbers"]))))
	matches, unmatched = {}, []
	for number in numbers:
		name, against = _eligible_match(supplier, number)
		if name:
			matches[name] = against
		else:
			unmatched.append({"grn": number, "reason": _unmatched_reason(supplier, number)})
	against = Counter(matches.values()).most_common(1)[0][0] if matches else None
	unmatched += [
		{"grn": name, "reason": _("Against {0}, not {1}.").format(value, against)}
		for name, value in matches.items()
		if value != against
	]
	return {
		"supplier": supplier,
		"against": against,
		"grns": [name for name, value in matches.items() if value == against],
		"unmatched": unmatched,
		"read_grn_numbers": references["grn_numbers"],
	}


@frappe.whitelist()
def set_supplier_bill(bill_tracking: str, file_url: str | None = None) -> None:
	"""Attach or replace the supplier bill, also on a submitted Bill Tracking, and read it in the background."""
	bill = frappe.get_doc(BILL_TRACKING_DOCTYPE, bill_tracking)
	bill.check_permission("write")
	attach_supplier_bill(bill, file_url)


def attach_supplier_bill(bill, file_url: str | None) -> None:
	"""Set the supplier bill file and start reading it; callers check permission first."""
	bill.set(SUPPLIER_BILL_FIELD, file_url or None)
	bill.save(ignore_permissions=True)
	if file_url:
		start_reading(bill.name, file_url)
	else:
		store_reading(bill.name, None)


@frappe.whitelist()
def remove_supplier_bill(bill_tracking: str) -> None:
	"""Remove the supplier bill: clear the field and its reading, and delete the attached File."""
	bill = frappe.get_doc(BILL_TRACKING_DOCTYPE, bill_tracking)
	bill.check_permission("write")
	file_url = bill.get(SUPPLIER_BILL_FIELD)
	set_supplier_bill(bill.name, None)
	delete_page_files(bill.name)
	if not file_url:
		return
	for name in frappe.get_all(
		"File",
		filters={
			"attached_to_doctype": BILL_TRACKING_DOCTYPE,
			"attached_to_name": bill.name,
			"file_url": file_url,
		},
		pluck="name",
	):
		frappe.delete_doc("File", name, ignore_permissions=True)
