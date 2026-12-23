"""Title-aware Link search for the /web SPA.

The SPA's `searchLink` originally queried only the `name` (ID) column
(`frappe.client.get_list` with `name like %txt%`). That breaks for doctypes whose
human-readable label lives in a separate field — e.g. yrp's `Item` is autonamed
`Item-.#####` (so `name` = "Item-00012") while the descriptive name is in
`name1` ("Greige Yarn"). Typing "Greige" matched nothing.

`link_search` mirrors what the Frappe Desk link search does: match the typed text
against `name` AND the doctype's title / search fields, and return both the `name`
(the value a Link stores) and a `label` (what to show the user). It is
meta-driven — it auto-detects the title field from the doctype meta plus a few
yrp/Frappe conventions (`name1`, `item_name`, `<doctype>_name`, `title`) — so it
needs no per-doctype configuration and degrades to a plain name search when there
is no title field.
"""

import json

import frappe
from yrp.attribute_links import value as _attribute_value

# Conventional human-name field names probed for the LABEL when a doctype has no
# explicit title_field (checked against meta.has_field, so unknowns are safe).
# These name a record for a human; `label` was dropped (too generic to be a title).
_LABEL_GUESSES = ("name1", "item_name", "title", "full_name")

# Extra fields every picker matches and shows under each suggestion, by doctype.
# `link_field.field` reads the linked record (a Warehouse's supplier name).
SEARCH_DESCRIPTION_FIELDS = {
	"Warehouse": ("supplier.supplier_name",),
	"SD YRP Lot": ("item",),
}


def _label_field(meta):
	"""The single best field to DISPLAY as the human label, or None → use `name`.

	Label candidates are ONLY real "title" fields: the doctype's title_field, the
	`<doctype>_name` convention (supplier_name, …), then a few human-name guesses.
	`search_fields` are deliberately EXCLUDED here — they broaden matching (below)
	but are often not labels: e.g. Goods Received Note's first search field is
	`against_id`, so using it as the label made every GRN show the WO/PO it was
	received against, which read as "the picker is listing Work Orders, not GRNs".
	When no title field exists, the record's own `name` (e.g. GRN-2026-00008) is
	the correct, identifiable label.
	"""
	cand = []
	if meta.title_field:
		cand.append(meta.title_field)
	cand.append(frappe.scrub(meta.name) + "_name")  # supplier_name, customer_name, …
	cand += list(_LABEL_GUESSES)
	for f in cand:
		if f and f != "name" and meta.has_field(f):
			return f
	return None


def _match_fields(meta, label_field):
	"""Fields (besides name) to match the typed txt against — the label field plus
	the doctype's search_fields, so a record is still findable by its searchable
	attributes (a GRN by its supplier / item / source WO) even though those don't
	label it. De-duplicated; only real fields; never `name`."""
	cand = []
	if label_field:
		cand.append(label_field)
	if meta.search_fields:
		cand += [f.strip() for f in meta.search_fields.split(",") if f.strip()]
	cand += SEARCH_DESCRIPTION_FIELDS.get(meta.name, ())
	seen, out = set(), []
	for f in cand:
		if f and f not in seen and f != "name" and is_searchable_field(meta, f):
			seen.add(f)
			out.append(f)
	return out


def is_searchable_field(meta, path):
	"""A plain field of `meta`, or a readable `link_field.field` on its linked doctype."""
	if "." not in path:
		return meta.has_field(path)
	link_fieldname, target_fieldname = path.split(".", 1)
	link_field = meta.get_field(link_fieldname)
	if not link_field or link_field.fieldtype != "Link" or not link_field.options:
		return False
	target = link_field.options
	if not frappe.get_meta(target).has_field(target_fieldname):
		return False
	return bool(frappe.has_permission(target, "select") or frappe.has_permission(target, "read"))


def get_field_key(path):
	"""Row key of a selected field; linked paths are aliased (supplier.supplier_name → supplier_supplier_name)."""
	return path.replace(".", "_")


def get_select_field(path):
	return f"{path} as {get_field_key(path)}" if "." in path else path


# Filters that already choose between Item templates and variants.
ITEM_SCOPE_FIELDS = {"name", "variant_of", "has_variants"}


def get_item_scope_filters(filters, allow_variants=False):
	"""Item pickers list templates and plain items unless the caller asks for variants or scopes them."""
	if allow_variants and allow_variants not in ("0", "false"):
		return filters
	if isinstance(filters, dict):
		if ITEM_SCOPE_FIELDS & set(filters):
			return filters
		return {**filters, "variant_of": ["is", "not set"]}
	fieldnames = {row[-3] for row in filters if isinstance(row, list | tuple) and len(row) >= 3}
	if ITEM_SCOPE_FIELDS & fieldnames:
		return filters
	return [*filters, ["variant_of", "is", "not set"]]


