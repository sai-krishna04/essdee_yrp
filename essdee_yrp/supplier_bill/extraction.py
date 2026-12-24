import io
import json
import mimetypes

import frappe
from frappe import _
from frappe_tools.i2a import engine
from frappe_tools.i2a.extract import _read_file
from frappe_tools.utils import save_file_always_new

from essdee_yrp.supplier_bill.i2a import get_action_name

BILL_TRACKING_DOCTYPE = "YRP Bill Tracking"
PAGE_FILE_FIELD = "sd_yrp_supplier_bill_page"
PDF_RENDER_DPI = 150
MAX_PAGE_PIXELS = 2000
MAX_PAGES = 20


def get_page_images(content: bytes, file_name: str, max_pages: int = MAX_PAGES) -> list[bytes]:
	"""One JPEG per bill page; a PDF is rendered page by page."""
	if (mimetypes.guess_type(file_name or "")[0] or "") == "application/pdf":
		return _render_pdf_pages(content, max_pages)
	return [_downscaled_jpeg(content)]


def _render_pdf_pages(content: bytes, max_pages: int) -> list[bytes]:
	import fitz

	document = fitz.open(stream=content, filetype="pdf")
	matrix = fitz.Matrix(PDF_RENDER_DPI / 72, PDF_RENDER_DPI / 72)
	return [
		_downscaled_jpeg(page.get_pixmap(matrix=matrix).tobytes("png")) for page in list(document)[:max_pages]
	]


def _downscaled_jpeg(content: bytes) -> bytes:
	from PIL import Image, ImageOps

	image = ImageOps.exif_transpose(Image.open(io.BytesIO(content))).convert("RGB")
	image.thumbnail((MAX_PAGE_PIXELS, MAX_PAGE_PIXELS))
	buffer = io.BytesIO()
	image.save(buffer, format="JPEG", quality=85)
	return buffer.getvalue()


def delete_page_files(bill_tracking: str) -> None:
	"""Remove the page images rendered for an earlier reading of this bill."""
	for name in frappe.get_all(
		"File",
		filters={
			"attached_to_doctype": BILL_TRACKING_DOCTYPE,
			"attached_to_name": bill_tracking,
			"attached_to_field": PAGE_FILE_FIELD,
		},
		pluck="name",
	):
		frappe.delete_doc("File", name, ignore_permissions=True)


def save_page_files(bill_tracking: str, images: list[bytes]) -> list[str]:
	"""Store the page images privately on the bill; the I2A run reads and shows them by URL."""
	delete_page_files(bill_tracking)
	return [
		save_file_always_new(
			f"{bill_tracking}_supplier_bill_page_{number:02d}.jpg",
			image,
			BILL_TRACKING_DOCTYPE,
			bill_tracking,
			is_private=1,
			df=PAGE_FILE_FIELD,
		).file_url
		for number, image in enumerate(images, 1)
	]


def map_engine_result(result: dict) -> dict:
	"""I2A engine result -> supplier and GRN numbers, with the run for its cost and time log."""
	if (result or {}).get("status") == "Failed":
		frappe.throw(
			_("The supplier bill could not be read: {0}").format(result.get("error") or _("I2A run failed"))
		)
	fields = result.get("fields") or {}

	def value(item):
		return str((item or {}).get("value") or "").strip()

	return {
		"supplier_name": value(fields.get("supplier_name")),
		"supplier_gstin": value(fields.get("supplier_gstin")).upper(),
		"grn_numbers": [value(item) for item in fields.get("grn_numbers") or [] if value(item)],
		"run": result.get("run"),
		"raw": json.dumps(fields, default=str),
	}


def read_supplier_bill(file_url: str, bill_tracking: str) -> dict:
	"""Read the bill through the configured I2A Action, the same engine path as LR Extraction."""
	content, _mime = _read_file(file_url)
	pages = save_page_files(bill_tracking, get_page_images(content, file_url.split("?")[0]))
	result = engine.run(get_action_name(), files=pages, reference=(BILL_TRACKING_DOCTYPE, bill_tracking))
	return map_engine_result(result)
