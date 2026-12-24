import frappe
from frappe.utils import flt
from yrp.utils import get_variant_attr_details

from essdee_yrp.cutting.simple.secondary_uom import (
	format_secondary_entries,
	get_bucket_secondary_balances,
	get_managed_secondary_rule,
	sum_secondary_entries,
)
from essdee_yrp.secondary_uom.rule import read_secondary_quantities

PIECE_STAGES = [
	{"key": "planned", "label": "Planned"},
	{"key": "received", "label": "Received"},
	{"key": "pending", "label": "Pending"},
]
FABRIC_STAGES = [
	{"key": "delivered", "label": "Delivered"},
	{"key": "used", "label": "Used"},
	{"key": "transferred", "label": "Transferred"},
	{"key": "balance", "label": "Balance"},
]


def get_summary(lot, work_orders, ipd):
	return {"groups": [*get_piece_groups(lot, work_orders), *get_fabric_groups(lot, work_orders, ipd)]}


def new_group(key, title, subtitle, kind, columns, stages):
	return {
		"key": key,
		"title": title,
		"subtitle": subtitle,
		"kind": kind,
		"identity_label": "Colour",
		"columns": list(columns),
		"stages": stages,
		"rows": {},
	}


def add_cell(group, identity, column, values):
	row = group["rows"].setdefault(identity, {"identity": identity, "values": {}, "totals": {}})
	cell = row["values"].setdefault(column, {})
	for key, value in values.items():
		cell[key] = flt(cell.get(key)) + flt(value)
		row["totals"][key] = flt(row["totals"].get(key)) + flt(value)
	if column not in group["columns"]:
		group["columns"].append(column)


def finish(groups):
	for group in groups:
		group["rows"] = list(group["rows"].values())
	return groups


def get_piece_groups(lot, work_orders):
	"""Planned and received cut pieces per colour and size, summed over the lot's simple Work Orders."""
	from essdee_yrp.api.work_order import fetch_summary_details

	groups = {}
	for work_order in work_orders:
		for source in fetch_summary_details(work_order.name)["item_detail"]:
			for item in source["items"]:
				group = groups.get(item["name"]) or groups.setdefault(
					item["name"],
					new_group(
						f"pieces:{item['name']}",
						item["name"],
						f"{lot} · Cut pieces (receivable)",
						"pieces",
						source["primary_attribute_values"],
						PIECE_STAGES,
					),
				)
				add_item_cells(group, item, source)
	return finish(list(groups.values()))


def add_item_cells(group, item, source):
	skip = {source.get("primary_attribute"), source.get("dependent_attribute")}
	identity = " / ".join(str(value) for key, value in item["attributes"].items() if key not in skip)
	for size, values in item["values"].items():
		planned, received = flt(values.get("qty")), flt(values.get("received"))
		add_cell(
			group, identity, size, {"planned": planned, "received": received, "pending": planned - received}
		)


def get_fabric_groups(lot, work_orders, ipd):
	"""Delivered, used, transferred and actual balance of each fabric, per colour and dia, in kg."""
	from essdee_yrp.cutting.simple.lot_workspace import get_fabric_options, get_lot_stock

	transferred = get_transferred(lot)
	groups = {}
	for work_order in work_orders:
		delivered = get_delivered(work_order.name)
		options = {row["item_variant"]: row for row in get_fabric_options(work_order)}
		stock = get_stock_by_item(get_lot_stock(lot, work_order.warehouse)) if work_order.warehouse else {}
		for row in frappe.get_doc("YRP Work Order", work_order.name).deliverables:
			option = options.get(row.item_variant)
			if not option:
				continue
			group = groups.get(option["cloth_type"]) or groups.setdefault(
				option["cloth_type"],
				new_group(
					f"fabric:{option['cloth_type']}",
					option["cloth_type"],
					f"{lot} · Fabric delivered to {work_order.supplier_name or work_order.supplier} (kg)",
					"fabric",
					[],
					FABRIC_STAGES,
				),
			)
			add_cell(
				group,
				option["colour"],
				option["dia"],
				{
					"delivered": delivered.pop(row.item_variant, 0),
					"used": flt(row.stock_update),
					"transferred": transferred.pop(row.item_variant, 0),
					"balance": stock.pop(row.item_variant, 0),
				},
			)
	return finish(list(groups.values()))


def get_delivered(work_order):
	"""Fabric sent by submitted DCs; pending is raised again at Close Cutting, so it cannot be used here."""
	rows = frappe.db.sql(
		"""
		SELECT item.item_variant, SUM(item.delivered_quantity) AS qty
		FROM `tabYRP Delivery Challan Item` item
		JOIN `tabYRP Delivery Challan` parent ON parent.name = item.parent
		WHERE parent.docstatus = 1 AND parent.work_order = %s
		GROUP BY item.item_variant
		""",
		(work_order,),
		as_dict=True,
	)
	return {row.item_variant: flt(row.qty) for row in rows}


def get_stock_by_item(rows):
	stock = {}
	for row in rows:
		stock[row.item] = flt(stock.get(row.item)) + flt(row.qty)
	return stock


