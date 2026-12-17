import frappe
from frappe import _
from frappe.model.workflow import apply_workflow
from frappe.utils import add_days, flt, getdate, nowdate
from yrp.yrp.doctype.yrp_process_cost.yrp_process_cost import (
	_cancel_process_cost_via_workflow,
	is_flat_process_cost,
)
from yrp.yrp.doctype.yrp_work_order.yrp_work_order import get_process_cost_rate

from essdee_yrp.bulk_work_order import new_work_order
from essdee_yrp.cutting.simple.config import (
	as_system_user,
	check_simple_user,
	get_cutting_process,
	get_simple_suppliers,
	get_user_simple_suppliers,
	is_cutting_work_order,
)
from essdee_yrp.garment_work_order import calculate_garment_work_order
from essdee_yrp.overrides.work_order import PROCESS_COST_PENDING_FIELD
from essdee_yrp.wo_assignment.process_cost import PROCESS_COST, create_lot_process_cost

PAGE_LENGTH = 20


@frappe.whitelist()
def search_addable_lots(search=None):
	"""Lots whose IPD has a cutting process and no priced cutting Work Order at a Simple Cutting unit yet."""
	check_simple_user()
	taken = get_lots_with_simple_work_order()
	rows = frappe.db.sql(
		"""
		SELECT lot.name, lot.item, lot.production_detail, ipd.approval_status
		FROM `tabSD YRP Lot` lot
		JOIN `tabYRP Item Production Detail` ipd ON ipd.name = lot.production_detail
		WHERE IFNULL(ipd.cutting_process, '') != ''
			AND (lot.name LIKE %(search)s OR lot.item LIKE %(search)s)
			AND lot.name NOT IN %(taken)s
		ORDER BY lot.creation DESC
		LIMIT %(limit)s
		""",
		{"search": f"%{search or ''}%", "taken": taken or [""], "limit": PAGE_LENGTH},
		as_dict=True,
	)
	return [
		{
			"name": row.name,
			"description": row.item,
			"production_detail": row.production_detail,
			"ipd_status": row.approval_status or "Not Approved",
		}
		for row in rows
	]


def get_lots_with_simple_work_order():
	return list({row.lot for row in get_simple_cutting_work_orders() if not row.process_cost_pending})


def get_simple_cutting_work_orders(lot=None):
	"""Draft and submitted cutting Work Orders at any Simple Cutting unit."""
	suppliers = get_simple_suppliers()
	if not suppliers:
		return []
	filters = {"docstatus": ["<", 2], "supplier": ["in", suppliers]}
	if lot:
		filters["lot"] = lot
	rows = frappe.get_all(
		"YRP Work Order",
		filters=filters,
		fields=[
			"name",
			"lot",
			"supplier",
			"process_name",
			"production_detail",
			f"{PROCESS_COST_PENDING_FIELD} as process_cost_pending",
		],
		order_by="creation",
	)
	return [row for row in rows if is_cutting_work_order(row)]


@frappe.whitelist()
def create_lot_work_order(lot, supplier, rate=None):
	"""Create and submit the lot's cutting Work Order at a Simple Cutting unit for the full lot quantity."""
	check_simple_user()
	if supplier not in get_user_simple_suppliers():
		frappe.throw(_("{0} is not a Simple Cutting unit.").format(supplier))
	if flt(rate) <= 0:
		frappe.throw(_("Enter a Rate greater than 0."))
	pending = get_pending_work_order(lot, supplier)
	if pending:
		return {"lot": lot, "work_order": pending, **set_pending_process_cost(pending, rate)}
	lot_doc = get_lot(lot)
	header = frappe._dict(
		process_name=get_cutting_process(lot_doc.production_detail),
		supplier=supplier,
		source_location=supplier,
		wo_date=nowdate(),
		planned_start_date=nowdate(),
		planned_end_date=nowdate(),
		expected_delivery_date=nowdate(),
	)
	row = frappe._dict(lot=lot, item=lot_doc.item, production_detail=lot_doc.production_detail)
	work_order = new_work_order(header, row)
	cost = ensure_process_cost(work_order, flt(rate))
	work_order.insert()
	quantities = [
		{"source_row": row.name, "qty": row.quantity}
		for row in lot_doc.lot_order_details
		if flt(row.quantity) > 0
	]
	calculate_garment_work_order(work_order.name, quantities)
	work_order = frappe.get_doc("YRP Work Order", work_order.name)
	work_order.submit()
	return {"lot": lot, "work_order": work_order.name, **cost}


