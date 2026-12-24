import json

import frappe
from frappe import _

from essdee_yrp.supplier_bill.extraction import read_supplier_bill

BILL_TRACKING_DOCTYPE = "YRP Bill Tracking"
SUPPLIER_BILL_FIELD = "sd_yrp_supplier_bill"
SUPPLIER_BILL_DATA_FIELD = "sd_yrp_supplier_bill_data"
PENDING, DONE, FAILED = "Pending", "Done", "Failed"
READING_TIMEOUT_SECONDS = 600


def get_stored_reading(bill_tracking: str) -> dict:
	"""Stored background reading of a Bill Tracking's supplier bill, or an empty dict."""
	value = frappe.db.get_value(BILL_TRACKING_DOCTYPE, bill_tracking, SUPPLIER_BILL_DATA_FIELD)
	if not value:
		return {}
	return value if isinstance(value, dict) else json.loads(value)


def store_reading(bill_tracking: str, reading: dict | None) -> None:
	frappe.db.set_value(
		BILL_TRACKING_DOCTYPE,
		bill_tracking,
		SUPPLIER_BILL_DATA_FIELD,
		json.dumps(reading) if reading else None,
		update_modified=False,
	)


def start_reading(bill_tracking: str, file_url: str) -> None:
	"""Mark the bill Pending and read it in a background job after this request commits."""
	store_reading(bill_tracking, {"status": PENDING, "file_url": file_url})
	frappe.enqueue(
		"essdee_yrp.supplier_bill.reading.read_and_store",
		queue="long",
		timeout=READING_TIMEOUT_SECONDS,
		enqueue_after_commit=True,
		bill_tracking=bill_tracking,
		file_url=file_url,
	)


def read_and_store(bill_tracking: str, file_url: str) -> None:
	"""Background job: read the bill and store Done or Failed, unless the file was replaced meanwhile."""
	try:
		references = read_supplier_bill(file_url, bill_tracking)
		reading = {"status": DONE, "file_url": file_url, "error": "", **references}
	except Exception as error:
		frappe.log_error(f"Supplier bill reading failed for {bill_tracking}")
		reading = {"status": FAILED, "file_url": file_url, "error": str(error) or type(error).__name__}
	if frappe.db.get_value(BILL_TRACKING_DOCTYPE, bill_tracking, SUPPLIER_BILL_FIELD) != file_url:
		return
	store_reading(bill_tracking, reading)


@frappe.whitelist()
def get_supplier_bill_reading(bill_tracking: str) -> dict:
	"""Status of the supplier bill reading for the /web card, without the raw model reply."""
	frappe.get_doc(BILL_TRACKING_DOCTYPE, bill_tracking).check_permission("read")
	reading = get_stored_reading(bill_tracking)
	reading.pop("raw", None)
	return reading


@frappe.whitelist()
def reread_supplier_bill(bill_tracking: str) -> dict:
	"""Read the uploaded supplier bill again in the background."""
	bill = frappe.get_doc(BILL_TRACKING_DOCTYPE, bill_tracking)
	bill.check_permission("write")
	file_url = bill.get(SUPPLIER_BILL_FIELD)
	if not file_url:
		frappe.throw(_("Upload the supplier bill on Bill Tracking {0} first.").format(bill.name))
	start_reading(bill.name, file_url)
	return get_supplier_bill_reading(bill.name)