def get_delivered_secondary(work_order):
	"""Submitted DC Manage Stock secondary quantities per item variant."""
	rows = frappe.db.sql(
		"""
		SELECT item.item_variant, item.secondary_quantities, item.secondary_uom, item.secondary_qty
		FROM `tabYRP Delivery Challan Item` item
		JOIN `tabYRP Delivery Challan` parent ON parent.name = item.parent
		WHERE parent.docstatus = 1 AND parent.work_order = %s
		""",
		(work_order,),
		as_dict=True,
	)
	by_item = {}
	for row in rows:
		rule = get_managed_secondary_rule(row.item_variant)
		if not rule:
			continue
		allowed = set(rule["mandatory"])
		entries = [entry for entry in read_secondary_quantities(row) if entry["uom"] in allowed and flt(entry["qty"]) > 0]
		if entries:
			by_item.setdefault(row.item_variant, []).append(entries)
	return {item: sum_secondary_entries(lists) for item, lists in by_item.items()}


def get_transfer_items(lot):
	return frappe.db.sql(
		"""
		SELECT parent.name, parent.posting_date, item.item, item.to_lot, item.qty, item.uom, item.stock_qty,
			item.secondary_quantities, item.secondary_uom, item.secondary_qty
		FROM `tabSD YRP Lot Transfer Item` item
		JOIN `tabSD YRP Lot Transfer` parent ON parent.name = item.parent
		WHERE parent.docstatus = 1 AND item.from_lot = %(lot)s
		ORDER BY parent.posting_date DESC, parent.name DESC, item.idx
		""",
		{"lot": lot},
		as_dict=True,
	)


def get_transferred(lot):
	transferred = {}
	for row in get_transfer_items(lot):
		transferred[row.item] = flt(transferred.get(row.item)) + flt(row.stock_qty)
	return transferred


def get_lot_transfers(lot):
	fields = ("name", "posting_date", "item", "to_lot", "qty", "uom")
	result = []
	for row in get_transfer_items(lot):
		entry = {field: row.get(field) for field in fields}
		rule = get_managed_secondary_rule(row.get("item"))
		if rule:
			allowed = set(rule["mandatory"])
			sec = [s for s in read_secondary_quantities(row) if s["uom"] in allowed and flt(s["qty"]) > 0]
			entry["secondary_qty_display"] = format_secondary_entries(sec)
		else:
			entry["secondary_qty_display"] = ""
		result.append(entry)
	return result


def get_fabric_stock(lot, work_orders):
	"""Fabric rows of the lot's stock at each simple unit; cut panels are left out."""
	from essdee_yrp.cutting.simple.lot_workspace import get_fabric_options, get_lot_stock

	rows = []
	for work_order in work_orders:
		fabrics = {row["item_variant"] for row in get_fabric_options(work_order)}
		if work_order.warehouse:
			rows += [
				row for row in get_lot_stock(lot, work_order.warehouse) if row.item in fabrics and row.qty > 0
			]
	return rows


def get_transfer_rows(lot, work_orders):
	result = []
	for row in get_fabric_stock(lot, work_orders):
		rule = get_managed_secondary_rule(row.item)
		balances = (
			get_bucket_secondary_balances(
				row.item, row.warehouse, lot=lot, received_type=row.get("received_type")
			)
			if rule
			else []
		)
		result.append(
			{
				**row,
				"qty": flt(row.qty, 3),
				"secondary_uoms": rule,
				"secondary_balances": balances,
				"secondary_balance_display": format_secondary_entries(balances),
			}
		)
	return result


def get_close_rows(lot, work_order):
	"""One row per fabric deliverable for the Close Cutting dialog."""
	from essdee_yrp.cutting.simple.lot_workspace import get_fabric_options, get_lot_stock

	fabrics = {row["item_variant"] for row in get_fabric_options(work_order)}
	stock_rows = get_lot_stock(lot, work_order.warehouse) if work_order.warehouse else []
	stock = get_stock_by_item(stock_rows)
	delivered_secondary = get_delivered_secondary(work_order.name)
	rows = []
	for row in frappe.get_doc("YRP Work Order", work_order.name).deliverables:
		if row.item_variant not in fabrics:
			continue
		rule = get_managed_secondary_rule(row.item_variant)
		sec_balance_entries = []
		if rule and work_order.warehouse:
			matching_stock = [s for s in stock_rows if s.item == row.item_variant]
			sec_balance_entries = sum_secondary_entries(
				[
					get_bucket_secondary_balances(
						s.item, s.warehouse, lot=lot, received_type=s.get("received_type")
					)
					for s in matching_stock
				]
			)
		rows.append(
			{
				"deliverable_row": row.name,
				"item_variant": row.item_variant,
				"uom": row.uom,
				"delivered": flt(row.qty) - flt(row.pending_quantity),
				"used_in_entries": flt(row.stock_update),
				"balance_at_unit": flt(stock.get(row.item_variant), 3),
				"attributes": get_variant_attr_details(row.item_variant),
				"secondary_uoms": rule,
				"secondary_balances": sec_balance_entries,
				"secondary_delivered_display": format_secondary_entries(delivered_secondary.get(row.item_variant)),
				"secondary_balance_display": format_secondary_entries(sec_balance_entries),
			}
		)
	return rows
