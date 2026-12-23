"""User-to-document preference mapping configured in SD YRP MRP Settings -> Supplier Preference."""

import frappe
from frappe import _


def parse_against_ids(value):
	"""Parse comma/newline-separated document IDs (or list/JSON list) into unique trimmed strings."""
	if not value:
		return []
	if isinstance(value, str):
		stripped = value.strip()
		if stripped.startswith("["):
			try:
				parsed = frappe.parse_json(stripped)
				if isinstance(parsed, list):
					return list(dict.fromkeys(str(item).strip() for item in parsed if str(item or "").strip()))
			except Exception:
				pass
		raw = stripped.replace("\n", ",").split(",")
	elif isinstance(value, list | tuple | set):
		raw = value
	else:
		raw = [value]
	return list(dict.fromkeys(str(item).strip() for item in raw if str(item or "").strip()))


def validate_supplier_preferences(rows):
	"""Validate and normalize SD YRP Supplier Preference rows on SD YRP MRP Settings."""
	for idx, row in enumerate(rows or [], start=1):
		if not row.get("user"):
			frappe.throw(_("Supplier Preference row {0}: User is required.").format(idx))
		against = (row.get("against") or "").strip()
		if not against or not frappe.db.exists("DocType", against):
			frappe.throw(_("Supplier Preference row {0}: Select a valid Against DocType.").format(idx))
		meta = frappe.get_meta(against)
		if meta.istable or meta.issingle:
			frappe.throw(
				_("Supplier Preference row {0}: {1} cannot be linked as Against DocType.").format(idx, against)
			)
		ids = parse_against_ids(row.get("against_id"))
		if not ids:
			frappe.throw(
				_("Supplier Preference row {0}: Select at least one {1} in Against ID.").format(idx, against)
			)
		existing = set(frappe.get_all(against, filters={"name": ["in", ids]}, pluck="name"))
		missing = [doc_id for doc_id in ids if doc_id not in existing]
		if missing:
			frappe.throw(
				_("Supplier Preference row {0}: Unknown {1}: {2}.").format(idx, against, ", ".join(missing))
			)
		row.against_id = ", ".join(ids)


def get_user_preferences(user=None):
	"""Return `{against_doctype: [doc_id, ...]}` mapped for `user` in SD YRP MRP Settings."""
	target_user = user or frappe.session.user
	if not target_user or target_user == "Guest":
		return {}
	if not frappe.db.table_exists("SD YRP Supplier Preference"):
		return {}
	rows = frappe.get_all(
		"SD YRP Supplier Preference",
		filters={"parent": "SD YRP MRP Settings", "parenttype": "SD YRP MRP Settings", "user": target_user},
		fields=["against", "against_id"],
		order_by="idx asc",
	)
	grouped = {}
	for row in rows:
		against = (row.get("against") or "").strip()
		if not against:
			continue
		ids = parse_against_ids(row.get("against_id"))
		if not ids:
			continue
		bucket = grouped.setdefault(against, [])
		for doc_id in ids:
			if doc_id not in bucket:
				bucket.append(doc_id)
	return grouped


def get_preferred_suppliers(user=None):
	"""Return mapped Supplier names for `user`, or empty list when unrestricted."""
	return get_user_preferences(user).get("Supplier") or []


def safe_user_preferences(user=None):
	"""Boot-safe wrapper that never raises during session bootstrap."""
	try:
		return get_user_preferences(user)
	except Exception:
		return {}


def get_user_mapped_suppliers(user=None):
	"""Return enabled Supplier names mapped to `user` via Supplier -> Supplier Users."""
	target_user = user or frappe.session.user
	if not target_user or target_user == "Guest":
		return []
	if not frappe.db.table_exists("SD YRP Supplier User"):
		return []
	rows = frappe.db.sql(
		"""
		SELECT su.parent AS supplier
		FROM `tabSD YRP Supplier User` su
		INNER JOIN `tabSupplier` s ON s.name = su.parent
		WHERE su.parenttype = 'Supplier'
			AND su.parentfield = 'supplier_users'
			AND su.user = %(user)s
			AND IFNULL(s.disabled, 0) = 0
		ORDER BY su.creation ASC, su.idx ASC
		""",
		{"user": target_user},
		as_dict=True,
	)
	return list(dict.fromkeys(row["supplier"] for row in rows if row.get("supplier")))


def get_default_from_supplier(user=None):
	"""Return the first Supplier mapped to `user` in Supplier Users, or empty string."""
	mapped = get_user_mapped_suppliers(user)
	return mapped[0] if mapped else ""


def safe_user_mapped_suppliers(user=None):
	"""Boot-safe wrapper for Supplier -> Supplier Users mapping."""
	try:
		return get_user_mapped_suppliers(user)
	except Exception:
		return []


@frappe.whitelist()
def get_user_supplier_preferences():
	"""Whitelisted read of the current user's Supplier Preference mappings."""
	return get_user_preferences()
