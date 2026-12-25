import json
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase, UnitTestCase
from frappe.utils import add_days, nowdate

from essdee_yrp.cutting.compacting import add_lot, process_cost, workspace
from essdee_yrp.cutting.simple import add_lot as simple_add_lot
from essdee_yrp.cutting.simple import lot_workspace as simple_lot_workspace
from essdee_yrp.fabric_store.documents.work_order import get_work_order_workspace
from essdee_yrp.overrides.work_order import PROCESS_COST_PENDING_FIELD, EssdeeWorkOrder

SOURCE_LOT = "LOT-005"
FROM_LOCATION = "Seed Main Store"
SUPPLIER = "Seed Cutting Unit"
USER = "compacting-test@example.com"


def make_lot():
	lot = frappe.copy_doc(frappe.get_doc("SD YRP Lot", SOURCE_LOT))
	lot.lot_name = "CMP-" + frappe.generate_hash(length=8).upper()
	lot.production_order = None
	lot.insert(ignore_permissions=True)
	return lot


def receive_cloth(lot, deliverables):
	entry = frappe.new_doc("YRP Stock Entry")
	entry.update({"purpose": "Material Receipt", "to_warehouse": FROM_LOCATION})
	entry.posting_date = add_days(nowdate(), -1)
	entry.set_posting_time = 1
	for row in deliverables:
		entry.append(
			"items",
			{
				"item": row["item_variant"],
				"qty": row["required_qty"],
				"uom": row["uom"],
				"lot": lot,
				"received_type": "Accepted",
				"rate": 100,
			},
		)
	entry.insert(ignore_permissions=True)
	entry.submit()


def ensure_user(role):
	if not frappe.db.exists("User", USER):
		frappe.get_doc(
			{"doctype": "User", "email": USER, "first_name": "Compacting", "send_welcome_email": 0}
		).insert(ignore_permissions=True)
	user = frappe.get_doc("User", USER)
	user.set("roles", [])
	user.add_roles(role)