@frappe.whitelist()
def link_search(
	doctype, txt="", filters=None, page_length=20, match_visible_only=False, allow_variants=False
):
	"""Search `doctype` by name + title/search fields. Returns [{name, label}].

	`filters` (AND) narrow the result set (e.g. attribute_name for Item Attribute
	Value). List-filter pickers set ``match_visible_only`` so typed text is matched
	only against values shown in the menu (name, title and the search-field
	``description``). Form links also match the label field. The `label` is the
	doctype's human title field when it has one, else the `name`; `description`
	joins the search-field values, as Desk shows them under each suggestion.
	Item searches skip variants unless ``allow_variants`` is set or `filters`
	already scope them.
	"""
	if not doctype:
		return []
	filters = _parse_filters(filters)
	if doctype == "Item Attribute Value":
		return _search_item_attribute_values(txt, filters, page_length)
	if doctype == "SD YRP Cutter":
		from essdee_yrp.cutter_filter import search_cutters_for_link

		return search_cutters_for_link(txt, filters, page_length)
	if doctype == "Item":
		filters = get_item_scope_filters(filters, allow_variants)

	meta = frappe.get_meta(doctype)
	label_field = _label_field(meta)
	match_fields = _match_fields(meta, label_field)
	description_fields = [] if doctype == "Supplier" else [field for field in match_fields if field != label_field]
	if match_visible_only:
		match_fields = [label_field] if label_field else []
		match_fields += description_fields
	txt = (txt or "").strip()

	# Fetch name + the label field (when there is a distinct human title).
	fields = ["name"] + ([label_field] if label_field else [])

	# Empty txt → return the top page_length records (Frappe-desk parity): honor
	# the AND `filters` only, no OR text matching, sorted by modified desc. A
	# non-empty txt adds the OR-across name + match fields below.
	or_filters = None
	if txt:
		like = f"%{txt}%"
		or_filters = [["name", "like", like]] + [[f, "like", like] for f in match_fields]
		if doctype == "Supplier":
			address_matches = get_suppliers_matching_address(txt)
			if address_matches:
				or_filters.append(["name", "in", address_matches])

	try:
		page_len = int(page_length or 20)
	except (TypeError, ValueError):
		page_len = 20
	rows = frappe.get_list(
		doctype,
		filters=filters,
		or_filters=or_filters,
		fields=fields + [get_select_field(field) for field in description_fields],
		limit_page_length=page_len,
		order_by="modified desc",
	)
	if txt:
		rows = _exact_matches_first(doctype, txt, filters, fields, page_len, rows, description_fields)
	if doctype == "Supplier":
		return _build_supplier_link_options(rows, label_field)
	return [get_link_option(row, label_field, description_fields) for row in rows]


def _build_supplier_link_options(rows, label_field):
	details = get_supplier_search_details(rows)
	options = []
	for row in rows:
		label = (row.get(label_field) if label_field else None) or row["name"]
		option = {"name": row["name"], "label": label}
		info = details.get(row["name"]) or {}
		parts = [
			value
			for value in (info.get("city"), info.get("gst_state"))
			if value and value not in (label, row["name"])
		]
		description = ", ".join(dict.fromkeys(parts))
		if description:
			option["description"] = description
		options.append(option)
	return options


def get_supplier_search_details(rows_or_names):
	"""Return `{supplier_name: {"city": ..., "gst_state": ...}}` from primary/linked Address."""
	unique_names = []
	seen = set()
	for item in rows_or_names or []:
		name = item.get("name") if isinstance(item, dict) else item
		if name and name not in seen:
			seen.add(name)
			unique_names.append(name)

	if not unique_names:
		return {}

	address_has_gst_state = frappe.get_meta("Address").has_field("gst_state")
	gst_state_select = (
		", TRIM(IFNULL(a.gst_state, '')) AS gst_state" if address_has_gst_state else ", '' AS gst_state"
	)

	details = {name: {"city": "", "gst_state": ""} for name in unique_names}

	primary_rows = frappe.db.sql(
		f"""
		SELECT s.name AS supplier, TRIM(IFNULL(a.city, '')) AS city{gst_state_select}
		FROM `tabSupplier` s
		INNER JOIN `tabAddress` a ON a.name = s.supplier_primary_address
		WHERE s.name IN %(suppliers)s
			AND IFNULL(a.disabled, 0) = 0
		""",
		{"suppliers": unique_names},
		as_dict=True,
	)
	for row in primary_rows:
		entry = details[row["supplier"]]
		if not entry["city"] and row.get("city"):
			entry["city"] = row["city"]
		if not entry["gst_state"] and row.get("gst_state"):
			entry["gst_state"] = row["gst_state"]

	remaining = [name for name in unique_names if not details[name]["city"] or not details[name]["gst_state"]]
	if remaining:
		linked_rows = frappe.db.sql(
			f"""
			SELECT dl.link_name AS supplier, TRIM(IFNULL(a.city, '')) AS city{gst_state_select}
			FROM `tabDynamic Link` dl
			INNER JOIN `tabAddress` a ON a.name = dl.parent
			WHERE dl.parenttype = 'Address'
				AND dl.link_doctype = 'Supplier'
				AND dl.link_name IN %(suppliers)s
				AND IFNULL(a.disabled, 0) = 0
			ORDER BY IFNULL(a.is_primary_address, 0) DESC,
				IFNULL(a.is_shipping_address, 0) DESC,
				a.creation ASC
			""",
			{"suppliers": remaining},
			as_dict=True,
		)
		for row in linked_rows:
			entry = details[row["supplier"]]
			if not entry["city"] and row.get("city"):
				entry["city"] = row["city"]
			if not entry["gst_state"] and row.get("gst_state"):
				entry["gst_state"] = row["gst_state"]

	return details


