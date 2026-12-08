# Copyright (c) 2026, Essdee and contributors
# For license information, please see license.txt

from frappe.model.document import Document
from yrp.stock.secondary_uom import SecondaryQuantitiesRow


class SDYRPItemConversionDetail(SecondaryQuantitiesRow, Document):
	pass


ItemConversionDetail = SDYRPItemConversionDetail
