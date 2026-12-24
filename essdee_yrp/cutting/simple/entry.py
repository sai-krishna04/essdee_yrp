import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate
from yrp.yrp.doctype.yrp_item_production_detail.yrp_item_production_detail import get_ipd_primary_values

from essdee_yrp.cutting.simple import entries
from essdee_yrp.cutting.simple.secondary_uom import extract_managed_secondary_entries
from essdee_yrp.cutting.simple.config import (
	add_cut_bundle_cancelled_lot,
	as_system_user,
	assert_cut_bundle_cancelled_lot,
	check_simple_user,
	get_simple_work_order,
	get_unit_location,
)

UOM_FACTORS = {"Piece": 1, "Dozen": 12}
LAYSHEET_MODULE = "essdee_yrp.essdee_yrp.doctype.sd_yrp_cutting_laysheet.sd_yrp_cutting_laysheet"


@frappe.whitelist()
def create_simple_entry(
	lot,
	work_order,
	cutter,
	colour,
	sizes,
	uom,
	panels,
	major_colour=None,
	set_colour=None,
	fabric=None,
	processed_date=None,
):
	"""Record one cut lay and build its plan, marker, LaySheet, bundles and GRN in the background."""
	check_simple_user()
	wo = get_simple_work_order(lot, work_order)
	frappe.db.sql("SELECT name FROM `tabYRP Work Order` WHERE name = %s FOR UPDATE", (wo.name,))
	if wo.is_process_cost_pending:
		frappe.throw(_("Update the Process Cost of Work Order {0} before making a cutting entry.").format(wo.name))
	with as_system_user() as user:
		check_fabric_delivered(wo)
		values = get_entry_values(
			wo, cutter, colour, sizes, uom, panels, major_colour, set_colour, fabric, processed_date
		)
		plan = get_or_create_plan(wo, user)
		marker = make_marker(plan, values)
		laysheet = make_laysheet(plan, marker, values)
		post_entry(
			laysheet,
			wo,
			user,
			processed_date=values.processed_date,
			size_secondary=values.size_secondary,
		)
	from essdee_yrp.cutting.simple.lot_workspace import get_simple_lot

	return get_simple_lot(lot)


def check_fabric_delivered(wo):
	"""A lay needs fabric sent to the unit by a submitted Delivery Challan on this Work Order."""
	from essdee_yrp.cutting.simple.lot_workspace import has_fabric_delivered

	if not has_fabric_delivered(wo):
		frappe.throw(
			_(
				"No fabric has been delivered to {0} for Lot {1} on Work Order {2}. Submit a fabric Delivery Challan before making an entry."
			).format(wo.supplier_name or wo.supplier, wo.lot, wo.name),
			title=_("Fabric not delivered"),
		)


def get_entry_values(
	wo, cutter, colour, sizes, uom, panels, major_colour, set_colour, fabric, processed_date=None
):
	if not cutter or not frappe.db.exists("SD YRP Cutter", cutter):
		frappe.throw(_("Select a Cutter."))
	from essdee_yrp.cutter_filter import validate_cutter_for_unit

	validate_cutter_for_unit(cutter, supplier=wo.supplier)
	ipd = frappe.get_cached_doc("YRP Item Production Detail", wo.production_detail)
	if colour not in entries.get_lot_colours(wo.lot, ipd):
		frappe.throw(_("Colour {0} is not in Lot {1}.").format(colour, wo.lot))
	panels = get_panels(ipd, panels)
	choices = entries.get_colour_choices(wo, panels, colour)
	resolved_date = str(getdate(processed_date)) if processed_date else nowdate()
	sizes, size_secondary = get_sizes_with_secondary(ipd, sizes, uom)
	return frappe._dict(
		cutter=cutter,
		colour=colour,
		panels=panels,
		sizes=sizes,
		size_secondary=size_secondary,
		major_colour=entries.resolve_choice(choices["major_colour"], major_colour, _("Major Colour")),
		set_colour=entries.resolve_choice(choices["set_colour"], set_colour, _("Set Colour")),
		fabric=get_fabric_rows(wo, fabric),
		processed_date=resolved_date,
	)


def get_sizes(ipd, sizes, uom):
	quantities, _secondary = get_sizes_with_secondary(ipd, sizes, uom)
	return quantities


