import json
import os
from contextlib import contextmanager
from unittest import TestCase
from unittest.mock import patch

import frappe

from essdee_yrp import hooks
from essdee_yrp.api.print import get_desk_print_formats
from essdee_yrp.essdee_yrp.doctype.sd_yrp_grn_rework_item import sd_yrp_grn_rework_item as rework_items

FORMATS = {
	"essdee_rework_print": "Essdee Rework Print",
	"essdee_reworked_print": "Essdee Reworked Print",
}
FORMAT_DIR = os.path.join(os.path.dirname(__file__), "essdee_yrp", "print_format")


def rework_source():
	return frappe._dict(
		name="RW-1",
		grn_number="GRN-1",
		lot="LOT-1",
		item="TSHIRT",
		warehouse="WH-1",
		creation="2026-10-01 09:00:00",
		grn_rework_item_details=[
			frappe._dict(
				name="d1",
				item_variant="V-S",
				received_type="Oil Mark",
				quantity=5,
				reworked=2,
				rejection=1,
				completed=1,
				uom="Nos",
				set_combination="{}",
			),
			frappe._dict(
				name="d2",
				item_variant="V-M",
				received_type="Oil Mark",
				quantity=4,
				reworked=4,
				rejection=0,
				completed=1,
				uom="Nos",
				set_combination="{}",
			),
		],
		check_permission=lambda _ptype: None,
	)


def rework_row(name, variant):
	return frappe._dict(
		name=name,
		item_variant=variant,
		received_type="Oil Mark",
		quantity=1,
		reworked=0,
		rejection=0,
		completed=0,
		uom="Nos",
		set_combination="{}",
	)


def mistake_source(name, received_type, colour="Red", creation="2026-10-01 09:00:00"):
	row = rework_row(f"{name}-d1", "V-S")
	row.update(received_type=received_type, quantity=2)
	if colour != "Red":
		row.item_variant = f"{colour}:V-S"
	return frappe._dict(
		rework_source(), name=name, creation=creation, completed=0, grn_rework_item_details=[row]
	)


def variant_attrs(variant):
	colour, _separator, variant = variant.rpartition(":")
	return {"Colour": colour or "Red", "Size": variant.split("-", 1)[1]}


@contextmanager
def patched_rework(source, mapped_sizes=("S", "M", "L", "XL")):
	sources = source if isinstance(source, list) else [source]
	with (
		patch.object(frappe, "has_permission", return_value=True),
		patch.object(rework_items, "get_rework_sources", return_value=sources),
		patch.object(
			rework_items.attribute_db,
			"get_cached_value",
			side_effect=lambda doctype, _name, fields: (
				"IPD" if doctype == "SD YRP Lot" else ("Colour", "Size", 0, None)
			),
		),
		patch.object(
			rework_items,
			"get_variant_attr_details",
			side_effect=variant_attrs,
		),
		patch(
			"essdee_yrp.finishing.views.get_attribute_details",
			return_value={"primary_attribute_values": list(mapped_sizes)},
		),
	):
		yield


