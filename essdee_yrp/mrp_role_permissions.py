import frappe
from frappe.permissions import add_permission, setup_custom_perms

READ = ("read",)
VIEW = ("read", "print", "email", "report", "export", "share")
ENTRY = (*VIEW, "write", "create")
STORE_ENTRY = (*ENTRY, "submit")
STORE_MANAGER_ENTRY = (*STORE_ENTRY, "cancel")
FINISHING_DC = (*STORE_MANAGER_ENTRY, "delete", "amend")
QA_VIEW = ("read", "print", "report")
# Frappe allows Cancel only on a row that also has Submit and Write.
QA_CANCEL = (*QA_VIEW, "write", "submit", "cancel")

# Production MRP floor-role grants that YRP's own DocType permissions do not carry.
MRP_ROLE_GRANTS = {
	"YRP Delivery Challan": {
		"Store User": STORE_ENTRY,
		"Store Manager": STORE_ENTRY,
		"Finishing User": FINISHING_DC,
		"Production Planner": STORE_MANAGER_ENTRY,
		"Accounts User": QA_VIEW,
		"Accounts Manager": QA_VIEW,
	},
	"YRP Goods Received Note": {
		"Store User": STORE_ENTRY,
		"Store Manager": STORE_ENTRY,
		"Finishing User": STORE_MANAGER_ENTRY,
		"Accounts User": QA_VIEW,
		"Accounts Manager": QA_VIEW,
	},
	"YRP Debit": {
		"Brand QA User": STORE_ENTRY,
		"Brand QA Manager": QA_CANCEL,
		"Merch Manager": (*STORE_MANAGER_ENTRY, "amend"),
	},
	"YRP Item Production Detail": {"All": READ},
	"YRP Process Cost": {
		"Merch User": ENTRY,
		"Merch Manager": (*STORE_MANAGER_ENTRY, "delete"),
		"Production Planner": VIEW,
		"Brand QA Manager": VIEW,
		"Brand QA User": QA_VIEW,
		"Accounts User": QA_VIEW,
	},
	"YRP Purchase Invoice": {"Merch User": (*ENTRY, "delete"), "Brand QA Manager": VIEW},
	# Accounts Reports runs FG Stock With Lot; Accounts User already reads it.
	"SD YRP FG Stock Entry": {"Accounts Manager": ("read", "report")},
	# Not a production row: Purchase users reached it there through Stock/Accounts User.
	"YRP Excel Sticker Print": {"Purchase User": ("read", "write", "create", "submit", "print")},
	# Quality department cards that open Planning, PD and Merch pages read-only.
	**{
		doctype: {"Brand QA User": QA_VIEW, "Brand QA Manager": QA_VIEW}
		for doctype in (
			"SD YRP Cutting Plan",
			"SD YRP Lot",
			"SD YRP Sewing Plan",
			"SD YRP Finishing Plan",
			"SD YRP Product",
			"SD YRP Product Release",
			"SD YRP Lotwise Item Profit",
			"Item",
		)
	},
	# Planning's Stock Transfers section.
	**{
		doctype: {"Production Planner": STORE_ENTRY}
		for doctype in ("YRP Stock Entry", "YRP Stock Reconciliation", "SD YRP Lot Transfer")
	},
	# Planning's Action Master section; production's custom rows never had Submit.
	"SD YRP Action Master": {
		role: (*ENTRY, "submit", "cancel", "amend") for role in ("System Manager", "T & A Admin", "T & A Manager")
	},
	"SD YRP Action Master Template": {role: ENTRY for role in ("System Manager", "T & A Admin", "T & A Manager")},
	# Planning's Finishing Allocation tab on the Time and Action page.
	"SD YRP Finishing Allocation": {"Production Planner": ENTRY},
	# Planning's Leave Allocation tab edits each Work Station's leave days.
	"YRP Work Station": {"Production Planner": (*VIEW, "write")},
	# Planning's Rework Details clears rework stock; rows come from the GRN submit hook.
	"SD YRP GRN Rework Item": {"Production Planner": (*VIEW, "write")},
	# Planning's read-only Purchase Order section.
	"Purchase Order": {"Production Planner": VIEW},
	# Attribute values back link fields on every department's forms.
	"YRP Item Attribute Value": {"All": ("read", "select")},
	# Fabric Bill pickers in /partner.
	**{doctype: {"Fabric User": READ} for doctype in ("SD YRP Lot", "YRP Process", "Supplier")},
}
# Simple Cutting units and the compacting unit create cutting Work Orders and record DCs, GRNs and transfer completions on them.
SIMPLE_CUTTING_GRANTS = {
	"YRP Work Order": STORE_ENTRY,
	"YRP Delivery Challan": STORE_ENTRY,
	"YRP Goods Received Note": STORE_ENTRY,
	"YRP Stock Entry": STORE_ENTRY,
	"YRP Stock Update": STORE_ENTRY,
	"YRP Stock Ledger Entry": ("read", "report"),
	**{
		doctype: READ
		for doctype in (
			"SD YRP Lot",
			"YRP Item Production Detail",
			"SD YRP Cutting Plan",
			"SD YRP Cutting LaySheet",
			"SD YRP Recut and Print Panel",
			"SD YRP Lot Transfer",
			"SD YRP Product Category",
			"Item",
			"Warehouse",
			"Supplier",
			"Address",
			"YRP Process",
			"YRP Terms and Condition",
		)
	},
}
for doctype, permission_types in SIMPLE_CUTTING_GRANTS.items():
	for role in ("Simple Cutting User", "Compacting User"):
		MRP_ROLE_GRANTS.setdefault(doctype, {})[role] = permission_types
