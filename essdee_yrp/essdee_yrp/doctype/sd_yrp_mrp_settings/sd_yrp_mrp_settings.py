# Copyright (c) 2026, Essdee and contributors
# For license information, please see license.txt

from frappe.model.document import Document

from essdee_yrp.sewing.config import validate_sewing_input_orders
from essdee_yrp.supplier_preference import validate_supplier_preferences


class SDYRPMRPSettings(Document):
	def validate(self):
		validate_sewing_input_orders(self.sewing_plan_input_orders)
		validate_supplier_preferences(self.get("supplier_preference"))


MRPSettings = SDYRPMRPSettings
