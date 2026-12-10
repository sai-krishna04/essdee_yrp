import frappe
from frappe.model.workflow import apply_workflow
from frappe.utils import flt, nowdate, nowtime
from yrp.party_addresses import get_party_address
from yrp.yrp.doctype.yrp_delivery_challan.yrp_delivery_challan import (
	_get_warehouse_for_supplier,
	make_dc_completion,
)

from essdee_yrp.bulk_work_order import new_work_order
from essdee_yrp.garment_work_order import calculate_garment_work_order
from essdee_yrp.work_order_actions import get_delivery_challan_defaults

UNIT_LOCATIONS = {
	"Cutting Unit Chengapalli": "Chengapalli Cutting",
	"Cutting Unit Kunnathur": "Kunnathur Cutting",
}
LOCATION_FIELD = "sd_yrp_cutting_location"
SIMPLE_CUTTING_ROLE = "Simple Cutting User"
TEMPLATE_ADDRESS = "S-0163-Billing"
FABRIC_STORE = "S-0005"
STITCHING_SUPPLIER = "Mahavin Exports"
SOURCE_LOT = "F0826-30 W D/N 1"
BOXES_PER_SIZE = 4
FABRIC_RATE = 250
ADDRESS_FIELDS = ("address_line1", "address_line2", "country", "pincode", "gstin", "gst_category")


def ensure_cutting_units():
	"""Both simple cutting units, each with one address and one warehouse."""
	return [ensure_cutting_unit(supplier, location) for supplier, location in UNIT_LOCATIONS.items()]


def ensure_cutting_unit(supplier, location):
	if not frappe.db.exists("Supplier", supplier):
		create_unit_supplier(supplier)
	if frappe.get_meta("Supplier").has_field(LOCATION_FIELD):
		frappe.db.set_value("Supplier", supplier, LOCATION_FIELD, location)
	ensure_unit_address(supplier, location)
	ensure_unit_warehouse(supplier)
	return supplier


def create_unit_supplier(supplier):
	"""Mirrors S-0163, the Tiruppur manual cutting unit."""
	doc = frappe.get_doc(
		{
			"doctype": "Supplier",
			"supplier_name": supplier,
			"supplier_type": "Company",
			"gst_category": "Unregistered",
			"is_company_location": 1,
			"deparments": [{"department": "Other"}],
		}
	)
	doc.insert(ignore_permissions=True, set_name=supplier)


def ensure_unit_address(supplier, location):
	if get_party_address(supplier, preferred_type="Billing"):
		return
	template = frappe.get_doc("Address", TEMPLATE_ADDRESS)
	address = frappe.get_doc(
		{
			"doctype": "Address",
			"address_title": supplier,
			"address_type": "Billing",
			"city": location.replace(" Cutting", ""),
			"state": "Tamil Nadu",
			"is_primary_address": 1,
			"is_shipping_address": 1,
			"links": [{"link_doctype": "Supplier", "link_name": supplier}],
			**{field: template.get(field) for field in ADDRESS_FIELDS},
		}
	)
	address.insert(ignore_permissions=True)


def ensure_unit_warehouse(supplier):
	"""A same-name Warehouse; the Supplier after_insert hook normally creates it."""
	if not frappe.db.exists("Warehouse", {"supplier": supplier}):
		frappe.get_doc(
			{
				"doctype": "Warehouse",
				"warehouse_name": supplier,
				"supplier": supplier,
				"company": frappe.defaults.get_global_default("company"),
			}
		).insert(ignore_permissions=True)
	warehouse = _get_warehouse_for_supplier(supplier)
	if warehouse != supplier:
		frappe.throw(f"Supplier {supplier} resolves to warehouse {warehouse}, expected {supplier}.")
	return warehouse


