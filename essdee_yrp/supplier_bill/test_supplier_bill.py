import io
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from essdee_yrp.supplier_bill import extraction, grns, i2a, reading

READER = "essdee_yrp.supplier_bill.grns.read_supplier_bill"
JOB_READER = "essdee_yrp.supplier_bill.reading.read_supplier_bill"
ENQUEUE = "essdee_yrp.supplier_bill.reading.frappe.enqueue"


def _pdf_bytes(pages=2):
	import fitz

	document = fitz.open()
	for number in range(pages):
		document.new_page().insert_text((72, 72), f"Goods Received Note YRP-GRN-2026-0000{number}")
	return document.tobytes()


def _jpeg_bytes():
	from PIL import Image

	buffer = io.BytesIO()
	Image.new("RGB", (40, 30), "white").save(buffer, format="JPEG")
	return buffer.getvalue()


def _eligible_grn():
	billed = set(frappe.get_all("YRP Purchase Invoice GRN", pluck="grn", limit_page_length=0))
	for row in frappe.get_all(
		"YRP Goods Received Note",
		filters={"docstatus": 1, "purchase_invoice_name": ["is", "not set"], "supplier": ["is", "set"]},
		fields=["name", "supplier", "against"],
		order_by="creation desc",
		limit_page_length=200,
	):
		if row.name not in billed:
			return row
	return None


def _bill_tracking(supplier, file_url=None):
	bill = frappe.get_doc(
		{
			"doctype": "YRP Bill Tracking",
			"supplier": supplier,
			"bill_no": frappe.generate_hash(length=8),
			"bill_date": frappe.utils.today(),
			"received_date": frappe.utils.today(),
			"invoice_value": 100,
			"received_via": frappe.get_all("YRP Bill Tracking Received Via", pluck="name", limit=1)[0],
		}
	)
	bill.insert(ignore_permissions=True)
	if file_url:
		bill.db_set("sd_yrp_supplier_bill", file_url)
	return bill


class TestGrnNumberNormalisation(IntegrationTestCase):
	def test_pads_and_uppercases_yrp_grn_numbers(self):
		self.assertEqual(grns.normalize_grn_number("yrp-grn-2026-1363"), "YRP-GRN-2026-01363")

	def test_joins_numbers_split_by_spaces_or_lines(self):
		self.assertEqual(grns.normalize_grn_number("YRP GRN 2026\n01363"), "YRP-GRN-2026-01363")

	def test_keeps_amendment_suffix(self):
		self.assertEqual(grns.normalize_grn_number("YRP-GRN-2026-00679-1"), "YRP-GRN-2026-00679-1")

	def test_reads_legacy_grn_numbers(self):
		self.assertEqual(grns.normalize_grn_number("GRN-2627-7397"), "GRN-2627-07397")

	def test_rejects_other_document_numbers(self):
		for text in ("DC-2627-05862", "YRP-PO-2026-00147", "WO-2627-01585", "1708", ""):
			self.assertIsNone(grns.normalize_grn_number(text), text)


class TestBillPages(IntegrationTestCase):
	def test_renders_each_pdf_page_as_a_jpeg(self):
		pages = extraction.get_page_images(_pdf_bytes(2), "bill.pdf")
		self.assertEqual(len(pages), 2)
		self.assertTrue(pages[0].startswith(b"\xff\xd8"))

	def test_keeps_an_image_as_one_page(self):
		self.assertEqual(len(extraction.get_page_images(_jpeg_bytes(), "bill.jpeg")), 1)

	def test_maps_the_engine_fields(self):
		result = {
			"run": "I2A-RUN-1",
			"status": "Pending Review",
			"fields": {
				"supplier_name": {"value": "ABC"},
				"supplier_gstin": {"value": "33abc"},
				"grn_numbers": [{"value": "YRP-GRN-2026-1"}, {"value": ""}],
			},
		}
		references = extraction.map_engine_result(result)
		self.assertEqual(references["grn_numbers"], ["YRP-GRN-2026-1"])
		self.assertEqual(references["supplier_gstin"], "33ABC")
		self.assertEqual(references["run"], "I2A-RUN-1")
		self.assertIn("YRP-GRN-2026-1", references["raw"])

	def test_a_failed_engine_run_raises_its_error(self):
		with self.assertRaisesRegex(frappe.ValidationError, "Key limit exceeded"):
			extraction.map_engine_result({"status": "Failed", "error": "Key limit exceeded"})


