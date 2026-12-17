import frappe
from frappe import _
from frappe.utils import flt

from essdee_yrp.cutting.simple.add_lot import set_pending_process_cost
from essdee_yrp.overrides.work_order import PROCESS_COST_PENDING_FIELD

ROLE = "Compacting User"
UPDATE_ROLES = {ROLE, "Cutting User", "Factory Manager", "System Manager"}


def check_compacting_user():
	if ROLE not in frappe.get_roles() and "System Manager" not in frappe.get_roles():
		frappe.throw(_("This needs the {0} role.").format(ROLE), frappe.PermissionError)


def can_update_process_cost(user=None):
	return bool(UPDATE_ROLES & set(frappe.get_roles(user)))


def validate_grn_process_cost(doc, method=None):
	"""A receipt against a Process Cost Pending Work Order waits for its Process Cost."""
	if doc.get("against") != "YRP Work Order" or not doc.get("against_id") or doc.get("is_return"):
		return
	if frappe.db.get_value("YRP Work Order", doc.against_id, PROCESS_COST_PENDING_FIELD):
		frappe.throw(
			_("Update the Process Cost of Work Order {0} before receiving a GRN.").format(
				frappe.bold(doc.against_id)
			)
		)


@frappe.whitelist(methods=["POST"])
def update_process_cost(work_order, rate):
	"""Approve the Lot's Process Cost at `rate`, price the submitted Work Order with it and clear Process Cost Pending."""
	if not can_update_process_cost():
		frappe.throw(_("You are not allowed to update the Process Cost."), frappe.PermissionError)
	if flt(rate) <= 0:
		frappe.throw(_("Enter a Rate greater than 0."))
	return {"work_order": work_order, **set_pending_process_cost(work_order, rate)}