class TestCompactingAddLot(IntegrationTestCase):
	def setUp(self):
		if not frappe.db.exists("SD YRP Lot", SOURCE_LOT):
			self.skipTest(f"Seed lot {SOURCE_LOT} is not on this site")
		self.lot = make_lot().name
		ensure_user("Compacting User")
		frappe.set_user(USER)
		self.deliverables = add_lot.get_compacting_lot_deliverables(self.lot)
		frappe.set_user("Administrator")
		receive_cloth(self.lot, self.deliverables)
		frappe.set_user(USER)

	def tearDown(self):
		frappe.set_user("Administrator")

	def add(self, share=0.5):
		quantities = [{**row, "qty": round(row["required_qty"] * share, 3)} for row in self.deliverables]
		return add_lot.create_compacting_lot(self.lot, FROM_LOCATION, SUPPLIER, json.dumps(quantities))

	def test_add_lot_submits_pending_work_order_and_dc_of_entered_quantities(self):
		result = self.add()

		work_order = frappe.get_doc("YRP Work Order", result["work_order"])
		self.assertEqual((work_order.docstatus, work_order.get(PROCESS_COST_PENDING_FIELD)), (1, 1))
		self.assertFalse(work_order.process_cost)
		self.assertEqual({row.cost for row in work_order.receivables}, {0})
		challan = frappe.get_doc("YRP Delivery Challan", result["delivery_challan"])
		self.assertEqual(
			(challan.docstatus, challan.from_location, challan.supplier), (0, FROM_LOCATION, SUPPLIER)
		)
		if challan.is_internal_unit:
			self.assertEqual(challan.transfer_complete, 0)
		delivered = {row.item_variant: row.delivered_quantity for row in challan.items}
		expected = {row["item_variant"]: round(row["required_qty"] * 0.5, 3) for row in self.deliverables}
		self.assertEqual(delivered, expected)

	def test_cutting_dc_page_lists_work_orders_of_compacting_users(self):
		work_order = self.add()["work_order"]
		users = workspace.get_compacting_users()
		self.assertIn(frappe.db.get_value("YRP Work Order", work_order, "owner"), users)
		self.assertNotIn("Administrator", users)

	def test_deliverables_carry_item_and_attributes(self):
		for row in self.deliverables:
			self.assertTrue(row["item"])
			self.assertIsInstance(row["attributes"], dict)

	def test_lot_with_a_cutting_work_order_cannot_be_added_again(self):
		self.add()
		self.assertRaises(frappe.ValidationError, self.add)
		self.assertNotIn(self.lot, [row["name"] for row in add_lot.search_compacting_lots(self.lot)])

	def test_grn_waits_until_process_cost_is_updated(self):
		work_order = self.add()["work_order"]
		grn = frappe._dict(against="YRP Work Order", against_id=work_order, is_return=0)
		self.assertRaises(frappe.ValidationError, process_cost.validate_grn_process_cost, grn)
		actions = get_work_order_workspace(work_order)["capabilities"]
		self.assertTrue(actions.get("update_process_cost"))
		self.assertFalse(actions.get("create_goods_received_note"))

		process_cost.update_process_cost(work_order, 12)

		self.assertFalse(get_work_order_workspace(work_order)["capabilities"].get("update_process_cost"))

		doc = frappe.get_doc("YRP Work Order", work_order)
		self.assertEqual(doc.get(PROCESS_COST_PENDING_FIELD), 0)
		self.assertTrue(doc.process_cost)
		self.assertEqual({row.process_cost for row in doc.receivables}, {doc.process_cost})
		self.assertTrue(any(row.cost > 0 for row in doc.receivables))
		process_cost.validate_grn_process_cost(grn)
		self.assertRaises(frappe.ValidationError, process_cost.update_process_cost, work_order, 12)

	def test_simple_cutting_unit_adds_the_compacting_lot_with_its_rate(self):
		work_order = self.add()["work_order"]
		frappe.set_user("Administrator")
		ensure_user("Simple Cutting User")
		frappe.set_user(USER)
		self.assertEqual(simple_lot_workspace.get_unit_work_orders({"lot": self.lot}), [])
		self.assertIn(self.lot, [row["name"] for row in simple_add_lot.search_addable_lots(self.lot)])

		result = simple_add_lot.create_lot_work_order(self.lot, SUPPLIER, 12)

		self.assertEqual(result["work_order"], work_order)
		self.assertEqual(frappe.db.get_value("YRP Work Order", work_order, PROCESS_COST_PENDING_FIELD), 0)
		self.assertEqual(
			[row.name for row in simple_lot_workspace.get_unit_work_orders({"lot": self.lot})], [work_order]
		)
		self.assertNotIn(self.lot, [row["name"] for row in simple_add_lot.search_addable_lots(self.lot)])

	def test_entered_quantities_must_be_positive(self):
		self.assertRaises(frappe.ValidationError, self.add, 0)


