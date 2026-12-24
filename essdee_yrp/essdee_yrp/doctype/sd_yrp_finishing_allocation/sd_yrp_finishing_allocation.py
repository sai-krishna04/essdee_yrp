# Copyright (c) 2026, Essdee and contributors
# For license information, please see license.txt

from frappe.model.document import Document

from essdee_yrp.finishing_allocation.allocation import apply_schedule, validate_rows


class SDYRPFinishingAllocation(Document):
	"""One finishing unit's ordered lots; row order is the priority and every date is computed on save; End and Rev Dispatch come from the T&A."""

	def validate(self):
		validate_rows(self)
		apply_schedule(self)
