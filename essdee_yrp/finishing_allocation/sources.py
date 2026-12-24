"""Live facts per Lot for the Finishing Allocation: Finishing Plan, Work Order, MRP, status and T&A."""

import frappe
from frappe.utils import flt
from yrp.attribute_read_context import attribute_read_scope

from essdee_yrp.finishing.box_sticker import get_missing_box_sticker_prices
from essdee_yrp.lot_pricing import get_explicit_lot_price_map, get_production_order_price_map
from essdee_yrp.production_order_workflow import get_fg_pieces_per_box
from essdee_yrp.time_and_action.create import LOT, TIME_AND_ACTION
from essdee_yrp.time_and_action.cutting_dates import CUTTING_PLAN, is_cutting_completed
from essdee_yrp.time_and_action.sheet import get_lot_stages, get_stage
from essdee_yrp.time_and_action.web import add_progress
from essdee_yrp.time_and_action.work_order_dates import get_lot_cut_quantities

FINISHING_PLAN = "SD YRP Finishing Plan"
WORK_ORDER = "YRP Work Order"
WORK_ORDER_CALCULATED_ITEM = "YRP Work Order Calculated Item"
PRODUCTION_ORDER = "YRP Production Order"
# Partially Dispatched and every later fp_status: the sheet already calls these lots Dispatched.
DONE_STATUSES = (
	"Partially Dispatched",
	"Dispatched",
	"Fully Dispatched",
	"Ready for Audit",
	"Audit Completed",
	"Auto Closed",
	"OCR Completed",
	"P&L Submitted",
)
MRP_UPDATED = "Updated"
MRP_NOT_UPDATED = "Not updated"
MRP_NO_PPO = "No PPO"
NO_TIME_AND_ACTION = "No T&A"
FINAL_SHEET_STATUSES = ("Dispatched", "Completed")


def is_done_status(fp_status) -> bool:
	return fp_status in DONE_STATUSES


def get_lot_facts(lots) -> dict:
	"""{lot: facts} for every Lot, read in a few batched queries; the MRP status is left to `add_mrp_statuses`."""
	lots = sorted(set(lots))
	if not lots:
		return {}
	facts = {
		row.name: frappe._dict(row, lot=row.name)
		for row in frappe.get_all(
			LOT,
			filters={"name": ["in", lots]},
			fields=["name", "item", "total_planned_qty", "total_order_quantity", "production_order"],
		)
	}
	add_finishing_plans(facts)
	add_time_and_actions(facts)
	add_cutting(facts)
	stages = get_lot_stages(lots)
	for lot_facts in facts.values():
		lot_facts.is_done = is_done_status(lot_facts.fp_status)
		lot_facts.lot_qty = get_lot_qty(lot_facts)
		lot_facts.status = stages.get(lot_facts.lot, NO_TIME_AND_ACTION)
		lot_facts.is_open = is_open_lot(lot_facts)
	return facts


def get_row_facts(rows) -> dict:
	"""{Lot or Production Order: facts} of allocation rows (see get_row_key)."""
	return {
		**get_lot_facts([row.lot for row in rows if row.lot]),
		**get_production_order_facts([row.production_order for row in rows if not row.lot]),
	}


def get_row_key(row) -> str:
	"""A row's Lot, else its Production Order (a T&A with no Lot yet)."""
	return row.lot or row.production_order


def get_production_order_facts(orders) -> dict:
	"""{production order: facts} from its newest T&A (an In Progress one first); qty is pieces, the T&A's boxes x the
	FG Item's pieces per box."""
	orders = sorted(set(orders))
	if not orders:
		return {}
	rows = frappe.get_all(
		TIME_AND_ACTION,
		filters={"against": PRODUCTION_ORDER, "against_id": ["in", orders]},
		fields=["name", "against_id", "item", "qty", "status"],
		order_by="creation desc",
	)
	add_progress(rows)
	steps = get_time_and_action_steps([row.name for row in rows])
	facts = {}
	for row in sorted(rows, key=lambda row: row.status != "In Progress"):
		if row.against_id in facts:
			continue
		is_open = row.status == "In Progress"
		facts[row.against_id] = frappe._dict(
			production_order=row.against_id,
			item=row.item,
			lot_qty=get_production_order_pieces(row.item, row.qty),
			time_and_action=row.name if is_open else None,
			next_action=row.next_action,
			status=get_stage(steps.get(row.name, {})),
			is_open=is_open,
		)
	return facts


def get_production_order_pieces(item, boxes) -> float:
	"""Boxes x the FG Item Master's pieces per box; the boxes when the item has none."""
	pieces_per_box = get_fg_pieces_per_box(item)["pieces_per_box"]
	return flt(boxes) * pieces_per_box if pieces_per_box else flt(boxes)


def get_time_and_action_steps(names) -> dict:
	"""{T&A: {action: {actual}}} in action order, as `get_stage` reads them."""
	steps = {}
	for detail in frappe.get_all(
		"SD YRP Time and Action Detail",
		filters={"parenttype": TIME_AND_ACTION, "parentfield": "details", "parent": ["in", names or [""]]},
		fields=["parent", "action", "actual_date as actual"],
		order_by="parent asc, idx asc",
	):
		steps.setdefault(detail.parent, {})[detail.action] = {"actual": detail.actual}
	return steps


def is_open_lot(lot_facts) -> bool:
	"""Still in finishing: an In Progress T&A whose sheet Status is not final, or a Finishing Plan that is not Done."""
	if lot_facts.time_and_action and lot_facts.status not in FINAL_SHEET_STATUSES:
		return True
	return bool(lot_facts.finishing_plan and not lot_facts.is_done)


