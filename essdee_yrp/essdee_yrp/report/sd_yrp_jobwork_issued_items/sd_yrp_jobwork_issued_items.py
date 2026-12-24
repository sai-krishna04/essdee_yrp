# Copyright (c) 2026, Essdee and contributors
# For license information, please see license.txt

import frappe
from frappe import _


def execute(filters=None):
	filters = frappe._dict(filters or {})
	validate_filters(filters)
	columns = get_columns()
	data = get_data(filters)
	return columns, data


def validate_filters(filters):
	if filters.get("from_date") and filters.get("to_date") and filters.from_date > filters.to_date:
		frappe.throw(_("From Date cannot be greater than To Date"))


def get_columns():
	return [
		{"fieldname": "source_doctype", "fieldtype": "Data", "label": "Source Type", "width": 130},
		{
			"fieldname": "source_name",
			"fieldtype": "Dynamic Link",
			"options": "source_doctype",
			"label": "Source ID",
			"width": 170,
		},
		{"fieldname": "against", "fieldtype": "Data", "label": "Against", "width": 130},
		{
			"fieldname": "against_id",
			"fieldtype": "Dynamic Link",
			"options": "against",
			"label": "Against ID",
			"width": 170,
		},
		{"fieldname": "from_location_doctype", "fieldtype": "Data", "label": "From Type", "width": 110},
		{
			"fieldname": "from_location",
			"fieldtype": "Dynamic Link",
			"options": "from_location_doctype",
			"label": "From Location",
			"width": 130,
		},
		{
			"fieldname": "from_supplier",
			"fieldtype": "Link",
			"options": "Supplier",
			"label": "From Supplier",
			"width": 130,
		},
		{"fieldname": "from_location_name", "fieldtype": "Data", "label": "From Location Name", "width": 200},
		{
			"fieldname": "supplier",
			"fieldtype": "Link",
			"options": "Supplier",
			"label": "Supplier",
			"width": 130,
		},
		{"fieldname": "supplier_name", "fieldtype": "Data", "label": "Supplier Name", "width": 200},
		{"fieldname": "lot", "fieldtype": "Link", "options": "SD YRP Lot", "label": "Lot", "width": 120},
		{
			"fieldname": "process",
			"fieldtype": "Link",
			"options": "YRP Process",
			"label": "Process",
			"width": 140,
		},
		{"fieldname": "item", "fieldtype": "Link", "options": "Item", "label": "Item", "width": 180},
		{
			"fieldname": "item_variant",
			"fieldtype": "Link",
			"options": "Item",
			"label": "Item Variant",
			"width": 220,
		},
		{"fieldname": "quantity", "fieldtype": "Float", "label": "Quantity", "width": 110},
		{
			"fieldname": "received_type",
			"fieldtype": "Link",
			"options": "YRP Received Type",
			"label": "Received Type",
			"width": 130,
		},
		{"fieldname": "remarks", "fieldtype": "Data", "label": "Remarks", "width": 200},
	]


def get_data(filters):
	data = []
	data.extend(get_delivery_challan_rows(filters))
	data.extend(get_stock_entry_rows(filters))
	data.sort(
		key=lambda row: (
			row.get("posting_date") or "",
			row.get("posting_time") or "",
			row.get("source_name") or "",
		),
		reverse=True,
	)
	return data


