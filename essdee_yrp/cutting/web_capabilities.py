"""Permission-aware navigation capabilities for the Cutting web workspace."""

from __future__ import annotations

import frappe

from essdee_yrp.cutting.compacting.process_cost import ROLE as COMPACTING_ROLE
from essdee_yrp.cutting.simple.config import get_user_simple_suppliers
from essdee_yrp.essdee_yrp.doctype.sd_yrp_cutting_plan.sd_yrp_cutting_plan import (
	has_merchandising_manager_role,
)
from essdee_yrp.fabric_store.web_workspace import get_stock_transfers_section
from essdee_yrp.hr.work_entry import (
	get_cutting_rate_list_capability,
	get_cutting_work_entry_capability,
)

WORKSPACE_DOCTYPES = {
	"cutting-plans": "SD YRP Cutting Plan",
	"cutting-orders": "SD YRP Cutting Order",
	"bulk-lay-sheets": "SD YRP Cutting Bulk Lay Sheets",
	"lay-sheet-planner": "SD YRP Cutting Laysheet Planner",
}


def _doctype_capability(doctype: str) -> dict[str, bool]:
	return {
		"can_read": bool(frappe.has_permission(doctype, ptype="read")),
		"can_create": bool(frappe.has_permission(doctype, ptype="create")),
	}


def _can_read_stock_balance() -> bool:
	return bool(
		frappe.has_permission("YRP Stock Ledger Entry", ptype="read")
		and frappe.has_permission("YRP Stock Ledger Entry", ptype="report")
	)


def _can_read_process_pending() -> bool:
	return bool(
		frappe.has_permission("SD YRP Lot", ptype="read")
		and frappe.has_permission("YRP Work Order", ptype="read")
	)


def _can_read_reports() -> bool:
	can_read_cutting = bool(frappe.has_permission("SD YRP Cutting LaySheet", ptype="read"))
	return can_read_cutting or _can_read_stock_balance()


@frappe.whitelist()
def get_capabilities() -> dict[str, dict]:
	"""Return effective permissions for each independent Cutting destination."""

	capabilities = {
		key: _doctype_capability(doctype)
		for key, doctype in WORKSPACE_DOCTYPES.items()
	}
	capabilities["cutting-plans"]["has_verification_tabs"] = has_merchandising_manager_role()
	capabilities["reports"] = {
		"can_read": _can_read_reports(),
		"can_create": False,
	}
	simple_suppliers = bool(get_user_simple_suppliers())
	simple = {"can_read": simple_suppliers, "can_create": False}
	capabilities["simple-lots"] = simple
	capabilities["work-orders"] = dict(simple)
	capabilities["simple-delivery-challans"] = {
		"can_read": bool(simple_suppliers and frappe.has_permission("YRP Delivery Challan", ptype="read")),
		"can_create": bool(simple_suppliers and frappe.has_permission("YRP Delivery Challan", ptype="create")),
	}
	capabilities["simple-goods-received-notes"] = {
		"can_read": bool(simple_suppliers and frappe.has_permission("YRP Goods Received Note", ptype="read")),
		"can_create": bool(simple_suppliers and frappe.has_permission("YRP Goods Received Note", ptype="create")),
	}
	capabilities["simple-reports"] = {
		"can_read": bool(simple_suppliers and _can_read_reports()),
		"can_create": False,
	}
	roles = set(frappe.get_roles())
	is_compacting_user = bool(roles & {COMPACTING_ROLE, "System Manager"})
	capabilities["compacting-dcs"] = {
		"can_read": is_compacting_user,
		"can_create": False,
	}
	capabilities["compacting-reports"] = {
		"can_read": bool(_can_read_process_pending() or _can_read_stock_balance()),
		"can_create": False,
	}
	stock_transfers = get_stock_transfers_section()
	if stock_transfers:
		capabilities["stock-transfers"] = {"can_read": True, "can_create": False, **stock_transfers}
	capabilities["work-entry"] = get_cutting_work_entry_capability()
	capabilities["rate-list"] = get_cutting_rate_list_capability()
	return capabilities
