# Copyright (c) 2026, Essdee and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document


class SDYRPCutter(Document):
	def validate(self):
		self.sync_employee_details()

	def sync_employee_details(self):
		if not self.get("employee"):
			self.employee_name = None
			self.branch = None
			self.department = None
			self.designation = None
			return
		emp = frappe.db.get_value(
			"Employee",
			self.employee,
			["employee_name", "branch", "department", "designation"],
			as_dict=True,
		)
		if not emp:
			return
		self.employee_name = emp.employee_name
		self.branch = emp.branch
		self.department = emp.department
		self.designation = emp.designation


Cutter = SDYRPCutter