def add_mrp_statuses(facts):
	"""Set each Lot's `mrp_status` (Production Order rows have none); only the /web view shows it, so the schedule on save skips this per-Lot read."""
	work_orders = get_mrp_work_orders([lot_facts.work_order for lot_facts in facts.values()])
	with attribute_read_scope():
		for lot_facts in facts.values():
			if lot_facts.lot:
				lot_facts.mrp_status = get_mrp_status(lot_facts, work_orders.get(lot_facts.work_order))


def get_mrp_work_orders(names) -> dict:
	"""{name: Work Order} with only what the Box Sticker MRP check reads (lot, item, calculated items), in two queries."""
	work_orders = {
		row.name: frappe._dict(row, work_order_calculated_items=[])
		for row in frappe.get_all(
			WORK_ORDER,
			filters={"name": ["in", [name for name in names if name] or [""]]},
			fields=["name", "lot", "item"],
		)
	}
	for row in frappe.get_all(
		WORK_ORDER_CALCULATED_ITEM,
		filters={
			"parenttype": WORK_ORDER,
			"parentfield": "work_order_calculated_items",
			"parent": ["in", list(work_orders) or [""]],
		},
		fields=["parent", "item_variant", "quantity"],
		order_by="parent asc, idx asc",
	):
		work_orders[row.parent].work_order_calculated_items.append(row)
	return work_orders


def add_cutting(facts):
	"""Cut qty and whether every submitted Cutting Plan is Completed (all colours ticked), per Lot."""
	cut_quantities = get_lot_cut_quantities(list(facts))
	plans = {}
	for plan in frappe.get_all(
		CUTTING_PLAN, filters={"lot": ["in", list(facts)], "docstatus": 1}, fields=["lot", "cp_status"]
	):
		plans.setdefault(plan.lot, []).append(plan)
	for lot, lot_facts in facts.items():
		lot_facts.cutting_qty = cut_quantities.get(lot, 0)
		lot_facts.is_cutting_completed = is_cutting_completed(plans.get(lot))


def add_finishing_plans(facts):
	plans = frappe.get_all(
		FINISHING_PLAN,
		filters={"lot": ["in", list(facts)], "docstatus": ["<", 2]},
		fields=["name", "lot", "work_order", "fp_status"],
		order_by="creation asc",
	)
	for plan in plans:
		facts[plan.lot].update(finishing_plan=plan.name, work_order=plan.work_order, fp_status=plan.fp_status)
	work_orders = [plan.work_order for plan in plans if plan.work_order]
	details = {
		row.name: row
		for row in frappe.get_all(
			WORK_ORDER,
			filters={"name": ["in", work_orders or [""]]},
			fields=["name", "planned_quantity", "supplier", "supplier_name", "status"],
		)
	}
	for lot_facts in facts.values():
		work_order = details.get(lot_facts.work_order)
		if work_order:
			lot_facts.update(
				work_order_qty=work_order.planned_quantity,
				work_order_unit=work_order.supplier,
				work_order_unit_name=work_order.supplier_name,
				work_order_status=work_order.status,
			)


def add_time_and_actions(facts):
	rows = frappe.get_all(
		TIME_AND_ACTION,
		filters={"against": LOT, "against_id": ["in", list(facts)], "status": "In Progress"},
		fields=["name", "against_id"],
	)
	add_progress(rows)
	for row in rows:
		facts[row.against_id].update(time_and_action=row.name, next_action=row.next_action)


def get_lot_qty(lot_facts) -> float:
	"""The cutting qty once cutting is completed, else the Lot's planned qty."""
	return flt(lot_facts.cutting_qty) if lot_facts.is_cutting_completed else get_lot_planned_qty(lot_facts)


def get_lot_column_qty(lot_facts) -> float:
	"""The Quantity column: the cutting qty once cutting is completed, else the Lot's order qty; pieces for a Production
	Order row."""
	if not lot_facts.lot:
		return flt(lot_facts.lot_qty)
	return (
		flt(lot_facts.cutting_qty) if lot_facts.is_cutting_completed else flt(lot_facts.total_order_quantity)
	)


def get_lot_planned_qty(lot_facts) -> float:
	"""The packing Work Order's planned qty, else the Lot's planned qty, else its order qty (Lots rarely fill planned qty)."""
	return (
		flt(lot_facts.work_order_qty)
		or flt(lot_facts.total_planned_qty)
		or flt(lot_facts.total_order_quantity)
	)


def get_mrp_status(lot_facts, work_order=None) -> str:
	"""The packing Work Order submit rule: every size needs a Lot-wise MRP unless the PPO skips Box Stickers.
	`work_order`: the Lot's Work Order already read (see get_mrp_work_orders), else it is loaded by name."""
	if not lot_facts.production_order:
		return MRP_NO_PPO
	if lot_facts.work_order:
		return (
			MRP_NOT_UPDATED
			if get_missing_box_sticker_prices(work_order or lot_facts.work_order)
			else MRP_UPDATED
		)
	production_order = frappe.get_cached_doc(PRODUCTION_ORDER, lot_facts.production_order)
	if production_order.skip_box_sticker_print:
		return MRP_UPDATED
	sizes = get_production_order_price_map(production_order)
	prices = get_explicit_lot_price_map(lot_facts.lot, lot_facts.production_order)
	is_updated = bool(sizes) and all(flt(prices.get(size)) > 0 for size in sizes)
	return MRP_UPDATED if is_updated else MRP_NOT_UPDATED
