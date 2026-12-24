# Copyright (c) 2023, Essdee and contributors
# For license information, please see license.txt

import frappe
from frappe.query_builder.functions import Coalesce, NullIf
from pypika import Case, Order


def execute(filters=None):
	filters = frappe._dict(filters or {})
	columns, data = [], []
	validate_filters(filters)
	columns = get_columns()
	data = get_data(filters)
	return columns, data


def validate_filters(filters):
	if filters.get("date_based_on"):
		if filters.get("from_date") and filters.get("to_date"):
			if filters.get("from_date") > filters.get("to_date"):
				frappe.throw("From Date cannot be greater than To Date")


def get_columns():
	columns = [
		{
			"fieldname": "name",
			"label": "PO Number",
			"fieldtype": "Link",
			"options": "Purchase Order",
			"width": 115,
		},
		{"fieldname": "po_date", "label": "PO Date", "fieldtype": "Date", "width": 100},
		# {
		#     "fieldname": "supplier",
		#     "label": "Supplier",
		#     "fieldtype": "Link",
		#     "options": "Supplier",
		#     "width": 100
		# },
		{"fieldname": "supplier_name", "label": "Supplier Name", "fieldtype": "Data", "width": 200},
		{"fieldname": "item", "label": "Item", "fieldtype": "Link", "options": "Item", "width": 150},
		{
			"fieldname": "item_variant",
			"label": "Item Variant",
			"fieldtype": "Link",
			"options": "Item",
			"width": 150,
		},
		{"fieldname": "qty", "label": "Qty", "fieldtype": "Float", "width": 100},
		{"fieldname": "delivered_qty", "label": "Delivered Qty", "fieldtype": "Float", "width": 100},
		{"fieldname": "cancelled_qty", "label": "Cancelled Qty", "fieldtype": "Float", "width": 100},
		{"fieldname": "pending_qty", "label": "Pending Qty", "fieldtype": "Float", "width": 100},
		{"fieldname": "uom", "label": "UOM", "fieldtype": "Link", "options": "UOM", "width": 100},
		{"fieldname": "delivery_date", "label": "Delivery Date", "fieldtype": "Date", "width": 100},
		# {
		#     "fieldname": "delivery_location",
		#     "label": "Delivery Location",
		#     "fieldtype": "Link",
		#     "options": "Supplier",
		#     "width": 100
		# },
		{
			"fieldname": "delivery_location_name",
			"label": "Delivery Location Name",
			"fieldtype": "Data",
			"width": 200,
		},
		{"fieldname": "rate", "label": "Rate", "fieldtype": "Float", "width": 100},
		{"fieldname": "tax", "label": "Tax", "fieldtype": "Data", "width": 100},
		{"fieldname": "discount_percentage", "label": "Discount %", "fieldtype": "Float", "width": 100},
		{"fieldname": "lot", "label": "Lot", "fieldtype": "Link", "options": "SD YRP Lot", "width": 100},
		{"fieldname": "ppo", "label": "PPO", "fieldtype": "Data", "width": 250},
		{"fieldname": "status", "label": "Status", "fieldtype": "Data", "width": 200},
		{"fieldname": "modified", "label": "Modified", "fieldtype": "Date", "width": 100},
		{
			"fieldname": "modified_by",
			"label": "Modified By",
			"fieldtype": "Link",
			"options": "User",
			"width": 100,
		},
		{"fieldname": "creation", "label": "Creation", "fieldtype": "Date", "width": 100},
		{"fieldname": "item_comments", "label": "Item Comments", "fieldtype": "Data", "width": 100},
		{"fieldname": "po_comments", "label": "PO Comments", "fieldtype": "Data", "width": 100},
	]
	return columns


