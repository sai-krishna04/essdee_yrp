import frappe
from frappe.permissions import rights
from frappe.tests import IntegrationTestCase

from essdee_yrp import hooks
from essdee_yrp.mrp_role_permissions import (
	MRP_REPORT_ROLES,
	MRP_ROLE_GRANTS,
	MRP_ROLE_REVOKES,
	PERMLEVEL_ROLE_GRANTS,
	PROCESS_COST_WORKFLOW,
	PURCHASE_REPORT_READS,
	PURCHASE_REPORT_ROLES,
	WORKFLOW_ROLE_MAP,
	ensure_mrp_role_permissions,
)
from essdee_yrp.setup import MRP_SCHEMA_ROLES


class TestMrpRolePermissions(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		ensure_mrp_role_permissions()

	def role_permissions(self, doctype, role):
		frappe.clear_cache(doctype=doctype)
		rows = [row for row in frappe.get_meta(doctype).permissions if row.role == role and not row.permlevel]
		return {ptype: any(row.get(ptype) for row in rows) for ptype in rights}

	def test_floor_roles_get_production_doctype_rights(self):
		for doctype, grants in MRP_ROLE_GRANTS.items():
			for role, permission_types in grants.items():
				permissions = self.role_permissions(doctype, role)
				for ptype in permission_types:
					with self.subTest(doctype=doctype, role=role, ptype=ptype):
						self.assertTrue(permissions.get(ptype))

	def test_store_user_keeps_stock_user_rows_on_converted_doctypes(self):
		self.assertTrue(self.role_permissions("YRP Delivery Challan", "Stock User").get("submit"))
		self.assertTrue(self.role_permissions("YRP Goods Received Note", "Stock User").get("submit"))

	def test_permlevel_grants_reach_their_level(self):
		for doctype, levels in PERMLEVEL_ROLE_GRANTS.items():
			frappe.clear_cache(doctype=doctype)
			for permlevel, grants in levels.items():
				for role, permission_types in grants.items():
					rows = [
						row
						for row in frappe.get_meta(doctype).permissions
						if row.role == role and row.permlevel == permlevel
					]
					for ptype in permission_types:
						with self.subTest(doctype=doctype, role=role, permlevel=permlevel, ptype=ptype):
							self.assertTrue(any(row.get(ptype) for row in rows))

	def test_accounts_user_can_write_do_not_submit_invoice(self):
		field = frappe.get_meta("YRP Purchase Invoice").get_field("do_not_submit_invoice")
		self.assertEqual(field.permlevel, 1)
		self.assertIn("Accounts User", PERMLEVEL_ROLE_GRANTS["YRP Purchase Invoice"][field.permlevel])

	def test_purchase_roles_lose_rights_production_never_gave(self):
		for doctype, roles in MRP_ROLE_REVOKES.items():
			for role in roles:
				with self.subTest(doctype=doctype, role=role):
					permissions = self.role_permissions(doctype, role)
					self.assertFalse(any(permissions.get(ptype) for ptype in ("read", "create", "write")))
		self.assertTrue(self.role_permissions("YRP Process Cost", "Merch Manager").get("write"))

	def test_purchase_user_prints_excel_stickers(self):
		permissions = self.role_permissions("YRP Excel Sticker Print", "Purchase User")
		self.assertTrue(all(permissions[ptype] for ptype in ("read", "write", "create", "submit", "print")))
		self.assertFalse(permissions["cancel"] or permissions["delete"])

	def test_all_roles_read_item_attribute_values(self):
		permissions = self.role_permissions("YRP Item Attribute Value", "All")
		self.assertTrue(permissions["read"] and permissions["select"])
		self.assertFalse(any(permissions[ptype] for ptype in ("write", "create", "delete")))
		self.assertTrue(frappe.db.exists("Custom DocPerm", {"parent": "YRP Item Attribute Value", "role": "All"}))

	def test_production_planner_creates_stock_transfers(self):
		for doctype in ("YRP Stock Entry", "YRP Stock Reconciliation", "SD YRP Lot Transfer"):
			permissions = self.role_permissions(doctype, "Production Planner")
			with self.subTest(doctype=doctype):
				self.assertTrue(all(permissions[ptype] for ptype in ("read", "write", "create", "submit")))
				self.assertFalse(permissions["cancel"] or permissions["delete"])

	def test_time_and_action_admin_and_manager_run_the_action_master_lifecycle(self):
		for role in ("T & A Admin", "T & A Manager"):
			with self.subTest(role=role):
				master = self.role_permissions("SD YRP Action Master", role)
				self.assertTrue(all(master[ptype] for ptype in ("read", "create", "write", "submit", "cancel", "amend")))
				template = self.role_permissions("SD YRP Action Master Template", role)
				self.assertTrue(all(template[ptype] for ptype in ("read", "create", "write")))
				action = self.role_permissions("SD YRP Action", role)
				self.assertTrue(action["create"] and action["write"])
		self.assertFalse(self.role_permissions("SD YRP Action Master", "T & A User")["submit"])

	def test_production_planner_clears_rework_without_creating_rows(self):
		permissions = self.role_permissions("SD YRP GRN Rework Item", "Production Planner")
		self.assertTrue(permissions["read"] and permissions["write"])
		self.assertFalse(any(permissions[ptype] for ptype in ("create", "submit", "cancel", "delete")))

	def test_production_planner_only_views_purchase_orders(self):
		permissions = self.role_permissions("Purchase Order", "Production Planner")
		self.assertTrue(permissions["read"])
		self.assertFalse(any(permissions[ptype] for ptype in ("write", "create", "submit", "cancel", "delete")))

	def test_accounts_user_only_reads_process_costs(self):
		permissions = self.role_permissions("YRP Process Cost", "Accounts User")
		self.assertTrue(permissions["read"])
		self.assertFalse(any(permissions[ptype] for ptype in ("write", "create", "submit", "cancel", "delete")))

	def test_accounts_roles_report_on_dc_and_grn(self):
		for doctype in ("YRP Delivery Challan", "YRP Goods Received Note"):
			for role in ("Accounts User", "Accounts Manager"):
				permissions = self.role_permissions(doctype, role)
				self.assertTrue(permissions["read"] and permissions["report"])

	def test_purchase_and_merch_roles_only_read_purchase_report_documents(self):
		for doctype, permission_types in PURCHASE_REPORT_READS.items():
			for role in PURCHASE_REPORT_ROLES:
				with self.subTest(doctype=doctype, role=role):
					permissions = self.role_permissions(doctype, role)
					self.assertTrue(all(permissions[ptype] for ptype in permission_types))
		for role in ("Purchase User", "Purchase Manager", "Merchandiser"):
			for doctype in ("YRP Stock Entry", "YRP Delivery Challan", "YRP Stock Ledger Entry"):
				with self.subTest(doctype=doctype, role=role):
					permissions = self.role_permissions(doctype, role)
					self.assertFalse(any(permissions[ptype] for ptype in ("write", "create", "submit", "cancel", "delete")))

	def test_purchase_and_merch_roles_run_purchase_reports(self):
		from essdee_yrp.fabric_store.web_workspace import is_report_runnable

		email = "purchase-report-reader@example.com"
		if not frappe.db.exists("User", email):
			frappe.get_doc({
				"doctype": "User", "email": email, "first_name": "Purchase Reader", "send_welcome_email": 0,
			}).insert(ignore_permissions=True)
		user = frappe.get_doc("User", email)
		user.set("roles", [{"role": "Purchase User"}])
		user.save(ignore_permissions=True)
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(email)
		for report in ("SD YRP Jobwork Issued Items", "SD YRP Non Jobwork Issued Items", "SD YRP Purchase Audit Report"):
			with self.subTest(report=report):
				self.assertTrue(is_report_runnable(report))

	def test_merch_roles_run_stock_balance(self):
		for report, roles in MRP_REPORT_ROLES.items():
			custom_role = frappe.get_doc("Custom Role", {"report": report})
			self.assertTrue(set(roles) <= {row.role for row in custom_role.roles})

	def test_accounts_roles_run_dc_report(self):
		custom_role = frappe.get_doc("Custom Role", {"report": "SD YRP DC Report"})
		self.assertTrue({"Accounts User", "Accounts Manager"} <= {row.role for row in custom_role.roles})

	def test_process_cost_workflow_uses_merch_roles(self):
		workflow = frappe.get_doc("Workflow", PROCESS_COST_WORKFLOW)
		roles = {row.allowed for row in workflow.transitions} | {row.allow_edit for row in workflow.states}
		self.assertFalse(roles & set(WORKFLOW_ROLE_MAP))
		approvers = {row.allowed for row in workflow.transitions if row.action == "Approve"}
		self.assertEqual(approvers, {"Merch Manager"})

	def test_rerun_is_idempotent(self):
		before = frappe.db.count("Custom DocPerm", {"parent": "YRP Delivery Challan"})
		ensure_mrp_role_permissions()
		self.assertEqual(frappe.db.count("Custom DocPerm", {"parent": "YRP Delivery Challan"}), before)

	def test_granted_fixture_roles_exist_before_fixtures_sync(self):
		role_fixture = next(fixture for fixture in hooks.fixtures if fixture.get("dt") == "Role")
		fixture_roles = set(role_fixture["filters"][0][2])
		granted_roles = {role for grants in MRP_ROLE_GRANTS.values() for role in grants}
		self.assertFalse((granted_roles & fixture_roles) - set(MRP_SCHEMA_ROLES))
