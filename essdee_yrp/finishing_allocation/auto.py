"""A new T&A's Lot or Production Order goes onto its finishing unit: the T&A's planned supplier with an allocation,
else (a Lot) the packing Work Order's supplier."""

import frappe

from essdee_yrp.finishing_allocation.allocation import ALLOCATION, ALLOCATION_ROW
from essdee_yrp.finishing_allocation.sources import FINISHING_PLAN, WORK_ORDER
from essdee_yrp.time_and_action.create import LOT

DEFAULT_TARGET = 12000


def get_allocation_units(suppliers) -> set:
	suppliers = [supplier for supplier in suppliers if supplier]
	if not suppliers:
		return set()
	return set(frappe.get_all(ALLOCATION, filters={"unit": ["in", suppliers]}, pluck="unit"))


def get_planned_unit(time_and_action) -> str | None:
	"""The first planned supplier (in row order) that is a Finishing Allocation unit."""
	suppliers = [row.supplier for row in time_and_action.planned_suppliers] if time_and_action else []
	units = get_allocation_units(suppliers)
	return next((supplier for supplier in suppliers if supplier in units), None)


def get_packing_work_order_supplier(lot) -> str | None:
	"""The supplier of the Lot's Finishing Plan Work Order, else of its newest packing Work Order (submitted first)."""
	work_order = frappe.db.get_value(
		FINISHING_PLAN, {"lot": lot, "docstatus": ["<", 2], "work_order": ["is", "set"]}, "work_order"
	)
	if work_order:
		return frappe.db.get_value(WORK_ORDER, work_order, "supplier")
	suppliers = frappe.get_all(
		WORK_ORDER,
		filters={"lot": lot, "includes_packing": 1, "docstatus": ["<", 2]},
		pluck="supplier",
		order_by="docstatus desc, creation desc",
		limit=1,
	)
	return suppliers[0] if suppliers else None


def get_finishing_unit(lot, time_and_action=None) -> str | None:
	"""The T&A's planned finishing unit, else the packing Work Order's supplier when it has an allocation."""
	planned = get_planned_unit(time_and_action)
	if planned:
		return planned
	supplier = get_packing_work_order_supplier(lot)
	return supplier if supplier in get_allocation_units([supplier]) else None


def allocate_time_and_action(doc, method=None):
	"""T&A after_insert: a new T&A's Lot or Production Order goes onto its finishing unit unless it is on one already.
	Nothing else adds rows, so a deleted row stays deleted."""
	field = "lot" if doc.against == LOT else "production_order"
	if frappe.db.exists(ALLOCATION_ROW, {"parenttype": ALLOCATION, field: doc.against_id}):
		return
	unit = get_finishing_unit(doc.against_id, doc) if doc.against == LOT else get_planned_unit(doc)
	if unit:
		add_rows(unit, [{field: doc.against_id}])


def add_rows(unit, rows):
	"""Append `rows` ({lot} or {production_order}) at the bottom with the unit's last target, as Add lots does."""
	allocation = frappe.get_doc(ALLOCATION, unit)
	target = allocation.rows[-1].target if allocation.rows else DEFAULT_TARGET
	for row in rows:
		allocation.append("rows", {**row, "target": target})
	allocation.flags.ignore_permissions = True
	allocation.save()
