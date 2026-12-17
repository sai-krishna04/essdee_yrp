from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase

from essdee_yrp.cutting.simple import config
from essdee_yrp.fabric_store.documents import work_order

DOC = frappe._dict(supplier="Unit A", production_detail="IPD-1", process_name="Cutting")
NOT_MANAGER = {"approver_role": "Factory Manager", "is_close_manager": False}


class TestUnitClose(UnitTestCase):
	def permission(self, closes_as_unit):
		with (
			patch.object(work_order, "get_close_permission", return_value=dict(NOT_MANAGER)),
			patch.object(work_order, "closes_as_unit", return_value=closes_as_unit),
		):
			return work_order.get_work_order_close_permission(DOC)

	def test_simple_unit_work_order_closes_like_a_manager(self):
		permission = self.permission(True)
		self.assertTrue(permission["is_close_manager"])
		self.assertTrue(permission["closes_as_unit"])

	def test_other_work_orders_keep_the_close_request(self):
		permission = self.permission(False)
		self.assertFalse(permission["is_close_manager"])
		self.assertNotIn("closes_as_unit", permission)


class TestClosesAsUnit(UnitTestCase):
	def closes(self, supplier, owner_is_simple, lot_has_unit_cutting=True, is_cutting=False):
		doc = frappe._dict(supplier=supplier, lot="LOT-1", owner="cutter@example.com")
		with (
			patch.object(config, "get_user_simple_suppliers", return_value=["Unit A"]),
			patch.object(config, "get_unit_location", return_value="Unit A Location"),
			patch.object(config, "is_cutting_work_order", return_value=is_cutting),
			patch.object(config, "is_made_by_simple_cutting", return_value=owner_is_simple),
			patch.object(config, "has_unit_cutting_work_order", return_value=lot_has_unit_cutting),
		):
			return config.closes_as_unit(doc)

	def test_work_order_simple_cutting_made_from_the_units_lot_closes_directly(self):
		self.assertTrue(self.closes("Stitching Unit", owner_is_simple=True))

	def test_other_work_orders_of_the_lot_still_need_a_close_request(self):
		self.assertFalse(self.closes("Knitting Unit", owner_is_simple=False))
		self.assertFalse(self.closes("Stitching Unit", owner_is_simple=True, lot_has_unit_cutting=False))

	def test_units_own_work_order_closes_directly_only_when_it_is_cutting(self):
		self.assertTrue(self.closes("Unit A", owner_is_simple=False, is_cutting=True))
		self.assertFalse(self.closes("Unit A", owner_is_simple=False))
