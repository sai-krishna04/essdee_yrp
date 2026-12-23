import frappe
from frappe.tests import UnitTestCase

from essdee_yrp.cutting.simple.process_pending import (
	build_process_pending_payload,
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
		payload = build_process_pending_payload(
			{"name": "LOT-100", "item": "Round Neck Tee", "order_qty": 30, "status": "Open"},
			["Cutting", "Stitching", "Packing"],
			{"Cutting", "Stitching", "Packing"},
			[wo_cut, wo_stitch],
		)

		self.assertEqual(payload["summary"]["completed_processes"], 1)
		self.assertEqual(payload["summary"]["ongoing_processes"], 1)
		self.assertEqual(payload["summary"]["pending_processes"], 1)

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
			("Ongoing", 15.0, 15.0, 9.0, 21.0, 30.0, 2),
		)
		self.assertEqual(
			(
				by_proc["Packing"]["stage"],
				by_proc["Packing"]["supplier_display"],
				by_proc["Packing"]["pending_qty"],
				by_proc["Packing"]["progress_pct"],
			),
			("Pending", "Not Assigned", 30.0, 0.0),
		)
		# Detail rows include WO-CUT, WO-STITCH, Stitch unassigned remainder, and Packing not-started row
		self.assertEqual(len(payload["rows"]), 4)