def get_sizes_with_secondary(ipd, sizes, uom):
	if uom not in UOM_FACTORS:
		frappe.throw(_("Unit must be Piece or Dozen."))
	available = get_ipd_primary_values(ipd.name)
	quantities = {}
	secondary_by_size = {}
	for row in frappe.parse_json(sizes) or []:
		if not flt(row.get("qty")):
			continue
		if row.get("size") not in available:
			frappe.throw(_("Size {0} is not in this item.").format(row.get("size")))
		size = row["size"]
		quantities[size] = entries.whole_quantity(row["qty"], size) * UOM_FACTORS[uom]
		sec = row.get("secondary_quantities")
		if sec:
			secondary_by_size[size] = sec
	if not quantities:
		frappe.throw(_("Enter the quantity for at least one size."))
	return quantities, secondary_by_size


def get_panels(ipd, panels):
	from essdee_yrp.cutting.simple.lot_workspace import get_panels as get_ipd_panels

	available = [row["panel"] for row in get_ipd_panels(ipd)]
	requested = set(frappe.parse_json(panels) or [])
	unknown = requested - set(available)
	if unknown:
		frappe.throw(_("Panel {0} is not in this item.").format(", ".join(sorted(unknown))))
	if not requested:
		frappe.throw(_("Tick at least one panel."))
	return [panel for panel in available if panel in requested]


def get_fabric_rows(wo, fabric):
	from essdee_yrp.cutting.simple.lot_workspace import get_fabric_options

	options = {
		(row["cloth_type"], row["colour"], row["dia"]): row for row in get_fabric_options(wo)
	}
	rows = []
	for row in frappe.parse_json(fabric) or []:
		key = (row.get("cloth_type"), row.get("colour"), row.get("dia"))
		option = options.get(key)
		if not option:
			frappe.throw(
				_("Fabric {0} is not delivered on Work Order {1}.").format(" / ".join(map(str, key)), wo.name)
			)
		if flt(row.get("used_weight")) <= 0:
			frappe.throw(_("Fabric {0}: enter the used kg.").format(" / ".join(key)))
		rows.append(get_cloth_detail(row, item_variant=option.get("item_variant")))
	return rows


def get_cloth_detail(row, item_variant=None):
	weight = flt(row["used_weight"], 3)
	secondary_entries = extract_managed_secondary_entries(row.get("secondary_quantities"), item_variant)
	no_of_rolls = flt(secondary_entries[0]["qty"], 3) if secondary_entries else flt(row.get("no_of_rolls"), 3)
	return {
		"cloth_type": row["cloth_type"],
		"colour": row["colour"],
		"dia": row["dia"],
		"actual_dia": row["dia"],
		"shade": "A",
		"fabric_type": "Open Width",
		"weight": weight,
		"used_weight": weight,
		"balance_weight": 0,
		"no_of_rolls": no_of_rolls,
		"no_of_bits": 0,
		"end_bit_weight": 0,
		"items_json": [],
	}


def get_or_create_plan(wo, user):
	name = frappe.db.get_value(
		"SD YRP Cutting Plan",
		{"lot": wo.lot, "work_order": wo.name, "is_simple_cutting": 1, "docstatus": 1},
	)
	if name:
		return frappe.get_doc("SD YRP Cutting Plan", name)
	from essdee_yrp.cutting.plan_editor import _merge_authoritative_matrix, _with_row_keys
	from essdee_yrp.essdee_yrp.doctype.sd_yrp_cutting_plan.sd_yrp_cutting_plan import get_items

	groups = get_items(wo.lot) or []
	lot = frappe.get_doc("SD YRP Lot", wo.lot)
	plan = frappe.new_doc("SD YRP Cutting Plan")
	plan.update(
		{
			"lot": wo.lot,
			"item": lot.item,
			"production_detail": lot.production_detail,
			"work_order": wo.name,
			"is_manual_entry": 1,
			"is_simple_cutting": 1,
			"cutting_location": get_unit_location(wo.supplier),
			"maximum_no_of_plys": 1,
			"maximum_allow_percent": 0,
			"item_details": frappe.as_json(_merge_authoritative_matrix(groups, _with_row_keys(groups))),
		}
	)
	plan.insert()
	plan.submit()
	frappe.db.set_value(plan.doctype, plan.name, "owner", user, update_modified=False)
	add_cut_bundle_cancelled_lot(wo.lot)
	return plan


