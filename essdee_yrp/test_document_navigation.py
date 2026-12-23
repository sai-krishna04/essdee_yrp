from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase

from essdee_yrp.api.document_navigation import get_adjacent_documents


class TestDocumentNavigation(UnitTestCase):
	def test_get_adjacent_documents_returns_previous_and_next_in_newest_first_order(self):
		def fake_get_list(doctype, filters=None, fields=None, order_by=None, limit_page_length=1):
			if isinstance(filters, dict) and filters.get("name") == "WO-2":
				return [frappe._dict(name="WO-2", creation="2026-12-20 10:00:00")]
			if filters == [["creation", "=", "2026-12-20 10:00:00"], ["name", ">", "WO-2"]]:
				return []
			if filters == [["creation", ">", "2026-12-20 10:00:00"]]:
				return [frappe._dict(name="WO-3")]
			if filters == [["creation", "=", "2026-12-20 10:00:00"], ["name", "<", "WO-2"]]:
				return []
			if filters == [["creation", "<", "2026-12-20 10:00:00"]]:
				return [frappe._dict(name="WO-1")]
			return []

		with (
			patch.object(frappe.db, "exists", return_value="YRP Work Order"),
			patch.object(frappe, "has_permission", return_value=True),
			patch.object(frappe, "get_list", side_effect=fake_get_list),
		):
			result = get_adjacent_documents("YRP Work Order", "WO-2")

		self.assertEqual(result, {"previous_name": "WO-3", "next_name": "WO-1"})

	def test_simple_lots_scope_steps_within_simple_cutting_lots(self):
		with patch(
			"essdee_yrp.cutting.simple.lot_workspace.get_simple_lots",
			return_value={"lots": [{"lot": "LOT-12"}, {"lot": "LOT-11"}, {"lot": "LOT-10"}]},
		):
			self.assertEqual(
				get_adjacent_documents("SD YRP Lot", "LOT-11", scope="simple_lots"),
				{"previous_name": "LOT-12", "next_name": "LOT-10"},
			)
			self.assertEqual(
				get_adjacent_documents("SD YRP Lot", "LOT-12", scope="simple_lots"),
				{"previous_name": None, "next_name": "LOT-11"},
			)