# Purchase and Merch & Purchase Reports: Jobwork, Non Jobwork Issued Items and Purchase Audit, read-only.
PURCHASE_REPORT_ROLES = ("Purchase User", "Purchase Manager", "Merchandiser", "Merch User", "Merch Manager")
PURCHASE_REPORT_READS = {
	# The reports' reference DocTypes.
	**{doctype: ("read", "report") for doctype in ("YRP Stock Entry", "YRP Stock Ledger Entry")},
	# Documents the report rows link to.
	**{
		doctype: READ
		for doctype in (
			"YRP Delivery Challan",
			"YRP Work Order",
			"YRP Goods Received Note",
			"YRP Delivery Note",
			"Purchase Order",
			"SD YRP Finishing Plan",
			"SD YRP Finishing Plan Dispatch",
			"Supplier",
			"Warehouse",
			"SD YRP Lot",
			"YRP Process",
			"Item",
			"Item Group",
			"YRP Received Type",
		)
	},
}
# DocType -> permlevel -> role grants above level 0.
PERMLEVEL_ROLE_GRANTS = {
	# Accounts User sets Do Not Submit Invoice, the only permlevel 1 field.
	"YRP Purchase Invoice": {1: {"Accounts User": ("read", "write")}},
	# Cutting reports read the plan's Work Order for Planned and Received.
	"SD YRP Cutting Plan": {1: {"Simple Cutting User": READ}},
}
# YRP grants these roles access production never gave them.
MRP_ROLE_REVOKES = {
	"YRP Process Cost": ("Purchase User", "Purchase Manager"),
	"YRP Purchase Invoice": ("Purchase User", "Purchase Manager"),
	"YRP Debit": ("Purchase Manager", "Stock Manager"),
}
# Production runs the Process Cost workflow with Merch roles; YRP ships Purchase roles.
PROCESS_COST_WORKFLOW = "Process Cost Workflow"
WORKFLOW_ROLE_MAP = {"Purchase User": "Merch User", "Purchase Manager": "Merch Manager"}
# Report -> roles production allowed to run it.
MRP_REPORT_ROLES = {
	"YRP Stock Balance": ("Merch User", "Merch Manager", "Simple Cutting User", "Compacting User"),
	# Accounts Reports lists it; the GRN Report already allows Accounts roles.
	"SD YRP DC Report": ("Accounts User", "Accounts Manager"),
	**{
		report: PURCHASE_REPORT_ROLES
		for report in (
			"SD YRP Jobwork Issued Items",
			"SD YRP Non Jobwork Issued Items",
			"SD YRP Purchase Audit Report",
			# Purchase Audit rows open the Desk stock ledger.
			"SD YRP Stock Ledger",
		)
	},
}