class TestI2AReading(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.bill = _bill_tracking(frappe.get_all("Supplier", pluck="name", limit=1)[0])

	def test_runs_the_configured_action_on_the_bill_pages(self):
		frappe.db.set_single_value(
			"SD YRP MRP Settings", "supplier_bill_i2a_action", "Supplier Bill Extraction"
		)
		engine_result = {
			"run": "R-1",
			"status": "Pending Review",
			"fields": {"grn_numbers": [{"value": "GRN-2627-1"}]},
		}
		with (
			patch.object(extraction, "_read_file", return_value=(_pdf_bytes(2), "application/pdf")),
			patch.object(extraction.engine, "run", return_value=engine_result) as run,
		):
			references = extraction.read_supplier_bill("/private/files/bill.pdf", self.bill.name)
		self.assertEqual(references["grn_numbers"], ["GRN-2627-1"])
		self.assertEqual(run.call_args.args[0], "Supplier Bill Extraction")
		self.assertEqual(run.call_args.kwargs["reference"], ("YRP Bill Tracking", self.bill.name))
		pages = run.call_args.kwargs["files"]
		self.assertEqual(len(pages), 2)
		self.assertEqual(
			frappe.db.count(
				"File", {"attached_to_name": self.bill.name, "attached_to_field": "sd_yrp_supplier_bill_page"}
			),
			2,
		)
		extraction.delete_page_files(self.bill.name)
		self.assertFalse(frappe.db.exists("File", {"file_url": pages[0], "attached_to_name": self.bill.name}))

	def test_requires_the_action_in_mrp_settings(self):
		frappe.db.set_single_value("SD YRP MRP Settings", "supplier_bill_i2a_action", None)
		with self.assertRaisesRegex(frappe.ValidationError, "MRP Settings"):
			i2a.get_action_name()

	def test_reference_config_matches_the_lr_setup(self):
		config = i2a.load_config()
		action = config["i2a_action"]
		self.assertEqual(action["action_name"], config["mrp_settings"]["supplier_bill_i2a_action"])
		self.assertEqual([row["ai_model"] for row in action["models"]], ["Gemini 3.1 Lite"])
		self.assertEqual(
			[field["key"] for field in action["output_schema"]],
			["supplier_name", "supplier_gstin", "grn_numbers"],
		)
		self.assertIn("GOODS RECEIVED NOTE", action["instructions"])


class TestSupplierBillGrns(IntegrationTestCase):
	def setUp(self):
		self.grn = _eligible_grn()
		if not self.grn:
			self.skipTest("No unbilled submitted GRN on this site.")
		frappe.set_user("Administrator")

	def test_selects_eligible_grns_read_from_the_bill(self):
		bill = _bill_tracking(self.grn.supplier, "/private/files/bill.pdf")
		short = self.grn.name.lower()
		reply = {"supplier_gstin": "", "grn_numbers": [short, "YRP-GRN-2099-99999"]}
		with patch(READER, return_value=reply):
			result = grns.get_supplier_bill_grns(bill.name)
		self.assertEqual(result["grns"], [self.grn.name])
		self.assertEqual(result["against"], self.grn.against)
		self.assertEqual(result["supplier"], self.grn.supplier)
		self.assertEqual([row["grn"] for row in result["unmatched"]], ["YRP-GRN-2099-99999"])

	def test_matches_a_number_read_without_its_yrp_prefix(self):
		if not self.grn.name.startswith("YRP-"):
			self.skipTest("Needs a YRP-GRN numbered GRN.")
		bill = _bill_tracking(self.grn.supplier, "/private/files/bill.pdf")
		with patch(READER, return_value={"grn_numbers": [self.grn.name.removeprefix("YRP-")]}):
			result = grns.get_supplier_bill_grns(bill.name)
		self.assertEqual(result["grns"], [self.grn.name])

	def test_does_not_select_a_grn_billed_on_another_invoice(self):
		bill = _bill_tracking(self.grn.supplier, "/private/files/bill.pdf")
		frappe.db.set_value(
			"YRP Goods Received Note", self.grn.name, "purchase_invoice_name", "YRP-MPI-OTHER"
		)
		with patch(READER, return_value={"grn_numbers": [self.grn.name]}):
			result = grns.get_supplier_bill_grns(bill.name)
		self.assertEqual(result["grns"], [])
		self.assertEqual(result["unmatched"][0]["grn"], self.grn.name)
		self.assertIn("billed", result["unmatched"][0]["reason"])

	def test_requires_an_uploaded_supplier_bill(self):
		bill = _bill_tracking(self.grn.supplier)
		with self.assertRaises(frappe.ValidationError):
			grns.get_supplier_bill_grns(bill.name)

	def test_set_supplier_bill_on_a_submitted_bill(self):
		bill = _bill_tracking(self.grn.supplier)
		bill.submit()
		with patch(ENQUEUE):
			grns.set_supplier_bill(bill.name, "/private/files/new-bill.pdf")
		self.assertEqual(
			frappe.db.get_value("YRP Bill Tracking", bill.name, "sd_yrp_supplier_bill"),
			"/private/files/new-bill.pdf",
		)

	def test_uses_the_stored_reading_of_the_current_file(self):
		bill = _bill_tracking(self.grn.supplier, "/private/files/bill.pdf")
		stored = {"status": "Done", "file_url": "/private/files/bill.pdf", "grn_numbers": [self.grn.name]}
		reading.store_reading(bill.name, stored)
		with patch(READER) as live:
			result = grns.get_supplier_bill_grns(bill.name)
		live.assert_not_called()
		self.assertEqual(result["grns"], [self.grn.name])

	def test_reads_live_when_the_stored_reading_is_for_another_file(self):
		bill = _bill_tracking(self.grn.supplier, "/private/files/bill.pdf")
		reading.store_reading(
			bill.name, {"status": "Done", "file_url": "/private/files/old.pdf", "grn_numbers": []}
		)
		with patch(READER, return_value={"grn_numbers": [self.grn.name]}) as live:
			result = grns.get_supplier_bill_grns(bill.name)
		live.assert_called_once_with("/private/files/bill.pdf", bill.name)
		self.assertEqual(result["grns"], [self.grn.name])


class TestSupplierBillReading(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.bill = _bill_tracking(frappe.get_all("Supplier", pluck="name", limit=1)[0])

	def test_upload_marks_pending_and_queues_a_reading(self):
		with patch(ENQUEUE) as enqueue:
			grns.set_supplier_bill(self.bill.name, "/private/files/bill.pdf")
		self.assertEqual(
			reading.get_stored_reading(self.bill.name),
			{"status": "Pending", "file_url": "/private/files/bill.pdf"},
		)
		self.assertEqual(enqueue.call_args.kwargs["file_url"], "/private/files/bill.pdf")
		self.assertTrue(enqueue.call_args.kwargs["enqueue_after_commit"])

	def test_replacing_the_file_drops_the_old_reading(self):
		reading.store_reading(self.bill.name, {"status": "Done", "file_url": "/private/files/old.pdf"})
		with patch(ENQUEUE):
			grns.set_supplier_bill(self.bill.name, "/private/files/new.pdf")
		self.assertEqual(reading.get_stored_reading(self.bill.name)["status"], "Pending")
		grns.set_supplier_bill(self.bill.name, None)
		self.assertEqual(reading.get_stored_reading(self.bill.name), {})

	def test_job_stores_the_model_reading(self):
		self.bill.db_set("sd_yrp_supplier_bill", "/private/files/bill.pdf")
		references = {
			"supplier_name": "ABC",
			"supplier_gstin": "",
			"grn_numbers": ["YRP-GRN-2026-1"],
			"raw": "{}",
		}
		with patch(JOB_READER, return_value=references):
			reading.read_and_store(self.bill.name, "/private/files/bill.pdf")
		stored = reading.get_stored_reading(self.bill.name)
		self.assertEqual(stored["status"], "Done")
		self.assertEqual(stored["grn_numbers"], ["YRP-GRN-2026-1"])
		self.assertEqual(stored["raw"], "{}")
		self.assertNotIn("raw", reading.get_supplier_bill_reading(self.bill.name))

	def test_job_stores_the_error_when_reading_fails(self):
		self.bill.db_set("sd_yrp_supplier_bill", "/private/files/bill.pdf")
		with patch(JOB_READER, side_effect=frappe.ValidationError("No reply")):
			reading.read_and_store(self.bill.name, "/private/files/bill.pdf")
		stored = reading.get_stored_reading(self.bill.name)
		self.assertEqual((stored["status"], stored["error"]), ("Failed", "No reply"))

	def test_job_ignores_a_file_that_was_replaced(self):
		self.bill.db_set("sd_yrp_supplier_bill", "/private/files/new.pdf")
		with patch(JOB_READER, return_value={"grn_numbers": []}):
			reading.read_and_store(self.bill.name, "/private/files/old.pdf")
		self.assertEqual(reading.get_stored_reading(self.bill.name), {})

	def test_reread_queues_the_current_file(self):
		self.bill.db_set("sd_yrp_supplier_bill", "/private/files/bill.pdf")
		with patch(ENQUEUE) as enqueue:
			result = reading.reread_supplier_bill(self.bill.name)
		self.assertEqual(result["status"], "Pending")
		self.assertEqual(enqueue.call_args.kwargs["file_url"], "/private/files/bill.pdf")

	def test_remove_clears_the_bill_its_reading_and_its_file(self):
		file = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "supplier-bill-test.jpeg",
				"content": _jpeg_bytes(),
				"is_private": 1,
				"attached_to_doctype": "YRP Bill Tracking",
				"attached_to_name": self.bill.name,
				"attached_to_field": "sd_yrp_supplier_bill",
			}
		).insert(ignore_permissions=True)
		self.bill.db_set("sd_yrp_supplier_bill", file.file_url)
		reading.store_reading(self.bill.name, {"status": "Done", "file_url": file.file_url})
		grns.remove_supplier_bill(self.bill.name)
		self.assertIsNone(frappe.db.get_value("YRP Bill Tracking", self.bill.name, "sd_yrp_supplier_bill"))
		self.assertEqual(reading.get_stored_reading(self.bill.name), {})
		self.assertFalse(frappe.db.exists("File", file.name))


class TestEditorFlag(IntegrationTestCase):
	def test_editor_reports_an_uploaded_supplier_bill(self):
		grn = _eligible_grn()
		if not grn:
			self.skipTest("No unbilled submitted GRN on this site.")
		from essdee_yrp.accounts.purchase_invoice_editor import get_purchase_invoice_editor

		bill = _bill_tracking(grn.supplier, "/private/files/bill.pdf")
		bill.submit()
		payload = get_purchase_invoice_editor(bill_tracking=bill.name)
		self.assertTrue(payload["has_supplier_bill"])
