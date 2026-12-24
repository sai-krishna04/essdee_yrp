import frappe
from frappe.tests import IntegrationTestCase

from essdee_yrp.essdee_yrp.report.sd_yrp_jobwork_issued_items.sd_yrp_jobwork_issued_items import get_data


class TestSDYRPJobworkIssuedItems(IntegrationTestCase):
	def get_recent_range(self):
		latest = frappe.db.get_value("YRP Stock Entry", {"docstatus": 1}, "posting_date", order_by="posting_date desc")
		if not latest:
			self.skipTest("No submitted stock entries")
		return frappe._dict(from_date=frappe.utils.add_days(latest, -90), to_date=latest)

	def test_only_work_order_challans_and_stock_entries(self):
		rows = get_data(self.get_recent_range())
		self.assertTrue(rows)
		for row in rows:
			self.assertIn(row.source_doctype, ("YRP Delivery Challan", "YRP Stock Entry"))
			self.assertEqual(row.against, "YRP Work Order")
			self.assertTrue(row.against_id)

	def test_stock_entries_against_other_documents_excluded(self):
		filters = self.get_recent_range()
		other_entries = frappe.get_all(
			"YRP Stock Entry",
			filters={
				"docstatus": 1,
				"purpose": "Material Issue",
				"against": ["not in", ["", "YRP Work Order"]],
				"posting_date": ["between", [filters.from_date, filters.to_date]],
			},
			pluck="name",
			limit=500,
		)
		if not other_entries:
			self.skipTest("No stock entries against other documents")
		listed = {row.source_name for row in get_data(filters) if row.source_doctype == "YRP Stock Entry"}
		self.assertFalse(listed & set(other_entries))
