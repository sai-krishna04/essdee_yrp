import frappe
from frappe.tests import UnitTestCase

from essdee_yrp.cutting.simple.config import is_simple_cutting_work_order
from essdee_yrp.cutting.simple.process_pending import (
	_parse_lot_names,
	_parse_name_list,
	build_multi_lot_process_pending_payload,
	build_process_pending_payload,
	filter_process_pending_by_suppliers,
	get_expected_lot_processes,
	summarize_work_order_progress,
)


class TestProcessPendingReport(UnitTestCase):
	def test_expected_processes_combines_ipd_and_extra_wo_processes_in_order(self):
		ipd = frappe._dict(
			fabric_processes=[frappe._dict(process_name="Dyeing")],
			ipd_processes=[frappe._dict(process_name="Printing")],
			cutting_process="Cutting",
			stiching_process="Stitching",
			packing_process="Packing",
		)
		wos = [
			frappe._dict(process_name="Cutting"),
			frappe._dict(process_name="Ironing"),
		]
		procs, garment = get_expected_lot_processes(ipd, wos)
		self.assertEqual(procs, ["Dyeing", "Printing", "Cutting", "Stitching", "Packing", "Ironing"])
		self.assertEqual(garment, {"Cutting", "Stitching", "Packing"})

	def test_build_process_pending_classifies_ongoing_pending_and_completed(self):
		wo_cut = summarize_work_order_progress(
			frappe._dict(
				name="WO-CUT",
				process_name="Cutting",
				supplier="CUT-1",
				supplier_name="Cutting Unit A",
				docstatus=1,
				open_status="Open",
				status="Fully Received",
				wo_date="2026-12-18",
				expected_delivery_date="2026-12-20",
			),
			[frappe._dict(quantity=30, delivered_quantity=0, received_qty=30)],
			[],
			[],
			[frappe._dict(name="DC-1", posting_date="2026-12-18")],
			[frappe._dict(name="GRN-1", posting_date="2026-12-19")],
			today="2026-12-22",
		)
		wo_stitch = summarize_work_order_progress(
			frappe._dict(
				name="WO-STITCH",
				process_name="Stitching",
				supplier="ST-1",
				supplier_name="Stitch Unit B",
				docstatus=1,
				open_status="Open",
				status="Partially Received",
				wo_date="2026-12-19",
				expected_delivery_date="2026-12-20",
			),
			[frappe._dict(quantity=15, delivered_quantity=15, received_qty=9)],
			[],
			[],
			[frappe._dict(name="DC-2", posting_date="2026-12-19")],
			[frappe._dict(name="GRN-2", posting_date="2026-12-21")],
			today="2026-12-22",
		)
		wo_pack = summarize_work_order_progress(
			frappe._dict(
				name="WO-PACK",
				process_name="Packing",
				supplier="PK-1",
				supplier_name="Packing Unit C",
				docstatus=1,
				open_status="Open",
				status="Not Started",
				wo_date="2026-12-21",
				expected_delivery_date="2026-12-25",
			),
			[frappe._dict(quantity=30, delivered_quantity=0, received_qty=0)],
			[],
			[],
			[],
			[],
			today="2026-12-22",
		)
		wo_cut_started = summarize_work_order_progress(
			frappe._dict(
				name="WO-CUT-2",
				process_name="Ironing",
				supplier="CUT-1",
				supplier_name="Cutting Unit A",
				docstatus=1,
				open_status="Open",
				status="Open",
				wo_date="2026-12-21",
			),
			[frappe._dict(quantity=30, delivered_quantity=0, received_qty=0)],
			[frappe._dict(qty=50, pending_quantity=20, uom="Kg")],
			[],
			[frappe._dict(name="DC-3", posting_date="2026-12-21")],
			[],
			today="2026-12-22",
		)
		self.assertEqual(wo_pack["stage"], "Pending")
		self.assertEqual(wo_cut_started["stage"], "Ongoing")

		payload = build_process_pending_payload(
			{"name": "LOT-100", "item": "Round Neck Tee", "order_qty": 30, "status": "Open"},
			["Cutting", "Stitching", "Packing", "Finishing"],
			{"Cutting", "Stitching", "Packing"},
			[wo_cut, wo_stitch, wo_pack],
		)

		self.assertEqual(payload["summary"]["completed_processes"], 1)
		self.assertEqual(payload["summary"]["ongoing_processes"], 1)
		self.assertEqual(payload["summary"]["pending_processes"], 1)
		self.assertEqual([row["process_name"] for row in payload["processes"]], ["Cutting", "Stitching", "Packing"])

		by_proc = {row["process_name"]: row for row in payload["processes"]}
		self.assertEqual((by_proc["Cutting"]["stage"], by_proc["Cutting"]["progress_pct"]), ("Completed", 100.0))
		self.assertEqual(
			(
				by_proc["Stitching"]["stage"],
				by_proc["Stitching"]["assigned_qty"],
				by_proc["Stitching"]["unassigned_qty"],
				by_proc["Stitching"]["received_qty"],
				by_proc["Stitching"]["pending_qty"],
				by_proc["Stitching"]["progress_pct"],
				by_proc["Stitching"]["overdue_days"],
			),
			("Ongoing", 15.0, 0.0, 9.0, 6.0, 60.0, 2),
		)
		self.assertEqual(by_proc["Packing"]["stage"], "Pending")
		# Processes without Work Orders (Finishing) and synthetic unassigned rows are omitted
		self.assertNotIn("Finishing", by_proc)
		self.assertEqual([row["work_order"] for row in payload["rows"]], ["WO-CUT", "WO-STITCH", "WO-PACK"])
		self.assertTrue(all(row["lot"] == "LOT-100" for row in payload["processes"]))
		self.assertTrue(all(row["lot"] == "LOT-100" for row in payload["rows"]))

	def test_parse_lot_names_and_multi_lot_aggregation(self):
		self.assertEqual(_parse_lot_names(lot="LOT-1"), ["LOT-1"])
		self.assertEqual(_parse_lot_names(lots='["LOT-1", "LOT-2", "LOT-1"]'), ["LOT-1", "LOT-2"])
		self.assertEqual(_parse_lot_names(lot="LOT-1, LOT-2"), ["LOT-1", "LOT-2"])
		self.assertEqual(_parse_lot_names(lots=["LOT-A", "LOT-B"]), ["LOT-A", "LOT-B"])

		lot_a = build_process_pending_payload(
			{"name": "LOT-A", "item": "Tee A", "order_qty": 20, "status": "Open"},
			["Cutting", "Stitching"],
			{"Cutting", "Stitching"},
			[],
		)
		lot_b = build_process_pending_payload(
			{"name": "LOT-B", "item": "Tee B", "order_qty": 30, "status": "Open"},
			["Cutting"],
			{"Cutting"},
			[
				summarize_work_order_progress(
					frappe._dict(
						name="WO-B",
						process_name="Cutting",
						supplier="CUT-1",
						supplier_name="Cutting Unit A",
						docstatus=1,
						open_status="Open",
						status="Fully Received",
					),
					[frappe._dict(quantity=30, delivered_quantity=0, received_qty=30)],
					[],
					[],
					[],
					[],
					today="2026-12-23",
				)
			],
		)
		combined = build_multi_lot_process_pending_payload([lot_a, lot_b])
		self.assertEqual(combined["summary"]["lot_count"], 2)
		self.assertEqual(combined["summary"]["total_order_qty"], 50.0)
		self.assertEqual(combined["summary"]["total_processes"], 1)
		self.assertEqual(combined["summary"]["pending_processes"], 0)
		self.assertEqual(combined["summary"]["completed_processes"], 1)
		self.assertEqual(combined["summary"]["overall_progress_pct"], 100.0)
		self.assertEqual(len(combined["lots"]), 2)
		self.assertEqual([p["lot"] for p in combined["processes"]], ["LOT-B"])

		filtered = filter_process_pending_by_suppliers(combined, ["CUT-1"])
		self.assertEqual(_parse_name_list('["CUT-1", "CUT-2"]'), ["CUT-1", "CUT-2"])
		self.assertEqual(filtered["summary"]["lot_count"], 1)
		self.assertEqual(filtered["summary"]["total_processes"], 1)
		self.assertEqual(filtered["summary"]["completed_processes"], 1)
		self.assertEqual(filtered["lot"]["name"], "LOT-B")
		self.assertEqual([r["work_order"] for r in filtered["rows"]], ["WO-B"])

	def test_is_simple_cutting_work_order_filters_only_simple_cutting_work_orders(self):
		simple_users = {"cuttuser@gmail.com", "compactuser@gmail.com"}
		self.assertTrue(
			is_simple_cutting_work_order(
				frappe._dict(owner="Administrator", sd_is_simple_cutting=1), simple_users
			)
		)
		self.assertTrue(
			is_simple_cutting_work_order(
				frappe._dict(owner="Administrator", sd_process_cost_pending=1), simple_users
			)
		)
		self.assertTrue(
			is_simple_cutting_work_order(
				frappe._dict(owner="cuttuser@gmail.com", sd_is_simple_cutting=0), simple_users
			)
		)
		self.assertTrue(
			is_simple_cutting_work_order(
				frappe._dict(owner="compactuser@gmail.com", sd_is_simple_cutting=0), simple_users
			)
		)
		self.assertFalse(
			is_simple_cutting_work_order(
				frappe._dict(owner="Administrator", sd_is_simple_cutting=0, sd_process_cost_pending=0),
				simple_users,
			)
		)
		self.assertFalse(
			is_simple_cutting_work_order(
				frappe._dict(owner="planner@example.com", sd_is_simple_cutting=0, sd_process_cost_pending=0),
				simple_users,
			)
		)
