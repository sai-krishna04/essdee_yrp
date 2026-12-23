from contextlib import contextmanager

import frappe
from frappe import _

from frappe.utils import cint

ROLE = "Simple Cutting User"
COMPACTING_ROLE = "Compacting User"
LOCATION_FIELD = "sd_yrp_cutting_location"
SETTINGS = "SD YRP MRP Settings"
SIMPLE_CUTTING_WO_FIELD = "sd_is_simple_cutting"


def get_unit_location(supplier):
	"""Simple Cutting Location of a supplier, or None for a normal unit."""
	if not supplier or not frappe.get_meta("Supplier").has_field(LOCATION_FIELD):
		return None
	return frappe.db.get_value("Supplier", supplier, LOCATION_FIELD) or None


def get_simple_suppliers():
	if not frappe.get_meta("Supplier").has_field(LOCATION_FIELD):
		return []
	return frappe.get_all("Supplier", filters={LOCATION_FIELD: ["is", "set"]}, pluck="name")


def get_user_simple_suppliers(user=None):
	"""Every Simple Cutting unit for a Simple Cutting User or System Manager; none otherwise."""
	roles = set(frappe.get_roles(user or frappe.session.user))
	if roles & {ROLE, "System Manager"}:
		return get_simple_suppliers()
	return []


def check_simple_user():
	if not get_user_simple_suppliers():
		frappe.throw(_("Simple Cutting needs the Simple Cutting User role."), frappe.PermissionError)


def get_cutting_process(production_detail):
	return frappe.get_cached_value("YRP Item Production Detail", production_detail, "cutting_process")


def is_cutting_work_order(work_order_doc):
	process = get_cutting_process(work_order_doc.production_detail)
	return bool(process) and work_order_doc.process_name == process


def get_simple_work_order(lot, work_order):
	"""The submitted simple cutting Work Order of the lot; callers check Simple Cutting access first."""
	if not frappe.db.exists("YRP Work Order", work_order):
		frappe.throw(_("Work Order {0} does not exist.").format(work_order))
	doc = frappe.get_doc("YRP Work Order", work_order)
	if doc.lot != lot:
		frappe.throw(_("Work Order {0} does not belong to Lot {1}.").format(work_order, lot))
	if doc.docstatus != 1 or not is_cutting_work_order(doc):
		frappe.throw(_("Work Order {0} is not a submitted Cutting Work Order.").format(work_order))
	if not get_unit_location(doc.supplier):
		frappe.throw(_("Work Order {0} is not with a Simple Cutting unit.").format(work_order))
	return doc


def get_cancelled_lots():
	value = frappe.db.get_single_value(SETTINGS, "cut_bundle_cancelled_lot") or ""
	return [lot.strip() for lot in value.split(",") if lot.strip()]


def add_cut_bundle_cancelled_lot(lot):
	"""List the lot so cut panels move by quantity, without bundle tracking."""
	lots = list(dict.fromkeys(get_cancelled_lots()))
	if lot in lots:
		return
	lots.append(lot)
	frappe.db.set_single_value(SETTINGS, "cut_bundle_cancelled_lot", ",".join(lots))
	frappe.clear_document_cache(SETTINGS, SETTINGS)


def assert_cut_bundle_cancelled_lot(lot):
	if lot not in get_cancelled_lots():
		frappe.throw(_("Lot {0} is missing from Cut Bundle Cancelled Lot.").format(lot))


@contextmanager
def as_system_user():
	"""Run the hidden-document chain with full permissions; restore the caller afterwards."""
	session = frappe.local.session
	user = session.user
	cached = (frappe.local.role_permissions, frappe.local.user_perms)
	session.user = "Administrator"
	frappe.local.role_permissions = {}
	frappe.local.user_perms = None
	try:
		yield user
	finally:
		session.user = user
		frappe.local.role_permissions, frappe.local.user_perms = cached


def closes_as_unit(work_order_doc):
	"""A Simple Cutting User closes directly, without a Close Request, their unit's cutting Work Order and the Work Orders Simple Cutting made from their unit's lots."""
	units = get_user_simple_suppliers()
	if work_order_doc.get("supplier") in units and get_unit_location(work_order_doc.supplier):
		return is_cutting_work_order(work_order_doc)
	return bool(
		is_made_by_simple_cutting(work_order_doc) and has_unit_cutting_work_order(work_order_doc.lot, units)
	)


def is_made_by_simple_cutting(work_order_doc):
	owner = work_order_doc.get("owner")
	return bool(owner) and owner != "Administrator" and ROLE in frappe.get_roles(owner)


def get_simple_cutting_users() -> set[str]:
	"""Return all non-Administrator users with the Simple Cutting User or Compacting User role."""
	users = frappe.get_all(
		"Has Role",
		filters={"role": ["in", [ROLE, COMPACTING_ROLE]], "parenttype": "User"},
		pluck="parent",
		limit_page_length=0,
	)
	return {user for user in users if user and user != "Administrator"}


def is_simple_cutting_work_order(work_order_doc, simple_users: set[str] | None = None) -> bool:
	"""Return True iff the Work Order was created in Simple Cutting or Compacting Cutting DC."""
	if cint(work_order_doc.get(SIMPLE_CUTTING_WO_FIELD)) or cint(
		work_order_doc.get("sd_process_cost_pending")
	):
		return True
	owner = work_order_doc.get("owner")
	if simple_users is not None:
		return bool(owner) and owner in simple_users
	if not owner or owner == "Administrator":
		return False
	return bool({ROLE, COMPACTING_ROLE} & set(frappe.get_roles(owner)))


def has_unit_cutting_work_order(lot, units):
	"""The lot has a submitted Work Order at one of `units` that is a cutting Work Order."""
	if not lot or not units:
		return False
	for name in frappe.get_all(
		"YRP Work Order", filters={"lot": lot, "supplier": ["in", units], "docstatus": 1}, pluck="name"
	):
		if get_unit_location(
			frappe.db.get_value("YRP Work Order", name, "supplier")
		) and is_cutting_work_order(frappe.get_doc("YRP Work Order", name)):
			return True
	return False