def get_pending_work_order(lot, supplier):
	"""The lot's compacting Work Order waiting for its Process Cost; it must be at `supplier`."""
	pending = [row for row in get_simple_cutting_work_orders(lot) if row.process_cost_pending]
	if not pending:
		return None
	if pending[0].supplier != supplier:
		frappe.throw(
			_("Lot {0} was sent to {1} by the compacting unit. Add it under {1}.").format(
				lot, pending[0].supplier
			)
		)
	return pending[0].name


def set_pending_process_cost(work_order, rate):
	"""Approve the Lot's Process Cost at `rate`, price the submitted Work Order with it and clear Process Cost Pending."""
	frappe.db.get_value("YRP Work Order", work_order, "name", for_update=True)
	doc = frappe.get_doc("YRP Work Order", work_order)
	doc.check_permission("read")
	if doc.docstatus != 1 or not doc.is_process_cost_pending:
		frappe.throw(_("Work Order {0} is not waiting for a Process Cost.").format(frappe.bold(work_order)))
	cost = ensure_process_cost(doc, flt(rate))
	doc.set(PROCESS_COST_PENDING_FIELD, 0)
	doc.set_receivable_process_costs(require_approved=True)
	for row in doc.receivables:
		row.db_update()
	doc.db_set({"process_cost": doc.process_cost, PROCESS_COST_PENDING_FIELD: 0})
	doc.add_comment("Info", _("Process Cost {0} set at rate {1}.").format(doc.process_cost, flt(rate)))
	return cost


def ensure_process_cost(work_order, rate):
	"""The approved cost the Work Order fetches at `rate`; another rate expires it and adds a Lot cost."""
	current = work_order.get_receivable_process_cost()
	if current and get_flat_rate(work_order.item, current) == flt(rate, 3):
		return {"process_cost": current, "expired_process_cost": None}
	with as_system_user() as user:
		if current:
			expire_process_cost(current, work_order.wo_date)
		name = create_lot_process_cost(work_order, rate, current)
		for action in ("Submit", "Approve"):
			apply_workflow(frappe.get_doc(PROCESS_COST, name), action)
	frappe.db.set_value(PROCESS_COST, name, "owner", user, update_modified=False)
	return {"process_cost": name, "expired_process_cost": current}


def get_flat_rate(item, process_cost_name):
	"""Rate of a flat Process Cost; None when it is priced per attribute value."""
	process_cost = frappe.get_doc(PROCESS_COST, process_cost_name)
	if not is_flat_process_cost(process_cost):
		return None
	return flt(get_process_cost_rate(item, 0, process_cost), 3)


def expire_process_cost(name, on_date):
	"""End the cost the day before `on_date`; a cost starting that day goes to Expired through its workflow."""
	process_cost = frappe.get_doc(PROCESS_COST, name)
	if getdate(process_cost.from_date) < getdate(on_date):
		process_cost.to_date = add_days(on_date, -1)
		process_cost.save()
		return
	_cancel_process_cost_via_workflow(process_cost)


def get_lot(lot):
	if not lot or not frappe.db.exists("SD YRP Lot", lot):
		frappe.throw(_("Lot {0} does not exist.").format(lot))
	lot_doc = frappe.get_doc("SD YRP Lot", lot)
	if not lot_doc.production_detail:
		frappe.throw(_("Lot {0} has no Item Production Detail.").format(lot))
	if not get_cutting_process(lot_doc.production_detail):
		frappe.throw(
			_("Item Production Detail {0} of Lot {1} has no Cutting Process.").format(
				lot_doc.production_detail, lot
			)
		)
	if not any(flt(row.quantity) > 0 for row in lot_doc.lot_order_details):
		frappe.throw(_("Lot {0} has no order quantity to cut.").format(lot))
	return lot_doc


def validate_new_work_order(doc):
	"""Block a second cutting Work Order for a lot at the Simple Cutting units; reworks stay allowed."""
	if not doc.is_new() or doc.get("is_rework") or not doc.lot or not doc.production_detail:
		return
	if doc.supplier in get_simple_suppliers() and is_cutting_work_order(doc):
		check_no_simple_work_order(doc.lot)


def check_no_simple_work_order(lot):
	existing = get_simple_cutting_work_orders(lot)
	if existing:
		frappe.throw(
			_("Lot {0} already has cutting Work Order {1} at {2}.").format(
				lot, existing[0].name, existing[0].supplier
			)
		)