def get_data(filters):
	po_item = frappe.qb.DocType("Purchase Order Item")
	po = frappe.qb.DocType("Purchase Order")
	supplier = frappe.qb.DocType("Supplier")
	item_variant = frappe.qb.DocType("Item")
	# Migration preserves fulfillment separately: Ordered and Partially Received
	# both have ERP status To Receive. Use the preserved state for MRP labels.
	fulfillment_status = (
		Case()
		.when(po.is_yrp_managed == 1, Coalesce(NullIf(po.yrp_fulfillment_status, ""), po.status))
		.else_(po.status)
	)
	legacy_status = (
		Case()
		.when(po.status == "Pending Approval", "Pending Approval")
		.when(fulfillment_status == "Received", "Delivered")
		.when(fulfillment_status == "Partially Received", "Partially Delivered")
		.when(fulfillment_status == "To Receive", "Ordered")
		.when(fulfillment_status == "Completed", "Delivered")
		.else_(fulfillment_status)
	)

	query = (
		frappe.qb.from_(po_item)
		.left_join(po)
		.on(po_item.parent == po.name)
		.left_join(supplier)
		.on(po_item.delivery_location == supplier.name)
		.left_join(item_variant)
		.on(po_item.item_code == item_variant.name)
		.select(
			po_item.item_code.as_("item_variant"),
			Coalesce(item_variant.variant_of, item_variant.name).as_("item"),
			po_item.qty,
			po_item.pending_quantity.as_("pending_qty"),
			po_item.cancelled_quantity.as_("cancelled_qty"),
			(po_item.qty - po_item.pending_quantity - po_item.cancelled_quantity).as_("delivered_qty"),
			po_item.uom,
			po_item.rate,
			po_item.tax,
			po_item.discount_percentage,
			po_item.delivery_location,
			supplier.supplier_name.as_("delivery_location_name"),
			po_item.schedule_date.as_("delivery_date"),
			po_item.lot,
			po_item.comments.as_("item_comments"),
			po.name,
			po.creation,
			po.modified,
			po.modified_by,
			po.supplier,
			po.supplier_name,
			po.transaction_date.as_("po_date"),
			po.comments.as_("po_comments"),
			legacy_status.as_("status"),
		)
	)
	if filters.get("docstatus"):
		query = query.where(po.docstatus == filters.get("docstatus"))
	if filters.get("item_variant"):
		query = query.where(po_item.item_code == filters.get("item_variant"))
	if filters.get("item"):
		query = query.where(
			(item_variant.variant_of == filters.get("item"))
			| ((item_variant.variant_of.isnull()) & (item_variant.name == filters.get("item")))
		)
	if filters.get("supplier"):
		query = query.where(po.supplier == filters.get("supplier"))
	if filters.get("delivery_location"):
		query = query.where(po_item.delivery_location == filters.get("delivery_location"))
	if filters.get("purchase_order"):
		query = query.where(po.name == filters.get("purchase_order"))
	if filters.get("lot"):
		query = query.where(po_item.lot == filters.get("lot"))
	if filters.get("status"):
		query = query.where(legacy_status == filters.get("status"))
	if filters.get("open_status"):
		open_status = "Close" if filters.get("open_status") == "Closed" else filters.get("open_status")
		query = query.where(po.open_status == open_status)
	if filters.get("date_based_on"):
		if filters.get("date_based_on") == "Posting Date":
			if filters.get("from_date"):
				query = query.where(po.transaction_date >= filters.get("from_date"))
			if filters.get("to_date"):
				query = query.where(po.transaction_date <= filters.get("to_date"))
		elif filters.get("date_based_on") == "Delivery Date":
			if filters.get("from_date"):
				query = query.where(po_item.schedule_date >= filters.get("from_date"))
			if filters.get("to_date"):
				query = query.where(po_item.schedule_date <= filters.get("to_date"))

	query = query.orderby(po.modified, order=Order.desc)
	# User decision (2026-10-20): display the stored ERP UOM.
	data = query.run(as_dict=True)
	ppo_by_po = get_ppo_by_purchase_order({row.name for row in data})
	for row in data:
		row.ppo = ppo_by_po.get(row.name)
	return data


def get_ppo_by_purchase_order(purchase_orders):
	"""PO header Production Orders as "PPO - Item Name", in table order."""
	if not purchase_orders:
		return {}
	ppo = frappe.qb.DocType("SD YRP Purchase Order Production Order")
	rows = (
		frappe.qb.from_(ppo)
		.select(ppo.parent, ppo.production_order, ppo.item_name)
		.where(
			(ppo.parenttype == "Purchase Order")
			& (ppo.parentfield == "production_orders")
			& ppo.parent.isin(list(purchase_orders))
		)
		.orderby(ppo.parent)
		.orderby(ppo.idx)
		.run(as_dict=True)
	)
	ppo_by_po = {}
	for row in rows:
		label = " - ".join(filter(None, (row.production_order, row.item_name)))
		ppo_by_po.setdefault(row.parent, []).append(label)
	return {parent: ", ".join(labels) for parent, labels in ppo_by_po.items()}