def make_marker(plan, values):
	from essdee_yrp.essdee_yrp.doctype.sd_yrp_cutting_marker.sd_yrp_cutting_marker import save_web_marker

	sizes = get_ipd_primary_values(plan.production_detail)
	lay_no = frappe.db.get_value("SD YRP Cutting Plan", plan.name, "lay_no") + 1
	marker = save_web_marker(
		cutting_plan=plan.name,
		values={
			"marker_name": f"{plan.lot}-{lay_no}",
			"selected_type": "Manual",
			"panels": values.panels,
			"ratio_items": [
				{"size": size, "panel": panel, "ratio": 0} for size in sizes for panel in values.panels
			],
			"length": 0,
			"width": 0,
			"total_no_of_plys": 1,
		},
		submit=True,
	)
	return marker["name"]


def make_laysheet(plan, marker, values):
	laysheet = frappe.get_module(LAYSHEET_MODULE)
	created = laysheet.create_web_laysheet(plan.name, {"cutting_marker": marker, "cutter": values.cutter})
	sizes = get_ipd_primary_values(plan.production_detail)
	manual_items = [
		{
			"colour": values.colour,
			"major_colour": values.major_colour,
			"set_colour": values.set_colour,
			"shade": "A",
			"quantity": qty,
			"multipliers": {name: int(name == size) for name in sizes},
		}
		for size, qty in values.sizes.items()
	]
	laysheet.save_web_laysheet_details(
		cutting_plan=plan.name,
		cutting_laysheet=created["name"],
		cloth_details=values.fabric,
		accessory_details=[],
		manual_items=manual_items,
	)
	laysheet.get_cut_sheet_data(
		created["name"],
		marker,
		None,
		None,
		[{"value": panel, "part": panel} for panel in values.panels],
		1,
		0,
		nowdate(),
	)
	return frappe.get_doc("SD YRP Cutting LaySheet", created["name"])


def post_entry(cls_doc, wo, user, processed_date=None, size_secondary=None):
	laysheet = frappe.get_module(LAYSHEET_MODULE)
	assert_cut_bundle_cancelled_lot(cls_doc.lot)
	grn = laysheet.post_laysheet_outputs(
		cls_doc, wo.name, actual_date=processed_date, size_secondary=size_secondary
	)
	laysheet.mark_labels_printed(cls_doc.name, grn)
	stamp_user(user, cls_doc, grn)


def stamp_user(user, cls_doc, grn):
	"""Record the unit user, not the system account, as the author of the entry documents."""
	frappe.db.set_value(
		"SD YRP Cutting LaySheet", cls_doc.name, {"approved_by": user, "owner": user}, update_modified=False
	)
	frappe.db.set_value("SD YRP Cutting Marker", cls_doc.cutting_marker, "owner", user, update_modified=False)
	frappe.db.set_value("YRP Goods Received Note", grn, "owner", user, update_modified=False)


@frappe.whitelist()
def cancel_simple_entry(laysheet):
	"""Cancel an entry: its GRN, cloth posting and marker; the plan stays."""
	check_simple_user()
	cls_doc = frappe.get_doc("SD YRP Cutting LaySheet", laysheet)
	if not cls_doc.is_simple_cutting:
		frappe.throw(_("{0} is not a Simple Cutting entry.").format(laysheet))
	work_order = frappe.db.get_value("SD YRP Cutting Plan", cls_doc.cutting_plan, "work_order")
	wo = get_simple_work_order(cls_doc.lot, work_order)
	frappe.db.sql("SELECT name FROM `tabSD YRP Cutting LaySheet` WHERE name = %s FOR UPDATE", (laysheet,))
	cls_doc.reload()
	block = entries.get_cancel_block(cls_doc, wo)
	if block:
		frappe.throw(block)
	with as_system_user():
		frappe.get_module(LAYSHEET_MODULE).cancel_laysheet_doc(cls_doc)
		frappe.get_doc("SD YRP Cutting Marker", cls_doc.cutting_marker).cancel()
	from essdee_yrp.cutting.simple.lot_workspace import get_simple_lot

	return get_simple_lot(cls_doc.lot)
