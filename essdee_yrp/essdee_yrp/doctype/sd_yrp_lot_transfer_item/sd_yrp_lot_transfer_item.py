# Copyright (c) 2026, Essdee and contributors
# For license information, please see license.txt

from frappe.model.document import Document
from yrp.stock.secondary_uom import SecondaryQuantitiesRow


class SDYRPLotTransferItem(SecondaryQuantitiesRow, Document):
	pass


LotTransferItem = SDYRPLotTransferItem
