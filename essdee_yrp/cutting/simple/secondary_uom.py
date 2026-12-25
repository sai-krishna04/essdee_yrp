"""Manage Stock Secondary UOM helpers shared across Simple Cutting & Compacting."""

import frappe
from frappe.utils import flt, now_datetime

from essdee_yrp.secondary_uom.ledger import get_secondary_balance
from essdee_yrp.secondary_uom.rule import (
	clean_secondary_quantities,
	get_variant_secondary_uoms,
	normalize_secondary_quantities,
	set_secondary_quantities,
)

QTY_PRECISION = 3


def get_managed_secondary_rule(item_variant):
	"""Secondary UOM rule dict ONLY when `item_variant` (for its stage) has Manage Stock UOM(s), else None."""
	if not item_variant:
		return None
	rule = get_variant_secondary_uoms(item_variant)
	if not rule or not rule.mandatory:
		return None
	mandatory = list(rule.mandatory)
	return {
		"uoms": mandatory,
		"mandatory": mandatory,
		"default": None,
		"primary": mandatory[0],
	}


def get_bucket_secondary_balances(item_variant, warehouse, *, lot=None, received_type=None, at=None, extra_dimensions=None):
	"""Live Manage Stock secondary balances `[{uom, qty}]` for a stock bucket, or [] when not managed."""
	rule = get_managed_secondary_rule(item_variant)
	if not rule or not warehouse:
		return []
	timestamp = at or now_datetime()
	base = {
		"item": item_variant,
		"warehouse": warehouse,
		**({"lot": lot} if lot else {}),
		**({"received_type": received_type} if received_type else {}),
		**(extra_dimensions or {}),
	}
	return [
		{
			"uom": uom,
			"qty": max(flt(get_secondary_balance(frappe._dict(base, secondary_uom=uom), timestamp), QTY_PRECISION), 0.0),
		}
		for uom in rule["mandatory"]
	]


def format_secondary_entries(entries):
	"""Human-readable secondary quantities like '3 Roll · 2 Bag', or '' when empty/all-zero."""
	parts = []
	for entry in entries or []:
		qty = flt(entry.get("qty"), QTY_PRECISION)
		uom = (entry.get("uom") or "").strip()
		if qty > 0 and uom:
			parts.append(f"{qty:g} {uom}")
	return " · ".join(parts)


def sum_secondary_entries(entries_list):
	"""Sum multiple `[{uom, qty}]` lists per UOM while preserving UOM order."""
	totals = {}
	for entries in entries_list or []:
		for entry in entries or []:
			uom = (entry.get("uom") or "").strip()
			if not uom:
				continue
			totals[uom] = flt(totals.get(uom, 0.0) + flt(entry.get("qty")), QTY_PRECISION)
	return [{"uom": uom, "qty": qty} for uom, qty in totals.items()]


def extract_managed_secondary_entries(raw_entries, item_variant):
	"""Parse and normalize browser-sent secondary quantities ONLY when `item_variant` has Manage Stock UOM(s)."""
	if not item_variant or not raw_entries:
		return []
	rule = get_variant_secondary_uoms(item_variant)
	if not rule or not rule.mandatory:
		return []
	cleaned = frappe.parse_json(clean_secondary_quantities(raw_entries))
	normalized = normalize_secondary_quantities(cleaned, rule)
	return [entry for entry in normalized if flt(entry.get("qty")) > 0]


def get_secondary_rule(item_variant):
	"""Secondary UOM rule dict when `item_variant` has any Secondary UOM (Manage Stock or optional Default), else None."""
	if not item_variant:
		return None
	rule = get_variant_secondary_uoms(item_variant)
	if not rule or not rule.uoms:
		return None
	return rule.as_dict()


def extract_secondary_entries(raw_entries, item_variant):
	"""Parse and normalize browser-sent secondary quantities for any configured Secondary UOM (Manage Stock or Default)."""
	if not item_variant or not raw_entries:
		return []
	rule = get_variant_secondary_uoms(item_variant)
	if not rule or not rule.uoms:
		return []
	cleaned = frappe.parse_json(clean_secondary_quantities(raw_entries))
	normalized = normalize_secondary_quantities(cleaned, rule)
	return [entry for entry in normalized if flt(entry.get("qty")) > 0]


def apply_secondary_to_row(row, raw_entries, item_variant):
	"""Write configured secondary quantities (Manage Stock or optional Default) onto a transaction row dict when entered."""
	entries = extract_secondary_entries(raw_entries, item_variant)
	if entries:
		set_secondary_quantities(row, entries)
	return entries


def apply_managed_secondary_to_row(row, raw_entries, item_variant):
	"""Write Manage Stock secondary quantities onto a transaction row dict when entered."""
	entries = extract_managed_secondary_entries(raw_entries, item_variant)
	if entries:
		set_secondary_quantities(row, entries)
	return entries
