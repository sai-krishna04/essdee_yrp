from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase
from yrp.stock.secondary_uom import get_stored_secondary_quantities, set_secondary_quantities

from essdee_yrp.garment_work_order import _aggregate_rows, _packing_rows
from essdee_yrp.identical_receivables import (
	get_identical_receivable_groups,
	has_repeated_receivable_variants,
	merge_identical_receivable_rows,
	split_identical_receivable_rows,
)

RECEIVABLES = "YRP Work Order Receivables"


def _receivable(name, size, pending, qty=None, cost=20):
	return frappe._dict(
		name=name,
		item_variant=f"BOX-{size}",
		lot="LOT-1",
		received_type="Accepted",
		uom="Box",
		set_combination="{}",
		cost=cost,
		qty=pending if qty is None else qty,
		pending_quantity=pending,
		table_index=0,
		row_index="matrix-0000",
	)


def _work_order(*pending_blocks, sizes=("75", "80")):
	"""One block of sizes per garment colour, like a colourless packed item."""
	receivables = [
		_receivable(f"R{block}-{size}", size, pending[index])
		for block, pending in enumerate(pending_blocks, 1)
		for index, size in enumerate(sizes)
	]
	return frappe._dict(name="WO-BOX", receivables=receivables, deliverables=[])


def _pending_row(receivable, quantity=0, received_type="Accepted"):
	return frappe._dict(
		item_variant=receivable.item_variant,
		received_type=received_type,
		quantity=quantity,
		pending_quantity=receivable.pending_quantity,
		max_receivable_quantity=receivable.pending_quantity,
		ref_doctype=RECEIVABLES,
		ref_docname=receivable.name,
		row_index="cutting-0000",
		set_combination="{}",
	)


class FakeGoodsReceivedNote(frappe._dict):
	def set(self, fieldname, value):
		self[fieldname] = [frappe._dict(row) for row in value]


def _split(work_order, items, excess_pct=0):
	grn = FakeGoodsReceivedNote(against="YRP Work Order", against_id=work_order.name, items=items)
	with (
		patch("essdee_yrp.identical_receivables.is_merged_receivable_grn", return_value=True),
		patch("essdee_yrp.identical_receivables.frappe.get_doc", return_value=work_order),
		patch("essdee_yrp.identical_receivables._wo_excess_percentage", return_value=excess_pct),
	):
		split_identical_receivable_rows(grn)
	return [(row.ref_docname, row.get("received_type"), row.quantity) for row in grn["items"]]