class TestCompactingRules(UnitTestCase):
	def test_pending_work_order_skips_the_process_cost_submit_check(self):
		doc = frappe._dict({PROCESS_COST_PENDING_FIELD: 1})
		self.assertEqual(EssdeeWorkOrder.get_process_cost_readiness_issues(_Pending(doc)), [])

	def test_pending_work_order_prices_like_a_draft(self):
		with patch(
			"yrp.yrp.doctype.yrp_work_order.yrp_work_order.WorkOrder.set_receivable_process_costs"
		) as base:
			EssdeeWorkOrder.set_receivable_process_costs(_Pending({PROCESS_COST_PENDING_FIELD: 1}), True)
			EssdeeWorkOrder.set_receivable_process_costs(_Pending({PROCESS_COST_PENDING_FIELD: 0}), True)
		self.assertEqual([call.kwargs["require_approved"] for call in base.call_args_list], [False, True])

	def test_returns_and_other_receipts_are_not_blocked(self):
		with patch.object(process_cost.frappe.db, "get_value", return_value=1):
			process_cost.validate_grn_process_cost(
				frappe._dict(against="YRP Work Order", against_id="WO-1", is_return=1)
			)
			process_cost.validate_grn_process_cost(frappe._dict(against="Purchase Order", against_id="PO-1"))

	def test_only_listed_roles_update_the_process_cost(self):
		for role in ("Stock User", "Simple Cutting User"):
			with patch.object(process_cost.frappe, "get_roles", return_value=[role]):
				self.assertFalse(process_cost.can_update_process_cost())
				self.assertRaises(frappe.PermissionError, process_cost.update_process_cost, "WO-1", 10)
		for role in ("Compacting User", "Cutting User", "Factory Manager"):
			with patch.object(process_cost.frappe, "get_roles", return_value=[role]):
				self.assertTrue(process_cost.can_update_process_cost())

	def test_add_lot_needs_the_compacting_role(self):
		with patch.object(process_cost.frappe, "get_roles", return_value=["Simple Cutting User"]):
			self.assertRaises(frappe.PermissionError, add_lot.search_compacting_lots)

	def test_compacting_lot_is_added_under_the_unit_it_was_sent_to(self):
		rows = [frappe._dict(name="WO-1", supplier="Unit A", process_cost_pending=1)]
		with patch.object(simple_add_lot, "get_simple_cutting_work_orders", return_value=rows):
			self.assertEqual(simple_add_lot.get_pending_work_order("LOT-1", "Unit A"), "WO-1")
			with self.assertRaisesRegex(frappe.ValidationError, "Add it under Unit A"):
				simple_add_lot.get_pending_work_order("LOT-1", "Unit B")

	def test_cutting_entry_waits_for_the_process_cost(self):
		from essdee_yrp.cutting.simple import entry

		with (
			patch.object(entry, "check_simple_user"),
			patch.object(
				entry,
				"get_simple_work_order",
				return_value=_Pending({"name": "WO-1", PROCESS_COST_PENDING_FIELD: 1}),
			),
			patch.object(entry.frappe.db, "sql") as lock,
			patch.object(entry, "as_system_user") as system_user,
		):
			with self.assertRaisesRegex(frappe.ValidationError, "Update the Process Cost of Work Order WO-1"):
				entry.create_simple_entry("LOT-1", "WO-1", "Cutter", "Red", "{}", "Piece", "[]")
		lock.assert_called_once()
		system_user.assert_not_called()

	def test_compacting_make_delivery_challan_saves_as_draft(self):
		wo = frappe._dict(name="WO-CMP-1")
		dc_rows = [{"item_variant": "Jersey-20", "set_combination": "{}"}]
		with (
			patch(
				"essdee_yrp.work_order_actions.get_delivery_challan_defaults",
				return_value={"items": dc_rows},
			),
			patch.object(
				add_lot,
				"get_single_location_options",
				return_value={"warehouse": "WH-1", "address": "ADDR-1"},
			),
			patch.object(add_lot, "group_items_for_ui", return_value=[{"items": dc_rows}]),
			patch(
				"essdee_yrp.fabric_store.documents.delivery_challan.save_delivery_challan",
				return_value={"record": {"name": "DC-DRAFT-1"}},
			) as save_dc,
		):
			name = add_lot.make_delivery_challan(wo, "Compact Unit", {("Jersey-20", "{}"): 12.5})

		self.assertEqual(name, "DC-DRAFT-1")
		self.assertEqual(save_dc.call_args.kwargs["submit"], False)
		self.assertEqual(dc_rows[0]["delivered_quantity"], 12.5)

	def test_compacting_popup_and_dc_support_optional_default_secondary_uom(self):
		from essdee_yrp.cutting.simple import secondary_uom
		from essdee_yrp.secondary_uom.rule import SecondaryUOMs

		optional_rule = SecondaryUOMs([{"uom": "Roll", "is_default": 1, "is_mandatory": 0}])
		with patch.object(secondary_uom, "get_variant_secondary_uoms", return_value=optional_rule):
			self.assertEqual(
				secondary_uom.get_secondary_rule("RGB 30s Single Jersey-24 Dia-Red"),
				{"uoms": ["Roll"], "mandatory": [], "default": "Roll", "primary": "Roll"},
			)
			self.assertIsNone(secondary_uom.get_managed_secondary_rule("RGB 30s Single Jersey-24 Dia-Red"))
			row = {"item_variant": "RGB 30s Single Jersey-24 Dia-Red"}
			entries = secondary_uom.apply_secondary_to_row(
				row, [{"uom": "Roll", "qty": 2}], "RGB 30s Single Jersey-24 Dia-Red"
			)
			self.assertEqual(entries, [{"uom": "Roll", "qty": 2.0}])
			self.assertEqual(row["secondary_uom"], "Roll")
			self.assertEqual(row["secondary_qty"], 2.0)


class _Pending(EssdeeWorkOrder):
	"""A bare Work Order stand-in holding only the Process Cost Pending flag."""

	def __init__(self, values):
		self._values = dict(values)
		self.name = self._values.get("name")

	def get(self, key, default=None):
		return self._values.get(key, default)
