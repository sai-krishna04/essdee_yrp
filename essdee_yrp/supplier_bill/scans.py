import frappe
from frappe.utils.pdf import get_pdf
from frappe_tools.frappe_tools.doctype.scanned_document.scanned_document import get_print_html
from frappe_tools.utils import save_file_always_new

from essdee_yrp.supplier_bill.grns import BILL_TRACKING_DOCTYPE, SUPPLIER_BILL_FIELD, attach_supplier_bill

SCANNED_DOCUMENT_DOCTYPE = "Scanned Document"
SCANNED_DOCUMENT_DETAIL_DOCTYPE = "Scanned Document Detail"
# Same options as frappe_tools get_scan_pdf, so the Supplier Bill matches the scanner's Print PDF.
SCAN_PDF_OPTIONS = {
	"page-size": "A4",
	"dpi": 96,
	"image-quality": 55,
	"disable-smart-shrinking": "",
	"print-media-type": "",
}


def on_scanned_document_update(doc, method=None) -> None:
	"""Doc event: a saved Bill Tracking scan becomes its Supplier Bill once the request commits."""
	if doc.get("_doctype") != BILL_TRACKING_DOCTYPE or not doc.get("_docname"):
		return
	frappe.enqueue(
		"essdee_yrp.supplier_bill.scans.attach_scan_as_supplier_bill",
		queue="short",
		enqueue_after_commit=True,
		scan=doc.name,
	)


def get_scan_pdf_content(scan: str) -> bytes:
	return get_pdf(get_print_html(scan), options=dict(SCAN_PDF_OPTIONS))


def attach_scan_as_supplier_bill(scan: str) -> str:
	"""Background job: convert the scan to PDF, store it as the Supplier Bill and start reading it."""
	doc = frappe.get_doc(SCANNED_DOCUMENT_DOCTYPE, scan)
	if doc._doctype != BILL_TRACKING_DOCTYPE:
		frappe.throw(frappe._("Scanned Document {0} is not for a Bill Tracking.").format(scan))
	file_doc = save_file_always_new(
		f"{doc._docname}_scan_{scan}.pdf",
		get_scan_pdf_content(scan),
		BILL_TRACKING_DOCTYPE,
		doc._docname,
		is_private=1,
		df=SUPPLIER_BILL_FIELD,
	)
	attach_supplier_bill(frappe.get_doc(BILL_TRACKING_DOCTYPE, doc._docname), file_doc.file_url)
	delete_older_scans(doc)
	return file_doc.file_url


def delete_older_scans(scan) -> None:
	"""Keep one scan per Bill Tracking: delete its older scans the way the scanner does."""
	for name in frappe.get_all(
		SCANNED_DOCUMENT_DOCTYPE,
		filters={
			"_doctype": BILL_TRACKING_DOCTYPE,
			"_docname": scan._docname,
			"creation": ["<", scan.creation],
		},
		pluck="name",
	):
		details = frappe.get_all(
			SCANNED_DOCUMENT_DETAIL_DOCTYPE, filters={"scanner_document": name}, pluck="name"
		)
		frappe.delete_doc(SCANNED_DOCUMENT_DOCTYPE, name, ignore_permissions=True)
		for detail in details:
			frappe.delete_doc(SCANNED_DOCUMENT_DETAIL_DOCTYPE, detail, ignore_permissions=True)


@frappe.whitelist()
def get_bill_tracking_scans(bill_tracking: str) -> list[dict]:
	"""Scanned documents of a Bill Tracking for the /web popup, newest first, with page counts."""
	frappe.get_doc(BILL_TRACKING_DOCTYPE, bill_tracking).check_permission("read")
	scans = frappe.get_all(
		SCANNED_DOCUMENT_DOCTYPE,
		filters={"_doctype": BILL_TRACKING_DOCTYPE, "_docname": bill_tracking},
		fields=["name", "scanner_layout", "creation", "modified", "owner"],
		order_by="creation desc",
	)
	for scan in scans:
		scan.pages = frappe.db.count(
			SCANNED_DOCUMENT_DETAIL_DOCTYPE, {"scanner_document": scan.name, "is_deleted": 0}
		)
	return scans