class TestIdenticalReceivableGroups(UnitTestCase):
	def test_groups_only_identical_rows(self):
		work_order = _work_order((4, 21), (4, 21))
		work_order.receivables.append(_receivable("R3-75", "75", 4, cost=25))

		groups = get_identical_receivable_groups(work_order)

		self.assertEqual([row.name for row in groups["R1-75"]], ["R1-75", "R2-75"])
		self.assertEqual([row.name for row in groups["R2-80"]], ["R1-80", "R2-80"])
		self.assertNotIn("R3-75", groups)

	def test_merge_shows_one_row_with_summed_available(self):
		work_order = _work_order(*[(4, 21)] * 5)
		rows = [_pending_row(receivable) for receivable in work_order.receivables]

		merged = merge_identical_receivable_rows(rows, work_order)

		self.assertEqual(
			[(row.ref_docname, row.pending_quantity, row.max_receivable_quantity) for row in merged],
			[("R1-75", 20, 20), ("R1-80", 105, 105)],
		)
		# The editor values a row by its amount when one is present.
		self.assertNotIn("amount", merged[0])

	def test_merge_keeps_received_types_apart_and_the_uncapped_sentinel(self):
		work_order = _work_order((4,), (4,), sizes=("75",))
		first, second = work_order.receivables
		rows = [
			_pending_row(first, 3),
			_pending_row(first, 1, "Rejected"),
			_pending_row(second, 4),
			frappe._dict(_pending_row(second, 0, "Rejected"), max_receivable_quantity=-1),
		]

		merged = merge_identical_receivable_rows(rows, work_order)

		self.assertEqual(
			[(row.received_type, row.quantity, row.max_receivable_quantity) for row in merged],
			[("Accepted", 7, 8), ("Rejected", 1, -1)],
		)

	def test_merge_adds_every_secondary_uom(self):
		work_order = _work_order((4,), (4,), sizes=("75",))
		first, second = (_pending_row(receivable, 4) for receivable in work_order.receivables)
		set_secondary_quantities(first, [{"uom": "Roll", "qty": 2}, {"uom": "Bag", "qty": 1}])
		set_secondary_quantities(second, [{"uom": "Roll", "qty": 3}, {"uom": "Bag", "qty": 5}])

		(merged,) = merge_identical_receivable_rows([first, second], work_order)

		self.assertEqual(
			get_stored_secondary_quantities(merged), [{"uom": "Roll", "qty": 5}, {"uom": "Bag", "qty": 6}]
		)
		self.assertEqual((merged.secondary_uom, merged.secondary_qty), ("Roll", 5))

	def test_only_rows_sharing_an_item_on_two_receivables_can_merge(self):
		work_order = _work_order((4, 21), (4, 21))
		rows = [_pending_row(receivable) for receivable in work_order.receivables]

		self.assertTrue(has_repeated_receivable_variants(rows))
		self.assertFalse(has_repeated_receivable_variants(rows[:2]))
		self.assertFalse(
			has_repeated_receivable_variants(
				[rows[0], _pending_row(work_order.receivables[0], 1, "Rejected")]
			)
		)

	def test_rows_without_identical_receivables_are_returned_unchanged(self):
		work_order = _work_order((4, 21))
		rows = [_pending_row(receivable) for receivable in work_order.receivables]

		self.assertIs(merge_identical_receivable_rows(rows, work_order), rows)


