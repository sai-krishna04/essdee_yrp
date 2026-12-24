from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from essdee_yrp.supplier_bill import reading, scans
from essdee_yrp.supplier_bill.test_supplier_bill import _bill_tracking, _jpeg_bytes, _pdf_bytes

ENQUEUE = "frappe.enqueue"


def _scan(doctype, docname):
	doc = frappe.get_doc(
		{
			"doctype": "Scanned Document",
			"_doctype": doctype,
			"_docname": docname,
			"scanner_layout": "Test Layout",
		}
	)
	doc.flags.ignore_links = True
	with patch(ENQUEUE):
		doc.insert(ignore_permissions=True)
	return doc


def _page(scan):
	detail = frappe.get_doc(
		{
			"doctype": "Scanned Document Detail",
			"scanner_document": scan.name,
			"page_no": 1,
			"layout_type": "Single Page",
			"page_type": "Front",
			"title": "Supplier Bill",
			"is_deleted": 0,
		}
	).insert(ignore_permissions=True, ignore_links=True)
	file = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": f"{detail.name}.jpeg",
			"content": _jpeg_bytes(),
			"is_private": 1,
			"attached_to_doctype": "Scanned Document Detail",
			"attached_to_name": detail.name,
			"attached_to_field": "attachment",
		}
	).insert(ignore_permissions=True)
	detail.db_set("attachment", file.file_url)
	return detail, file


def _older(scan):
	frappe.db.set_value(
		"Scanned Document",
		scan.name,
		"creation",
		frappe.utils.add_to_date(None, hours=-1),
		update_modified=False,
	)


class TestBillTrackingScans(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.bill = _bill_tracking(frappe.get_all("Supplier", pluck="name", limit=1)[0])

	def test_saving_a_bill_tracking_scan_queues_the_supplier_bill(self):
		with patch(ENQUEUE) as enqueue:
			scans.on_scanned_document_update(
				frappe._dict(name="DOC_SCAN-1", _doctype="YRP Bill Tracking", _docname=self.bill.name)
			)
		self.assertEqual(
			enqueue.call_args.args[0], "essdee_yrp.supplier_bill.scans.attach_scan_as_supplier_bill"
		)
		self.assertEqual(enqueue.call_args.kwargs["scan"], "DOC_SCAN-1")
		self.assertTrue(enqueue.call_args.kwargs["enqueue_after_commit"])

	def test_scans_of_other_doctypes_are_left_alone(self):
		with patch(ENQUEUE) as enqueue:
			scans.on_scanned_document_update(
				frappe._dict(name="DOC_SCAN-1", _doctype="Purchase Invoice", _docname="PI-1")
			)
		enqueue.assert_not_called()

	def test_scan_pdf_becomes_the_supplier_bill_and_is_read(self):
		scan = _scan("YRP Bill Tracking", self.bill.name)
		with (
			patch.object(scans, "get_scan_pdf_content", return_value=_pdf_bytes(1)),
			patch(ENQUEUE) as enqueue,
		):
			file_url = scans.attach_scan_as_supplier_bill(scan.name)
		self.assertTrue(file_url.endswith(".pdf"))
		self.assertEqual(
			frappe.db.get_value("YRP Bill Tracking", self.bill.name, "sd_yrp_supplier_bill"), file_url
		)
		self.assertTrue(
			frappe.db.exists(
				"File",
				{
					"file_url": file_url,
					"attached_to_name": self.bill.name,
					"attached_to_field": "sd_yrp_supplier_bill",
				},
			)
		)
		self.assertEqual(reading.get_stored_reading(self.bill.name)["status"], "Pending")
		self.assertEqual(enqueue.call_args.kwargs["file_url"], file_url)

	def test_scan_pdf_uses_the_scanner_print_layout(self):
		with (
			patch.object(scans, "get_print_html", return_value="<p>x</p>") as html,
			patch.object(scans, "get_pdf", return_value=b"%PDF") as pdf,
		):
			self.assertEqual(scans.get_scan_pdf_content("DOC_SCAN-1"), b"%PDF")
		html.assert_called_once_with("DOC_SCAN-1")
		self.assertEqual(pdf.call_args.kwargs["options"]["page-size"], "A4")

	def test_lists_the_bill_tracking_scans_with_page_counts(self):
		scan = _scan("YRP Bill Tracking", self.bill.name)
		frappe.get_doc(
			{
				"doctype": "Scanned Document Detail",
				"scanner_document": scan.name,
				"page_no": 1,
				"layout_type": "Single Page",
				"page_type": "Front",
				"title": "Supplier Bill",
				"is_deleted": 0,
			}
		).insert(ignore_permissions=True, ignore_links=True)
		rows = scans.get_bill_tracking_scans(self.bill.name)
		self.assertEqual([(row.name, row.pages) for row in rows], [(scan.name, 1)])

	def test_a_new_scan_deletes_the_bill_trackings_older_scans(self):
		old = _scan("YRP Bill Tracking", self.bill.name)
		old_page, old_file = _page(old)
		_older(old)
		other_bill = _bill_tracking(self.bill.supplier)
		other = _scan("YRP Bill Tracking", other_bill.name)
		_older(other)
		elsewhere = _scan("Purchase Invoice", "PI-TEST-1")
		_older(elsewhere)
		new = _scan("YRP Bill Tracking", self.bill.name)
		with patch.object(scans, "get_scan_pdf_content", return_value=_pdf_bytes(1)), patch(ENQUEUE):
			scans.attach_scan_as_supplier_bill(new.name)
		self.assertFalse(frappe.db.exists("Scanned Document", old.name))
		self.assertFalse(frappe.db.exists("Scanned Document Detail", old_page.name))
		self.assertFalse(frappe.db.exists("File", old_file.name))
		for kept in (new, other, elsewhere):
			self.assertTrue(frappe.db.exists("Scanned Document", kept.name), kept.name)

	def test_older_scans_stay_when_the_scan_cannot_be_attached(self):
		old = _scan("YRP Bill Tracking", self.bill.name)
		_older(old)
		new = _scan("YRP Bill Tracking", self.bill.name)
		with patch.object(scans, "get_scan_pdf_content", side_effect=frappe.ValidationError("PDF failed")):
			with self.assertRaises(frappe.ValidationError):
				scans.attach_scan_as_supplier_bill(new.name)
		self.assertTrue(frappe.db.exists("Scanned Document", old.name))
