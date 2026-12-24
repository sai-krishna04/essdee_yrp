import frappe
from frappe.utils import flt

from essdee_yrp.time_and_action.create import create_time_and_action, get_production_order_qty, get_sizes
from essdee_yrp.time_and_action.production_order import convert_to_lot_time_and_action
from essdee_yrp.time_and_action.sheet import get_time_and_action_sheet
from essdee_yrp.time_and_action.sync import sync_ipd_sizes, sync_time_and_actions
from essdee_yrp.time_and_action.test_create import submitted_production_order
from essdee_yrp.time_and_action.test_rules import DEPENDENCIES, STEPS, set_window
from essdee_yrp.time_and_action.testing import (
	TimeAndActionTestCase,
	make_lot,
	make_master,
	use_company_holidays,
)

TIME_AND_ACTION = "SD YRP Time and Action"
LOT = "SD YRP Lot"
PRODUCTION_ORDER = "YRP Production Order"
START = "2026-11-02"


def sized_ipd():
	"""An Item Production Detail whose packing sizes are known."""
	for name in frappe.get_all(LOT, filters={"production_detail": ["is", "set"]}, pluck="production_detail"):
		if get_sizes(name):
			return name
	raise AssertionError("erp-migration-test needs a Lot with a sized Item Production Detail")


def save_lot(lot, **values):
	"""Save `lot` through its controller hooks with `values`, skipping its order recalculation."""
	doc = frappe.get_doc(LOT, lot)
	doc.update(values)
	doc.flags.ignore_validate = True
	doc.flags.ignore_mandatory = True
	doc.flags.ignore_links = True
	doc.save()
	return doc


def stored(name):
	return frappe.db.get_value(TIME_AND_ACTION, name, ["item", "qty", "sizes", "against_id"], as_dict=True)


def dated_rows(name):
	"""The T&A's dates and every child row (details, revisions, logs), to prove a sync leaves them alone."""
	parent = frappe.db.get_value(
		TIME_AND_ACTION, name, ["start_date", "end_date", "status", "delay", "rescheduled_delay", "revised"], as_dict=True
	)
	children = frappe.get_all("SD YRP Time and Action Detail", filters={"parent": name}, fields=["*"], order_by="idx")
	revisions = frappe.db.count("SD YRP Time and Action Revised Date", {"parent": name})
	return parent, children, revisions


class TestTimeAndActionSync(TimeAndActionTestCase):
	def setUp(self):
		use_company_holidays([], "2025-01-01", "2028-12-31")
		set_window(3650, 3650)
		self.master = make_master(STEPS, DEPENDENCIES)

	def sheet_rows(self):
		return {row["name"]: row for row in get_time_and_action_sheet(masters=[self.master.name])["rows"]}

	def bare_lot_time_and_action(self):
		"""A Lot T&A created before the Lot has an item, IPD or qty, like TA-2026-00092."""
		lot = make_lot()
		frappe.db.set_value(LOT, lot, {"item": None, "production_detail": None, "total_order_quantity": 0})
		return lot, create_time_and_action(LOT, lot, self.master.name, START)

	def test_po_time_and_action_stores_order_item_qty_and_sizes(self):
		order = frappe.get_doc(PRODUCTION_ORDER, submitted_production_order())
		name = create_time_and_action(PRODUCTION_ORDER, order.name, self.master.name, START)
		values = stored(name)
		self.assertTrue(order.item)
		self.assertEqual(
			(values.item, values.qty, values.sizes),
			(order.item, get_production_order_qty(order), get_sizes(order.production_detail)),
		)
		self.assertEqual(self.sheet_rows()[name]["item"], order.item)

	def test_po_change_syncs_its_time_and_action(self):
		order = frappe.get_doc(PRODUCTION_ORDER, submitted_production_order())
		name = create_time_and_action(PRODUCTION_ORDER, order.name, self.master.name, START)
		other = frappe.db.get_value("Item", {"name": ["!=", order.item], "disabled": 0}, "name")
		order.item = other
		self.assertEqual(sync_time_and_actions(order), [name])
		self.assertEqual(stored(name).item, other)
		self.assertEqual(sync_time_and_actions(order), [])

	def test_converted_lot_time_and_action_takes_lot_values_and_shows_in_sheet(self):
		order = submitted_production_order()
		source = create_time_and_action(PRODUCTION_ORDER, order, self.master.name, START)
		lot = make_lot()
		frappe.db.set_value(LOT, lot, {"production_order": order, "total_order_quantity": 240})
		[copy] = convert_to_lot_time_and_action(source, [lot])
		lot_item = frappe.db.get_value(LOT, lot, "item")
		self.assertEqual((stored(copy).item, stored(copy).qty), (lot_item, 240))
		row = self.sheet_rows()[copy]
		self.assertEqual((row["against"], row["lot"], row["item"]), (LOT, lot, lot_item))

	def test_zero_qty_time_and_action_shows_in_sheet_with_its_item(self):
		lot, name = self.bare_lot_time_and_action()
		self.assertIn(name, self.sheet_rows())
		item = frappe.db.get_value(LOT, {"item": ["is", "set"]}, "item")
		save_lot(lot, item=item)
		row = self.sheet_rows()[name]
		self.assertEqual((row["item"], flt(row["qty"])), (item, 0))

	def test_lot_item_change_updates_time_and_action(self):
		lot = make_lot()
		name = create_time_and_action(LOT, lot, self.master.name, START)
		other = frappe.db.get_value("Item", {"name": ["!=", stored(name).item], "disabled": 0}, "name")
		save_lot(lot, item=other)
		self.assertEqual(stored(name).item, other)

	def test_lot_qty_change_updates_time_and_action_qty_only(self):
		lot = make_lot()
		name = create_time_and_action(LOT, lot, self.master.name, START)
		dates = dated_rows(name)
		modified = frappe.db.get_value(TIME_AND_ACTION, name, "modified")
		save_lot(lot, total_order_quantity=flt(stored(name).qty) + 120)
		self.assertEqual(flt(stored(name).qty), flt(frappe.db.get_value(LOT, lot, "total_order_quantity")))
		self.assertEqual(dated_rows(name), dates)
		self.assertEqual(frappe.db.get_value(TIME_AND_ACTION, name, "modified"), modified)

	def test_setting_lot_ipd_updates_qty_and_sizes_from_zero(self):
		lot, name = self.bare_lot_time_and_action()
		self.assertEqual((flt(stored(name).qty), stored(name).sizes), (0, None))
		ipd = sized_ipd()
		for quantity in (200, 160):
			frappe.get_doc(
				{
					"doctype": "SD YRP Lot Order Detail",
					"parent": lot,
					"parenttype": LOT,
					"parentfield": "lot_order_details",
					"quantity": quantity,
				}
			).db_insert()
		save_lot(lot, production_detail=ipd)
		self.assertEqual((stored(name).qty, stored(name).sizes), (360, get_sizes(ipd)))

	def test_ipd_change_refreshes_sizes(self):
		lot = make_lot()
		ipd = sized_ipd()
		frappe.db.set_value(LOT, lot, "production_detail", ipd)
		name = create_time_and_action(LOT, lot, self.master.name, START)
		frappe.db.set_value(TIME_AND_ACTION, name, "sizes", "OLD")
		sync_ipd_sizes(frappe.get_doc("YRP Item Production Detail", ipd))
		self.assertEqual(stored(name).sizes, get_sizes(ipd))