def get_suppliers_matching_address(txt):
	"""Return Supplier names whose primary or linked non-disabled Address city or GST State matches `txt`."""
	text = (txt or "").strip()
	if not text:
		return []
	address_has_gst_state = frappe.get_meta("Address").has_field("gst_state")
	match_clause = (
		"(a.city LIKE %(like)s OR a.gst_state LIKE %(like)s)" if address_has_gst_state else "a.city LIKE %(like)s"
	)
	rows = frappe.db.sql(
		f"""
		SELECT DISTINCT s.name AS supplier
		FROM `tabSupplier` s
		INNER JOIN `tabAddress` a ON a.name = s.supplier_primary_address
		WHERE IFNULL(a.disabled, 0) = 0
			AND {match_clause}
		UNION
		SELECT DISTINCT dl.link_name AS supplier
		FROM `tabDynamic Link` dl
		INNER JOIN `tabAddress` a ON a.name = dl.parent
		WHERE dl.parenttype = 'Address'
			AND dl.link_doctype = 'Supplier'
			AND IFNULL(a.disabled, 0) = 0
			AND {match_clause}
		""",
		{"like": f"%{text}%"},
		as_dict=True,
	)
	return [row["supplier"] for row in rows if row.get("supplier")]


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def supplier_query(
	doctype,
	txt,
	searchfield,
	start,
	page_len,
	filters,
	as_dict=False,
	reference_doctype=None,
	ignore_user_permissions=False,
	link_fieldname=None,
):
	"""Standard Desk query for Supplier showing the supplier's town/city and GST State under its name."""
	meta = frappe.get_meta("Supplier")
	query_filters = []
	include_disabled = False
	if isinstance(filters, dict):
		filters_copy = dict(filters)
		if filters_copy.pop("include_disabled", 0) == 1:
			include_disabled = True
		for key, value in filters_copy.items():
			if isinstance(value, list | tuple) and len(value) >= 2:
				query_filters.append(["Supplier", key, value[0], value[1]])
			else:
				query_filters.append(["Supplier", key, "=", value])
	elif isinstance(filters, list | tuple):
		query_filters = list(filters)

	has_disabled_filter = any(
		isinstance(item, list | tuple) and len(item) >= 3 and item[-3] == "disabled"
		for item in query_filters
	)
	if not include_disabled and not has_disabled_filter and meta.has_field("disabled"):
		query_filters.append(["Supplier", "disabled", "!=", 1])

	text = (txt or "").strip()
	or_filters = None
	if text:
		like = f"%{text}%"
		or_filters = [["Supplier", "name", "like", like]]
		for fieldname in ("supplier_name", "alias", "supplier_group"):
			if meta.has_field(fieldname):
				or_filters.append(["Supplier", fieldname, "like", like])
		address_matches = get_suppliers_matching_address(text)
		if address_matches:
			or_filters.append(["Supplier", "name", "in", address_matches])

	rows = frappe.get_list(
		"Supplier",
		filters=query_filters,
		or_filters=or_filters,
		fields=["name", "supplier_name"],
		limit_start=start,
		limit_page_length=page_len,
		order_by="idx desc, modified desc, name asc",
		ignore_user_permissions=ignore_user_permissions,
		reference_doctype=reference_doctype,
	)
	details = get_supplier_search_details(rows)
	if as_dict:
		return [
			{
				"name": row["name"],
				"supplier_name": row.get("supplier_name") or row["name"],
				"city": (details.get(row["name"]) or {}).get("city", ""),
				"gst_state": (details.get(row["name"]) or {}).get("gst_state", ""),
			}
			for row in rows
		]

	results = []
	for row in rows:
		name = row["name"]
		supplier_name = row.get("supplier_name") or name
		info = details.get(name) or {}
		extras = [value for value in (info.get("city"), info.get("gst_state")) if value]
		if meta.show_title_field_in_link or supplier_name != name:
			results.append((name, supplier_name, *extras))
		else:
			results.append((name, *extras))
	return results


