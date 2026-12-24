import frappe

from essdee_yrp.cutting_allocation.allocation import (
	CUTTING_TYPES,
	resequence_priorities,
	schedule_cutting_type,
)


def execute():
	"""Renumber the open T&As of each cutting queue 1..n and move the queue start to the first open one.
	A queue that cannot be scheduled (e.g. its Holiday List ends too early) is rolled back and logged so migrate completes."""
	for cutting_type in CUTTING_TYPES:
		renumber_queue(cutting_type)


def renumber_queue(cutting_type: str) -> bool:
	"""Renumber and reschedule one queue; False when it was rolled back and logged."""
	savepoint = f"renumber_{cutting_type.lower()}"
	frappe.db.savepoint(savepoint)
	try:
		resequence_priorities(cutting_type)
		schedule_cutting_type(cutting_type)
	except frappe.ValidationError:
		frappe.db.rollback(save_point=savepoint)
		frappe.log_error(title=f"Renumber {cutting_type} cutting queue skipped")
		print(f"Skipped {cutting_type} cutting queue: {frappe.get_traceback().strip().splitlines()[-1]}")
		return False
	return True
