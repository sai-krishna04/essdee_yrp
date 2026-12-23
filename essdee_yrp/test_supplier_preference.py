from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase

from essdee_yrp.supplier_preference import (
	get_default_from_supplier,
	get_preferred_suppliers,
	get_user_mapped_suppliers,
	get_user_preferences,
	parse_against_ids,
	validate_supplier_preferences,
)


class TestSupplierPreference(UnitTestCase):
	def test_parse_against_ids_normalizes_and_deduplicates(self):
		self.assertEqual(parse_against_ids(" SUP-A, SUP-B , SUP-A \n SUP-C "), ["SUP-A", "SUP-B", "SUP-C"])
		self.assertEqual(parse_against_ids('["SUP-1", "SUP-2", "SUP-1"]'), ["SUP-1", "SUP-2"])
		self.assertEqual(parse_against_ids(["SUP-1", "", None, "SUP-2"]), ["SUP-1", "SUP-2"])
		self.assertEqual(parse_against_ids(""), [])
		self.assertEqual(parse_against_ids(None), [])

	def test_validate_supplier_preferences_normalizes_valid_rows(self):
		row = frappe._dict(user="cuttuser@gmail.com", against="Supplier", against_id="SUP-A, SUP-B, SUP-A")
		meta = SimpleNamespace(istable=0, issingle=0)
		with (
			patch.object(frappe.db, "exists", return_value="Supplier"),
			patch.object(frappe, "get_meta", return_value=meta),
			patch.object(frappe, "get_all", return_value=["SUP-A", "SUP-B"]),
		):
			validate_supplier_preferences([row])
		self.assertEqual(row.against_id, "SUP-A, SUP-B")

	def test_validate_supplier_preferences_rejects_unknown_doc_ids(self):
		row = frappe._dict(user="cuttuser@gmail.com", against="Supplier", against_id="SUP-A, SUP-MISSING")
		meta = SimpleNamespace(istable=0, issingle=0)
		with (
			patch.object(frappe.db, "exists", return_value="Supplier"),
			patch.object(frappe, "get_meta", return_value=meta),
			patch.object(frappe, "get_all", return_value=["SUP-A"]),
		):
			with self.assertRaises(frappe.ValidationError):
				validate_supplier_preferences([row])

	def test_validate_supplier_preferences_rejects_table_or_single_doctype(self):
		row = frappe._dict(user="cuttuser@gmail.com", against="SD YRP Supplier Preference", against_id="ROW-1")
		meta = SimpleNamespace(istable=1, issingle=0)
		with (
			patch.object(frappe.db, "exists", return_value="SD YRP Supplier Preference"),
			patch.object(frappe, "get_meta", return_value=meta),
		):
			with self.assertRaises(frappe.ValidationError):
				validate_supplier_preferences([row])

	def test_validate_supplier_preferences_requires_against_id(self):
		row = frappe._dict(user="cuttuser@gmail.com", against="Supplier", against_id=" , ")
		meta = SimpleNamespace(istable=0, issingle=0)
		with (
			patch.object(frappe.db, "exists", return_value="Supplier"),
			patch.object(frappe, "get_meta", return_value=meta),
		):
			with self.assertRaises(frappe.ValidationError):
				validate_supplier_preferences([row])

	def test_get_user_preferences_merges_multiple_rows_per_against(self):
		rows = [
			{"against": "Supplier", "against_id": "SUP-1, SUP-2"},
			{"against": "Supplier", "against_id": "SUP-2, SUP-3"},
			{"against": "Warehouse", "against_id": "WH-A"},
		]
		with (
			patch.object(frappe.db, "table_exists", return_value=True),
			patch.object(frappe, "get_all", return_value=rows) as mock_get_all,
		):
			prefs = get_user_preferences("cuttuser@gmail.com")
			suppliers = get_preferred_suppliers("cuttuser@gmail.com")

		self.assertEqual(prefs, {"Supplier": ["SUP-1", "SUP-2", "SUP-3"], "Warehouse": ["WH-A"]})
		self.assertEqual(suppliers, ["SUP-1", "SUP-2", "SUP-3"])
		self.assertEqual(mock_get_all.call_args.kwargs["filters"]["user"], "cuttuser@gmail.com")

	def test_get_user_preferences_returns_empty_for_guest_or_missing_table(self):
		self.assertEqual(get_user_preferences("Guest"), {})
		with patch.object(frappe.db, "table_exists", return_value=False):
			self.assertEqual(get_user_preferences("cuttuser@gmail.com"), {})

	def test_get_user_mapped_suppliers_reads_supplier_users_mapping(self):
		sql_rows = [{"supplier": "Seed Cutting Unit"}, {"supplier": "Seed Cutting Unit"}, {"supplier": "Compact Unit"}]
		with (
			patch.object(frappe.db, "table_exists", return_value=True),
			patch.object(frappe.db, "sql", return_value=sql_rows),
		):
			self.assertEqual(get_user_mapped_suppliers("cuttuser@gmail.com"), ["Seed Cutting Unit", "Compact Unit"])
			self.assertEqual(get_default_from_supplier("cuttuser@gmail.com"), "Seed Cutting Unit")

	def test_get_user_mapped_suppliers_returns_empty_for_guest_or_missing_table(self):
		self.assertEqual(get_user_mapped_suppliers("Guest"), [])
		self.assertEqual(get_default_from_supplier("Guest"), "")
		with patch.object(frappe.db, "table_exists", return_value=False):
			self.assertEqual(get_user_mapped_suppliers("cuttuser@gmail.com"), [])