def get_link_option(row, label_field, description_fields):
	"""One suggestion: the stored `name`, its `label`, and a search-field `description`."""
	label = (row.get(label_field) if label_field else None) or row["name"]
	option = {"name": row["name"], "label": label}
	keys = [get_field_key(field) for field in description_fields]
	values = [str(row.get(key)).strip() for key in keys if str(row.get(key) or "").strip()]
	description = ", ".join(value for value in values if value not in (label, row["name"]))
	if description:
		option["description"] = description
	return option


def _parse_filters(filters):
	if isinstance(filters, str):
		try:
			filters = json.loads(filters)
		except (TypeError, ValueError):
			return {}
	return filters or {}


def _exact_matches_first(doctype, text, filters, fields, page_length, rows, extra_fields=()):
	# Equality uses the same case-insensitive collation as the regular search.
	exact = frappe.get_list(
		doctype,
		filters=filters,
		or_filters=[[fieldname, "=", text] for fieldname in fields],
		fields=[*fields, *(get_select_field(field) for field in extra_fields)],
		limit_page_length=page_length,
		order_by="modified desc",
	)
	if not exact:
		return rows
	combined = list({row["name"]: row for row in [*exact, *rows]}.values())
	return combined[:page_length] if page_length > 0 else combined


@frappe.whitelist()
def linked_document_search(
	doctype,
	link_doctype,
	link_name,
	txt="",
	page_length=20,
):
	"""Search Address/Contact records linked to one selected document.

	Addresses and Contacts are connected through Dynamic Link child rows, so a
	regular Link filter cannot express the Desk query.  Resolve the relationship
	server-side, then intersect it through ``get_list`` so normal read permission
	and user permissions still apply to the returned records.
	"""
	if doctype not in {"Address", "Contact"} or not link_doctype or not link_name:
		return []
	if not frappe.has_permission(doctype, ptype="read") or not frappe.has_permission(
		link_doctype, ptype="read"
	):
		return []

	linked_names = frappe.get_all(
		"Dynamic Link",
		filters={
			"parenttype": doctype,
			"link_doctype": link_doctype,
			"link_name": link_name,
		},
		pluck="parent",
		limit_page_length=0,
	)
	linked_names = list(dict.fromkeys(linked_names))
	if not linked_names:
		return []

	meta = frappe.get_meta(doctype)
	label_field = _label_field(meta)
	match_fields = _match_fields(meta, label_field)
	text = (txt or "").strip()
	or_filters = None
	if text:
		like = f"%{text}%"
		or_filters = [["name", "like", like]] + [
			[fieldname, "like", like] for fieldname in match_fields
		]
	try:
		page_len = max(1, int(page_length or 20))
	except (TypeError, ValueError):
		page_len = 20
	rows = frappe.get_list(
		doctype,
		filters={"name": ["in", linked_names], **({"disabled": 0} if doctype == "Address" else {})},
		or_filters=or_filters,
		fields=["name"] + ([label_field] if label_field else []),
		limit_page_length=page_len,
		order_by="modified desc",
	)
	return [
		{
			"name": row.name,
			"label": (row.get(label_field) if label_field else None) or row.name,
		}
		for row in rows
	]


def _search_item_attribute_values(txt, filters, page_length):
	"""Expose ERPNext's child-table attribute values as picker values.

	YRP business fields store the selected value as Data, while the canonical
	values now live under the standard Item Attribute document. Keeping this
	adapter in the search boundary lets existing form components use the same
	``[{name, label}]`` contract without pretending the child rows are standalone
	linkable documents.
	"""
	attribute = filters.get("attribute_name") or filters.get("parent")
	if not attribute or not frappe.db.exists("Item Attribute", attribute):
		return []
	frappe.get_doc("Item Attribute", attribute).check_permission("read")
	try:
		page_len = max(1, int(page_length or 20))
	except (TypeError, ValueError):
		page_len = 20
	needle = (txt or "").strip().casefold()
	values = [
		_attribute_value(row.attribute_value)
		for row in frappe.get_all(
			"Item Attribute Value",
			filters={
				"parent": attribute,
				"parenttype": "Item Attribute",
				"parentfield": "item_attribute_values",
			},
			fields=["attribute_value", "idx"],
			order_by="idx asc",
		)
		if _attribute_value(row.attribute_value)
		and (not needle or needle in _attribute_value(row.attribute_value).casefold())
	]
	values.sort(key=lambda value: value.casefold() != needle)
	return [{"name": value, "label": value} for value in values[:page_len]]