def ensure_simple_cutting_role():
	if not frappe.db.exists("Role", SIMPLE_CUTTING_ROLE):
		frappe.get_doc({"doctype": "Role", "role_name": SIMPLE_CUTTING_ROLE, "desk_access": 1}).insert(
			ignore_permissions=True
		)
	return SIMPLE_CUTTING_ROLE


def ensure_simple_cutting_user(email, password=None):
	"""Enabled System User with the Simple Cutting User role; the role alone opens every unit."""
	ensure_simple_cutting_role()
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": email.split("@")[0],
				"user_type": "System User",
				"send_welcome_email": 0,
			}
		).insert(ignore_permissions=True)
	user = frappe.get_doc("User", email)
	if not user.enabled:
		user.db_set("enabled", 1)
	if SIMPLE_CUTTING_ROLE not in frappe.get_roles(email):
		user.add_roles(SIMPLE_CUTTING_ROLE)
	if password:
		from frappe.utils.password import update_password

		update_password(email, password)
	return email


def make_simple_cutting_fixture(supplier="Cutting Unit Kunnathur", user=None, deliver_qty=None, deliver=True):
	"""New lot + submitted cutting WO at the unit with fabric delivered by a real DC.

	deliver_qty: kg per fabric deliverable row, capped at its pending quantity; None delivers it all.
	deliver: False leaves the fabric undelivered (no DC).
	"""
	ensure_cutting_units()
	if user:
		ensure_simple_cutting_user(user)
	lot = make_lot()
	ipd = frappe.get_cached_doc("YRP Item Production Detail", lot.production_detail)
	work_order = make_work_order(lot, ipd.cutting_process, supplier, supplier)
	delivery_challan = None
	if deliver:
		receive_fabric_in_store(work_order, deliver_qty)
		delivery_challan = deliver_fabric(work_order, deliver_qty).name
	stitching = make_work_order(lot, ipd.stiching_process, STITCHING_SUPPLIER, supplier)
	work_order.reload()
	return frappe._dict(
		lot=lot.name,
		production_detail=ipd.name,
		supplier=supplier,
		warehouse=_get_warehouse_for_supplier(supplier),
		work_order=work_order.name,
		delivery_challan=delivery_challan,
		stitching_work_order=stitching.name,
		fabric=[get_fabric_row(row) for row in work_order.deliverables],
		panels=get_panels(ipd),
		major_panel=get_attribute_value(ipd.stiching_major_attribute_value),
	)


def get_attribute_value(name):
	return frappe.db.get_value("YRP Item Attribute Value", name, "attribute_value") if name else None


def get_panels(ipd):
	"""[{panel, quantity}] from the IPD stitching panels."""
	return [
		frappe._dict(panel=get_attribute_value(row.stiching_attribute_value), quantity=row.quantity)
		for row in ipd.stiching_item_details
	]


def make_lot():
	"""Copy of SOURCE_LOT under a new name, without its Production Order."""
	lot = frappe.copy_doc(frappe.get_doc("SD YRP Lot", SOURCE_LOT))
	lot.lot_name = "SCT-" + frappe.generate_hash(length=8).upper()
	lot.production_order = None
	lot.set("lot_order_details", [])
	for row in lot.items:
		row.qty = BOXES_PER_SIZE
	lot.insert(ignore_permissions=True)
	return lot


def make_work_order(lot, process_name, supplier, delivery_location):
	"""Submitted WO for the whole lot order quantity, calculated like the Calculate popup."""
	header = frappe._dict(
		process_name=process_name,
		supplier=supplier,
		source_location=delivery_location,
		wo_date=nowdate(),
		planned_start_date=nowdate(),
		planned_end_date=nowdate(),
		expected_delivery_date=nowdate(),
	)
	row = frappe._dict(lot=lot.name, item=lot.item, production_detail=lot.production_detail)
	make_process_cost(lot, process_name, supplier)
	work_order = new_work_order(header, row)
	work_order.insert(ignore_permissions=True)
	rows = [{"source_row": row.name, "qty": row.quantity} for row in lot.lot_order_details]
	calculate_garment_work_order(work_order.name, rows)
	work_order = frappe.get_doc("YRP Work Order", work_order.name)
	work_order.submit()
	return work_order


