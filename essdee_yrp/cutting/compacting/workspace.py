import frappe

from essdee_yrp.cutting.compacting.process_cost import ROLE, check_compacting_user


@frappe.whitelist()
def get_compacting_users():
	"""Users whose cutting Work Orders the Cutting DC page lists; Administrator holds every role, so it stays out."""
	check_compacting_user()
	users = frappe.get_all(
		"Has Role", filters={"role": ROLE, "parenttype": "User"}, pluck="parent", distinct=True
	)
	return sorted(set(users) - {"Administrator"})
