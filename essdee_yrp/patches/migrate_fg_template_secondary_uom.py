import frappe

DOCTYPE = "SD YRP FG Item Master Template"


def execute():
	"""Move each FG template's single Secondary UOM into its secondary_uoms table as the Default row."""
	if not frappe.db.has_column(DOCTYPE, "secondary_unit_of_measure"):
		return
	for row in frappe.get_all(
		DOCTYPE,
		filters={"secondary_unit_of_measure": ["is", "set"]},
		fields=["name", "secondary_unit_of_measure"],
	):
		if frappe.db.exists("YRP Item Secondary UOM", {"parenttype": DOCTYPE, "parent": row.name}):
			continue
		frappe.get_doc(
			{
				"doctype": "YRP Item Secondary UOM",
				"parent": row.name,
				"parenttype": DOCTYPE,
				"parentfield": "secondary_uoms",
				"idx": 1,
				"uom": row.secondary_unit_of_measure,
				"is_default": 1,
			}
		).db_insert()
	frappe.db.sql(f"update `tab{DOCTYPE}` set secondary_unit_of_measure = null")