def make_process_cost(lot, process_name, supplier):
	"""Approved lot cost copied from the item's latest approved cost of that process."""
	source = frappe.get_all(
		"YRP Process Cost",
		filters={"item": lot.item, "process_name": process_name, "docstatus": 1, "is_rework": 0},
		order_by="creation desc",
		pluck="name",
		limit=1,
	)
	if not source:
		frappe.throw(f"No submitted {process_name} Process Cost for item {lot.item} to copy.")
	cost = frappe.copy_doc(frappe.get_doc("YRP Process Cost", source[0]))
	cost.update(
		{
			"lot": lot.name,
			"supplier": supplier,
			"from_date": nowdate(),
			"to_date": None,
			"is_expired": 0,
			"workflow_state": "Draft",
			"approved_by": None,
		}
	)
	cost.insert(ignore_permissions=True)
	for action, state in (("Submit", "Approval Pending"), ("Approve", "Approved")):
		if cost.workflow_state not in (state, "Approved"):
			cost = apply_workflow(cost, action)
	return cost


def receive_fabric_in_store(work_order, deliver_qty=None):
	"""Material Receipt of the WO's fabric deliverables into the fabric store, under the lot."""
	items = [
		{
			"item": row.item_variant,
			"qty": flt(min(deliver_qty or row.pending_quantity, row.pending_quantity), 3),
			"uom": row.uom,
			"rate": FABRIC_RATE,
			"lot": row.lot,
			"received_type": row.received_type,
		}
		for row in work_order.deliverables
	]
	entry = frappe.get_doc(
		{
			"doctype": "YRP Stock Entry",
			"purpose": "Material Receipt",
			"to_warehouse": _get_warehouse_for_supplier(FABRIC_STORE),
			"items": items,
		}
	)
	entry.insert(ignore_permissions=True)
	entry.submit()
	return entry


def deliver_fabric(work_order, deliver_qty=None):
	"""Submitted DC of the fabric deliverables from the fabric store to the unit."""
	defaults = get_delivery_challan_defaults(work_order.name, nowdate(), nowtime())
	challan = frappe.new_doc("YRP Delivery Challan")
	for fieldname, value in defaults.items():
		if fieldname not in ("items", "item_details", "correction_items", "correction_item_details"):
			if challan.meta.has_field(fieldname):
				challan.set(fieldname, value)
	for row in defaults["items"]:
		if deliver_qty:
			row["qty"] = row["delivered_quantity"] = min(flt(deliver_qty, 3), flt(row["qty"]))
		if flt(row.get("qty")) > 0:
			challan.append("items", row)
	address = get_party_address(FABRIC_STORE, preferred_type="Billing")
	challan.update(
		{
			"from_location": FABRIC_STORE,
			"from_warehouse": _get_warehouse_for_supplier(FABRIC_STORE),
			"from_address": address,
		}
	)
	challan.insert(ignore_permissions=True)
	challan.submit()
	if challan.is_internal_unit:
		receive_at_unit(challan)
	return challan


def receive_at_unit(challan):
	"""Company-location DCs park stock in Transit until their DC Completion is submitted."""
	completion = frappe.get_doc("YRP Stock Entry", make_dc_completion(challan.name))
	completion.submit()
	return completion


def get_fabric_row(row):
	delivered = flt(row.qty) - flt(row.pending_quantity)
	return frappe._dict(
		deliverable_row=row.name,
		item_variant=row.item_variant,
		qty=flt(row.qty),
		pending_quantity=flt(row.pending_quantity),
		delivered=flt(delivered, 3),
		uom=row.uom,
		lot=row.lot,
		received_type=row.received_type,
	)