class TestFinishingReworkPrints(TestCase):
	def test_rework_sizes_follow_item_mapping_order(self):
		source = rework_source()
		source.grn_rework_item_details = [
			rework_row("d1", "V-XL"),
			rework_row("d2", "V-L"),
			rework_row("d3", "V-S"),
			rework_row("d4", "V-M"),
		]
		with patched_rework(source):
			data = rework_items.get_rework_items()
		items = data["report_detail"]["RW-1"]["rework_detail"]["Oil Mark-Red"]["items"]
		self.assertEqual([row["Size"] for row in items], ["S", "M", "L", "XL"])

	def test_completed_parent_is_hidden_from_pending_rework(self):
		source = rework_source()
		source.completed = 1
		source.grn_rework_item_details = [rework_row("d1", "V-S")]
		with patched_rework(source):
			pending = rework_items.get_rework_items()
			reworked = rework_items.get_rework_items(show_reworked=1)
		self.assertNotIn("RW-1", pending["report_detail"])
		self.assertIn("RW-1", reworked["report_detail"])

	def test_formats_are_standard_grn_formats(self):
		for folder, name in FORMATS.items():
			with self.subTest(name=name):
				with open(os.path.join(FORMAT_DIR, folder, f"{folder}.json")) as handle:
					data = json.load(handle)
				self.assertEqual(
					(data["name"], data["doc_type"], data["standard"], data["module"]),
					(name, "YRP Goods Received Note", "Yes", "Essdee YRP"),
				)
				self.assertIn("get_rework_items(None, None, None, doc.name,", data["format_data"])

	def test_formats_are_registered_for_grn_printing(self):
		rows = []
		for folder in FORMATS:
			with open(os.path.join(FORMAT_DIR, folder, f"{folder}.json")) as handle:
				rows.append(json.load(handle))
		with (
			patch.object(frappe, "get_all", return_value=rows),
			patch.object(frappe, "get_meta", return_value=frappe._dict(default_print_format="")),
			patch.object(frappe.db, "get_single_value", return_value=0),
		):
			self.assertEqual(
				get_desk_print_formats("YRP Goods Received Note"),
				["Standard", *sorted(FORMATS.values(), key=str.casefold, reverse=True)],
			)

	def test_rework_items_is_a_jinja_method(self):
		self.assertIn(
			"essdee_yrp.essdee_yrp.doctype.sd_yrp_grn_rework_item.sd_yrp_grn_rework_item.get_rework_items",
			hooks.jinja["methods"],
		)

	def test_rework_items_report_reworked_totals_like_frappe_15(self):
		with patched_rework(rework_source()):
			data, series = rework_items.get_rework_items(grn_number="GRN-1", show_reworked=1)
		detail = data["report_detail"]["RW-1"]
		self.assertEqual(series, "RW-1")
		self.assertEqual((detail["reworked_detail"], detail["total_reworked"]), ({"Oil Mark": 6}, 6))
		self.assertEqual((data["total_reworked_detail"], data["total_reworked"]), ({"Oil Mark": 6}, 6))

	def test_formats_render_for_a_grn_with_rework(self):
		grn = frappe.db.get_value("SD YRP GRN Rework Item", {"completed": 0}, "grn_number")
		if not grn or not frappe.db.exists("Print Format", "Essdee Rework Print"):
			self.skipTest("No pending rework GRN or format not synced on this site")
		html = frappe.get_print("YRP Goods Received Note", grn, "Essdee Rework Print", no_letterhead=1)
		self.assertIn("GRN Rework Item - RW-", html)
		self.assertIn("DIRECTLY OK PCS", html)

	def test_each_rework_prints_its_own_number(self):
		grns = frappe.db.sql(
			"""SELECT grn_number FROM `tabSD YRP GRN Rework Item` WHERE completed = 0
			GROUP BY grn_number HAVING COUNT(*) > 1 LIMIT 1"""
		)
		if not grns or not frappe.db.exists("Print Format", "Essdee Rework Print"):
			self.skipTest("No GRN with several pending reworks or format not synced on this site")
		grn = grns[0][0]
		series = list(rework_items.get_rework_items(grn_number=grn)[0]["report_detail"])
		self.assertGreater(len(series), 1)
		every = frappe.get_print("YRP Goods Received Note", grn, "Essdee Rework Print", no_letterhead=1)
		try:
			frappe.form_dict.rework = series[1]
			chosen = frappe.get_print("YRP Goods Received Note", grn, "Essdee Rework Print", no_letterhead=1)
		finally:
			frappe.form_dict.pop("rework", None)
		self.assertEqual(chosen.count("GRN Rework Item - RW-"), 1)
		self.assertIn(f"GRN Rework Item - {series[1]}", chosen)
		self.assertEqual(every.count("GRN Rework Item - RW-"), len(series))

	def test_mistake_types_of_one_grn_colour_show_as_one_row(self):
		# Newest first, as get_rework_sources orders them; RW-1 is the oldest series.
		sources = [
			mistake_source("RW-3", "Printing Mistake"),
			mistake_source("RW-2", "Oil Mark"),
			mistake_source("RW-1", "Adas"),
		]
		with patched_rework(sources):
			data = rework_items.get_rework_items()
			printed, series = rework_items.get_rework_items(grn_number="GRN-1")
		self.assertEqual(list(data["report_detail"]), ["RW-1"])
		detail = data["report_detail"]["RW-1"]
		self.assertEqual(detail["types"], {"Adas": 2, "Oil Mark": 2, "Printing Mistake": 2})
		self.assertEqual(detail["total"], 6)
		self.assertEqual(list(detail["rework_detail"]), ["Adas-Red", "Oil Mark-Red", "Printing Mistake-Red"])
		self.assertEqual((series, list(printed["report_detail"])), ("RW-1", ["RW-1"]))

	def test_other_colours_and_repeated_mistakes_stay_separate_rows(self):
		sources = [
			mistake_source("RW-3", "Oil Mark"),
			mistake_source("RW-2", "Oil Mark", colour="Blue"),
			mistake_source("RW-1", "Oil Mark"),
		]
		with patched_rework(sources):
			data = rework_items.get_rework_items()
		self.assertEqual(list(data["report_detail"]), ["RW-3", "RW-2", "RW-1"])

	def test_date_range_filters_by_grn_posting_date(self):
		with (
			patch.object(frappe, "get_all", return_value=["GRN-1"]) as grns,
			patch.object(frappe, "has_permission", return_value=True),
			patch.object(rework_items, "get_rework_sources", return_value=[]) as sources,
		):
			rework_items.get_rework_items(lot="LOT-1", from_date="2026-12-01", to_date="2026-12-07")
		grns.assert_called_once_with(
			"YRP Goods Received Note",
			filters={"posting_date": ["between", ["2026-12-01", "2026-12-07"]]},
			pluck="name",
		)
		sources.assert_called_once_with([["lot", "=", "LOT-1"], ["grn_number", "in", ["GRN-1"]]])

	def test_date_range_without_grns_returns_no_rows(self):
		with (
			patch.object(frappe, "get_all", return_value=[]),
			patch.object(frappe, "has_permission", return_value=True),
			patch.object(rework_items, "get_rework_sources") as sources,
		):
			data = rework_items.get_rework_items(from_date="2026-12-01")
		sources.assert_not_called()
		self.assertEqual(data["report_detail"], {})