class TestIdenticalReceivableSplit(UnitTestCase):
	def test_merged_quantity_fills_each_block_pending_in_order(self):
		work_order = _work_order(*[(4, 21)] * 5)
		first_75, first_80 = work_order.receivables[:2]

		split = _split(work_order, [_pending_row(first_75, 20), _pending_row(first_80, 30)])

		self.assertEqual(
			split,
			[
				*[(f"R{block}-75", "Accepted", 4) for block in range(1, 6)],
				("R1-80", "Accepted", 21),
				("R2-80", "Accepted", 9),
			],
		)

	def test_fully_received_blocks_are_skipped(self):
		work_order = _work_order((4,), (0,), (4,), sizes=("75",))

		split = _split(work_order, [_pending_row(work_order.receivables[0], 6)])

		self.assertEqual(split, [("R1-75", "Accepted", 4), ("R3-75", "Accepted", 2)])

	def test_received_types_share_the_pending_quantity(self):
		work_order = _work_order(*[(4,)] * 5, sizes=("75",))
		leader = work_order.receivables[0]

		split = _split(work_order, [_pending_row(leader, 18), _pending_row(leader, 2, "Rejected")])

		self.assertEqual(
			split,
			[
				*[(f"R{block}-75", "Accepted", 4) for block in range(1, 5)],
				("R5-75", "Accepted", 2),
				("R5-75", "Rejected", 2),
			],
		)

	def test_excess_uses_each_allowance_then_lands_on_the_last_block(self):
		work_order = _work_order((10,), (10,), sizes=("75",))
		leader = work_order.receivables[0]

		within = _split(work_order, [_pending_row(leader, 21)], excess_pct=10)
		beyond = _split(work_order, [_pending_row(leader, 30)], excess_pct=10)

		self.assertEqual(within, [("R1-75", "Accepted", 11), ("R2-75", "Accepted", 10)])
		self.assertEqual(beyond, [("R1-75", "Accepted", 11), ("R2-75", "Accepted", 19)])

	def test_split_rows_are_kept_when_already_allocated(self):
		work_order = _work_order((4,), (4,), sizes=("75",))
		rows = [_pending_row(receivable, 4) for receivable in work_order.receivables]
		grn = FakeGoodsReceivedNote(against="YRP Work Order", against_id="WO-BOX", items=rows)
		with (
			patch("essdee_yrp.identical_receivables.is_merged_receivable_grn", return_value=True),
			patch("essdee_yrp.identical_receivables.frappe.get_doc", return_value=work_order),
			patch("essdee_yrp.identical_receivables._wo_excess_percentage", return_value=0),
		):
			split_identical_receivable_rows(grn)

		self.assertEqual([row.ref_docname for row in grn["items"]], ["R1-75", "R2-75"])
		self.assertEqual([row.quantity for row in grn["items"]], [4, 4])

	def test_secondary_quantity_and_comments_follow_the_split(self):
		work_order = _work_order((4,), (4,), sizes=("75",))
		row = frappe._dict(_pending_row(work_order.receivables[0], 8), secondary_qty=16, comments="Late")

		grn = FakeGoodsReceivedNote(against="YRP Work Order", against_id="WO-BOX", items=[row])
		with (
			patch("essdee_yrp.identical_receivables.is_merged_receivable_grn", return_value=True),
			patch("essdee_yrp.identical_receivables.frappe.get_doc", return_value=work_order),
			patch("essdee_yrp.identical_receivables._wo_excess_percentage", return_value=0),
		):
			split_identical_receivable_rows(grn)

		self.assertEqual([item.secondary_qty for item in grn["items"]], [8, 8])
		self.assertEqual([item.comments for item in grn["items"]], ["Late", ""])

	def test_every_secondary_uom_is_shared_by_quantity_on_split(self):
		work_order = _work_order((4,), (4,), sizes=("75",))
		row = _pending_row(work_order.receivables[0], 8)
		set_secondary_quantities(row, [{"uom": "Roll", "qty": 4}, {"uom": "Bag", "qty": 10}])

		grn = FakeGoodsReceivedNote(against="YRP Work Order", against_id="WO-BOX", items=[row])
		with (
			patch("essdee_yrp.identical_receivables.is_merged_receivable_grn", return_value=True),
			patch("essdee_yrp.identical_receivables.frappe.get_doc", return_value=work_order),
			patch("essdee_yrp.identical_receivables._wo_excess_percentage", return_value=0),
		):
			split_identical_receivable_rows(grn)

		self.assertEqual(
			[get_stored_secondary_quantities(item) for item in grn["items"]],
			[[{"uom": "Roll", "qty": 2}, {"uom": "Bag", "qty": 5}]] * 2,
		)
		self.assertEqual([item.secondary_qty for item in grn["items"]], [2, 2])


class TestPackedReceivablesAtSource(UnitTestCase):
	def test_every_colour_of_a_size_becomes_one_packed_receivable(self):
		ipd = frappe._dict(
			name="TEST-IPD",
			item="BOX",
			based_on_other_attribute_mapping=1,
			packing_mode="Size Wise Packing",
			primary_item_attribute="Size",
			pack_out_stage="Packed",
			dependent_attribute_mapping=None,
			is_set_item=0,
			stiching_item_details=[],
		)
		demands = [
			{
				"attrs": {"Size": "75", "Colour": colour},
				"qty": 10,
				"item_variant": f"GARMENT-{colour}-75",
				"set_combination": f'{{"major_colour":"{colour}"}}',
				"table_index": 0,
				"row_index": row_index,
			}
			for row_index, colour in enumerate(("Navy", "Maroon"))
		]
		with (
			patch("essdee_yrp.garment_work_order.build_variant_attributes", return_value={"Size": "75"}),
			patch("essdee_yrp.garment_work_order.get_or_create_variant", return_value="BOX-75"),
		):
			rows = _aggregate_rows(_packing_rows(ipd, frappe._dict(name="LOT-1"), demands))

		self.assertEqual([(row["item_variant"], row["qty"]) for row in rows], [("BOX-75", 20)])