def get_delivery_challan_rows(filters):
	params = {}
	conditions = [
		"dc.docstatus = 1",
		"dci.docstatus = 1",
		"dci.delivered_quantity > 0",
	]

	if filters.get("from_date"):
		conditions.append("dc.posting_date >= %(from_date)s")
		params["from_date"] = filters.from_date

	if filters.get("to_date"):
		conditions.append("dc.posting_date <= %(to_date)s")
		params["to_date"] = filters.to_date

	if filters.get("lot"):
		conditions.append("(dci.lot = %(lot)s OR dc.lot = %(lot)s)")
		params["lot"] = filters.lot

	if filters.get("from_location"):
		conditions.append("dc.from_location = %(from_location)s")
		params["from_location"] = filters.from_location

	if filters.get("supplier"):
		conditions.append("dc.supplier = %(supplier)s")
		params["supplier"] = filters.supplier

	if filters.get("item"):
		conditions.append("COALESCE(NULLIF(iv.variant_of, ''), iv.name) = %(item)s")
		params["item"] = filters.item

	query = """
		SELECT
			'YRP Work Order' AS against,
			dc.work_order AS against_id,
			'YRP Delivery Challan' AS source_doctype,
			dc.name AS source_name,
			'Supplier' AS from_location_doctype,
			dc.from_location AS from_location,
			dc.from_location AS from_supplier,
			dc.from_location_name AS from_location_name,
			dc.supplier AS supplier,
			dc.supplier_name AS supplier_name,
			COALESCE(dci.lot, dc.lot) AS lot,
			dc.process_name AS process,
			COALESCE(NULLIF(iv.variant_of, ''), iv.name) AS item,
			dci.item_variant AS item_variant,
			dci.delivered_quantity AS quantity,
			dci.received_type AS received_type,
			dci.comments AS remarks,
			dc.posting_date AS posting_date,
			dc.posting_time AS posting_time
		FROM `tabYRP Delivery Challan Item` dci
		INNER JOIN `tabYRP Delivery Challan` dc ON dc.name = dci.parent
		LEFT JOIN `tabItem` iv ON iv.name = dci.item_variant
		WHERE {conditions}
	""".format(conditions=" AND ".join(conditions))

	return frappe.db.sql(query, params, as_dict=True)


def get_stock_entry_rows(filters):
	params = {}
	conditions = [
		"se.docstatus = 1",
		"sed.docstatus = 1",
		"se.purpose = 'Material Issue'",
		"se.against = 'YRP Work Order'",
	]
	supplier_expression = "se.transfer_supplier"

	if filters.get("from_date"):
		conditions.append("se.posting_date >= %(from_date)s")
		params["from_date"] = filters.from_date

	if filters.get("to_date"):
		conditions.append("se.posting_date <= %(to_date)s")
		params["to_date"] = filters.to_date

	if filters.get("lot"):
		conditions.append("sed.lot = %(lot)s")
		params["lot"] = filters.lot

	if filters.get("from_location"):
		conditions.append("(se.from_warehouse = %(from_location)s OR from_warehouse.supplier = %(from_location)s)")
		params["from_location"] = filters.from_location

	if filters.get("supplier"):
		conditions.append(supplier_expression + " = %(supplier)s")
		params["supplier"] = filters.supplier

	if filters.get("item"):
		conditions.append("COALESCE(NULLIF(iv.variant_of, ''), iv.name) = %(item)s")
		params["item"] = filters.item

	query = """
		SELECT
			se.against AS against,
			se.against_id AS against_id,
			'YRP Stock Entry' AS source_doctype,
			se.name AS source_name,
			'Warehouse' AS from_location_doctype,
			se.from_warehouse AS from_location,
			from_warehouse.supplier AS from_supplier,
			COALESCE(NULLIF(from_supplier.supplier_name, ''), from_warehouse.warehouse_name) AS from_location_name,
			{supplier_expression} AS supplier,
			supplier.supplier_name AS supplier_name,
			sed.lot AS lot,
			wo.process_name AS process,
			COALESCE(NULLIF(iv.variant_of, ''), iv.name) AS item,
			sed.item AS item_variant,
			sed.qty AS quantity,
			sed.received_type AS received_type,
			sed.remarks AS remarks,
			se.posting_date AS posting_date,
			se.posting_time AS posting_time
		FROM `tabYRP Stock Entry Detail` sed
		INNER JOIN `tabYRP Stock Entry` se ON se.name = sed.parent
		LEFT JOIN `tabWarehouse` from_warehouse ON from_warehouse.name = se.from_warehouse
		LEFT JOIN `tabSupplier` from_supplier ON from_supplier.name = from_warehouse.supplier
		LEFT JOIN `tabSupplier` supplier ON supplier.name = {supplier_expression}
		LEFT JOIN `tabYRP Work Order` wo ON wo.name = se.against_id
		LEFT JOIN `tabItem` iv ON iv.name = sed.item
		WHERE {conditions}
	""".format(
		conditions=" AND ".join(conditions),
		supplier_expression=supplier_expression,
	)

	return frappe.db.sql(query, params, as_dict=True)