def ensure_mrp_role_permissions():
	"""Match production MRP role access on shared YRP DocTypes and reports."""
	for doctype, grants in get_role_grants().items():
		if not frappe.db.exists("DocType", doctype):
			continue
		for role, permission_types in grants.items():
			grant_permissions(doctype, role, permission_types)
		frappe.clear_cache(doctype=doctype)
	for doctype, levels in PERMLEVEL_ROLE_GRANTS.items():
		if not frappe.db.exists("DocType", doctype):
			continue
		for permlevel, grants in levels.items():
			for role, permission_types in grants.items():
				grant_permissions(doctype, role, permission_types, permlevel)
		frappe.clear_cache(doctype=doctype)
	for doctype, roles in MRP_ROLE_REVOKES.items():
		if frappe.db.exists("DocType", doctype):
			revoke_permissions(doctype, roles)
	for report, roles in MRP_REPORT_ROLES.items():
		if frappe.db.exists("Report", report):
			add_report_roles(report, roles)
	if frappe.db.exists("Workflow", PROCESS_COST_WORKFLOW):
		map_workflow_roles(PROCESS_COST_WORKFLOW)


def get_role_grants():
	"""MRP_ROLE_GRANTS plus the Purchase report reads, merged per DocType and role."""
	grants = {doctype: dict(roles) for doctype, roles in MRP_ROLE_GRANTS.items()}
	for doctype, permission_types in PURCHASE_REPORT_READS.items():
		roles = grants.setdefault(doctype, {})
		for role in PURCHASE_REPORT_ROLES:
			roles[role] = tuple(dict.fromkeys((*roles.get(role, ()), *permission_types)))
	return grants


def grant_permissions(doctype, role, permission_types, permlevel=0):
	filters = {"parent": doctype, "role": role, "permlevel": permlevel, "if_owner": 0}
	# Frappe copies the standard rows before the first custom grant.
	name = frappe.db.get_value("Custom DocPerm", filters, "name") or add_permission(doctype, role, permlevel)
	# add_permission returns None when copying the standard rows already created the role row.
	name = name or frappe.db.get_value("Custom DocPerm", filters, "name")
	frappe.db.set_value("Custom DocPerm", name, {ptype: 1 for ptype in permission_types})


def revoke_permissions(doctype, roles):
	setup_custom_perms(doctype)
	for name in frappe.get_all("Custom DocPerm", filters={"parent": doctype, "role": ["in", roles]}, pluck="name"):
		frappe.delete_doc("Custom DocPerm", name, ignore_permissions=True)
	frappe.clear_cache(doctype=doctype)


def add_report_roles(report, roles):
	custom_role_name = frappe.db.get_value("Custom Role", {"report": report}, "name")
	if custom_role_name:
		custom_role = frappe.get_doc("Custom Role", custom_role_name)
	else:
		report_doc = frappe.get_doc("Report", report)
		custom_role = frappe.get_doc(
			{
				"doctype": "Custom Role",
				"report": report,
				"ref_doctype": report_doc.ref_doctype,
				"roles": [{"role": row.role} for row in report_doc.roles if row.role],
			}
		)
	existing = {row.role for row in custom_role.roles}
	for role in roles:
		if role not in existing:
			custom_role.append("roles", {"role": role})
	custom_role.save(ignore_permissions=True)
	frappe.clear_cache(doctype="Report")


def map_workflow_roles(workflow_name):
	workflow = frappe.get_doc("Workflow", workflow_name)
	rows = [(row, "allowed") for row in workflow.transitions] + [(row, "allow_edit") for row in workflow.states]
	stale = [(row, field) for row, field in rows if row.get(field) in WORKFLOW_ROLE_MAP]
	for row, field in stale:
		row.set(field, WORKFLOW_ROLE_MAP[row.get(field)])
	if stale:
		workflow.save(ignore_permissions=True)
