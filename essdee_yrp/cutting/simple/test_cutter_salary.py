from io import BytesIO

import openpyxl
from frappe.tests import UnitTestCase

from essdee_yrp.cutting.simple.cutter_salary import (
	_parse_multi_values,
	build_cutter_salary_report,
	build_cutter_salary_workbook,
	compute_entry_salary,
)


class TestCutterSalaryReport(UnitTestCase):
	def test_parse_multi_values_supports_single_list_json_and_csv(self):
		self.assertEqual(_parse_multi_values(None), set())
		self.assertEqual(_parse_multi_values("EMP-001"), {"EMP-001"})
		self.assertEqual(_parse_multi_values(["EMP-001", "EMP-002"]), {"EMP-001", "EMP-002"})
		self.assertEqual(_parse_multi_values('["EMP-001", "EMP-002"]'), {"EMP-001", "EMP-002"})
		self.assertEqual(_parse_multi_values("EMP-001, EMP-002"), {"EMP-001", "EMP-002"})
	def test_compute_entry_salary_prefers_grn_total_and_pc_rate(self):
		qty, rate, salary = compute_entry_salary(
			cut_qty=6.0, panel_qty=12.0, grn_total=9.0, process_cost_rate=1.5
		)
		self.assertEqual((qty, rate, salary), (6.0, 1.5, 9.0))

		# Fallback to cut_qty * process_cost_rate when GRN total is 0
		qty2, rate2, salary2 = compute_entry_salary(
			cut_qty=10.0, panel_qty=20.0, grn_total=0.0, process_cost_rate=2.5
		)
		self.assertEqual((qty2, rate2, salary2), (10.0, 2.5, 25.0))

	def test_build_report_groups_per_employee_and_exports_multi_sheet_excel(self):
		entries = [
			{
				"entry_date": "2026-12-20",
				"laysheet": "CLS-1",
				"lot": "LOT-1",
				"item": "Round Neck Tee",
				"colour": "White",
				"sizes": {"Small": 10.0, "Medium": 10.0},
				"size_order": ["Small", "Medium", "Large"],
				"supplier": "SUP-1",
				"supplier_name": "Chengapalli Unit",
				"work_order": "WO-1",
				"grn": "GRN-1",
				"cutter": "Ravi Cutter",
				"employee": "EMP-001",
				"employee_name": "Ravi",
				"branch": "Chengappali",
				"department": "Cutting - EKMPL",
				"designation": "Cutter",
				"cut_qty": 20.0,
				"panel_qty": 40.0,
				"rate": 1.5,
				"salary": 30.0,
			},
			{
				"entry_date": "2026-12-21",
				"laysheet": "CLS-2",
				"lot": "LOT-2",
				"item": "Round Neck Tee",
				"colour": "Black",
				"sizes": {"Large": 10.0},
				"size_order": ["Small", "Medium", "Large"],
				"supplier": "SUP-1",
				"supplier_name": "Chengapalli Unit",
				"work_order": "WO-2",
				"grn": "GRN-2",
				"cutter": "Ravi Cutter",
				"employee": "EMP-001",
				"employee_name": "Ravi",
				"branch": "Chengappali",
				"department": "Cutting - EKMPL",
				"designation": "Cutter",
				"cut_qty": 10.0,
				"panel_qty": 20.0,
				"rate": 2.0,
				"salary": 20.0,
			},
			{
				"entry_date": "2026-12-21",
				"laysheet": "CLS-3",
				"lot": "LOT-2",
				"item": "Round Neck Tee",
				"colour": "Grey",
				"sizes": {"Medium": 15.0},
				"size_order": ["Small", "Medium", "Large"],
				"supplier": "SUP-1",
				"supplier_name": "Chengapalli Unit",
				"work_order": "WO-2",
				"grn": "GRN-3",
				"cutter": "Kumar Cutter",
				"employee": "EMP-002",
				"employee_name": "Kumar",
				"branch": "Chengappali",
				"department": "Cutting - EKMPL",
				"designation": "Cutter",
				"cut_qty": 15.0,
				"panel_qty": 30.0,
				"rate": 2.0,
				"salary": 30.0,
			},
		]
		report = build_cutter_salary_report(entries, from_date="2026-12-01", to_date="2026-12-22")
		self.assertEqual(report["summary"]["employee_count"], 2)
		self.assertEqual(report["summary"]["entry_count"], 3)
		self.assertEqual(report["summary"]["total_cut_qty"], 45.0)
		self.assertEqual(report["summary"]["total_salary"], 80.0)

		by_emp = {row["employee"]: row for row in report["employees"]}
		self.assertEqual((by_emp["EMP-001"]["total_cut_qty"], by_emp["EMP-001"]["total_salary"]), (30.0, 50.0))
		self.assertEqual((by_emp["EMP-002"]["total_cut_qty"], by_emp["EMP-002"]["total_salary"]), (15.0, 30.0))
		self.assertEqual(
			[(r["item"], r["rate"], r["cut_qty"], r["total_amount"]) for r in by_emp["EMP-001"]["items"]],
			[("Round Neck Tee", 1.5, 20.0, 30.0), ("Round Neck Tee", 2.0, 10.0, 20.0)],
		)

		xlsx_bytes = build_cutter_salary_workbook(report)
		wb = openpyxl.load_workbook(BytesIO(xlsx_bytes), data_only=False)
		self.assertEqual(wb.sheetnames[0], "RATE")
		self.assertEqual(wb["RATE"]["A1"].value, "HAND CUTTING RATE")
		self.assertEqual(len(wb.sheetnames), 3)  # RATE + KUMAR CUTTER + RAVI CUTTER
		ravi_sheet = wb["RAVI CUTTER"]
		self.assertEqual(ravi_sheet["A1"].value, "01/12/2026  -  22/12/2026")
		headers = [ravi_sheet.cell(2, c).value for c in range(1, 11)]
		self.assertEqual(headers, ["DATE", "STYLE", "COLOUR", "Small", "Medium", "Large", "TOTAL", "DUZON/PCS", "RATE", "VALUE"])
		self.assertEqual(ravi_sheet["B3"].value, "ROUND NECK TEE")
		self.assertEqual(ravi_sheet["C3"].value, "WHITE")
		self.assertEqual(ravi_sheet["G3"].value, "=SUM(D3:F3)")
		self.assertEqual(ravi_sheet["H3"].value, "=G3")
		self.assertEqual(ravi_sheet["I3"].value, 1.5)
		self.assertEqual(ravi_sheet["J3"].value, "=H3*I3")
		self.assertEqual(ravi_sheet["A5"].value, "RAVI CUTTER")
		self.assertEqual(ravi_sheet["J5"].value, "=SUM(J3:J4)")
