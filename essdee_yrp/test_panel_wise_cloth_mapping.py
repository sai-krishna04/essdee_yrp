# Copyright (c) 2026, Essdee and contributors
# For license information, please see license.txt

from pathlib import Path
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from essdee_yrp import panel_wise_cloth_mapping
from essdee_yrp.panel_wise_cloth_mapping import (
	_merge_saved_matrix,
	expand_panel_wise_cloth_mapping_matrix,
	get_cloth_matrix_context,
)
from essdee_yrp.panel_wise_consumption import get_permitted_ipd


def _context():
	return {
		"attributes": ["Panel", "Colour"],
		"panel_attribute": "Panel",
		"packing_attribute": "Colour",
		"other_attributes": [],
		"cloth_options": ["Main Fabric", "Rib"],
		"uses_panel": True,
		"uses_packing": True,
		"consumption": {
			"panel_values": ["Front", "Back"],
			"panel_packing_values": {
				"Front": ["Black"],
				"Back": ["Black"],
			},
			"source_packing_values": ["Black"],
		},
	}


def _matrix(cloth="Main Fabric"):
	return {
		"attributes": ["Panel", "Colour"],
		"panels": [
			{
				"group_id": "Front\x1fBack",
				"panel_value": "Front + Back",
				"panel_values": ["Front", "Back"],
				"packing_values": ["Black"],
				"rows": [
					{
						"attribute_values": {},
						"values": {"Black": {"cloth": cloth}},
					}
				],
			}
		],
	}


def _set_item_consumption():
	return {
		"primary_attribute": "Size",
		"panel_attribute": "Panel",
		"packing_attribute": "Colour",
		"primary_values": ["S"],
		"panel_values": ["Front", "Leg"],
		"panel_packing_values": {"Front": ["Black"], "Leg": ["Black"]},
		"source_packing_values": ["Black"],
		"set_item_attribute": "Part",
		"panel_part": {"Front": "Top", "Leg": "Bottom"},
	}


def _set_item_cloth_context(cloth_attributes):
	doc = frappe._dict(
		cloth_attributes=[frappe._dict(attribute=attribute) for attribute in cloth_attributes],
		cloth_detail=[frappe._dict(name1="Main Fabric", cloth="Jersey")],
	)
	with patch.object(panel_wise_cloth_mapping, "get_matrix_context", return_value=_set_item_consumption()):
		return get_cloth_matrix_context(doc)


class TestSetItemClothMapping(FrappeTestCase):
	def test_part_follows_the_panel_instead_of_adding_rows(self):
		context = _set_item_cloth_context(["Panel", "Part"])
		self.assertEqual(context["other_attributes"], [])
		self.assertEqual(context["set_item_attribute"], "Part")

	def test_default_cloth_attributes_include_the_part(self):
		context = _set_item_cloth_context([])
		self.assertEqual(context["attributes"], ["Panel", "Colour", "Part"])

	def test_expanded_cloth_rows_carry_the_panel_part(self):
		context = _set_item_cloth_context(["Panel", "Part"])
		matrix = {
			"attributes": ["Panel", "Part"],
			"panels": [
				{
					"panel_values": [panel],
					"rows": [{"attribute_values": {}, "values": {"__single__": {"cloth": "Main Fabric"}}}],
				}
				for panel in ("Front", "Leg")
			],
		}
		expanded = expand_panel_wise_cloth_mapping_matrix(matrix, context)
		self.assertEqual(
			expanded["items"],
			[
				{"Panel": "Front", "Part": "Top", "Cloth": "Main Fabric"},
				{"Panel": "Leg", "Part": "Bottom", "Cloth": "Main Fabric"},
			],
		)


class TestPanelWiseClothMapping(FrappeTestCase):
	def test_matrix_endpoint_rejects_non_ipd_form_data(self):
		with self.assertRaisesRegex(frappe.ValidationError, "Only Item Production Detail"):
			get_permitted_ipd({"doctype": "User", "name": "Administrator"})

	def test_desk_renderer_and_server_sync_are_wired(self):
		app_path = Path(frappe.get_app_path("essdee_yrp"))
		source = (app_path / "public/js/item_production_detail.js").read_text(encoding="utf-8")
		plugins = (app_path / "public/js/vue_plugins.js").read_text(encoding="utf-8")
		validations = (app_path / "ipd_validations.py").read_text(encoding="utf-8")
		self.assertIn("render_panel_wise_cloth_mapping", source)
		self.assertIn("panel_wise_cloth_mapping.get_panel_wise_cloth_mapping_matrix", source)
		self.assertIn("await frm.trigger('make_hide_and_unhide_tabs')", source)
		self.assertIn("await frm.trigger('make_cutting_combination')", source)
		self.assertIn("PanelWiseClothMappingMatrix", plugins)
		self.assertIn("sync_panel_wise_cloth_mapping_matrix(doc)", validations)

	def test_group_cloth_is_expanded_to_each_panel(self):
		expanded = expand_panel_wise_cloth_mapping_matrix(_matrix(), _context())
		self.assertEqual(
			expanded["items"],
			[
				{"Panel": "Front", "Colour": "Black", "Cloth": "Main Fabric"},
				{"Panel": "Back", "Colour": "Black", "Cloth": "Main Fabric"},
			],
		)

	def test_blank_cloth_cell_is_allowed_in_draft(self):
		expanded = expand_panel_wise_cloth_mapping_matrix(_matrix(cloth=None), _context())
		self.assertEqual(expanded["items"], [])

	def test_invalid_cloth_label_is_rejected(self):
		with self.assertRaisesRegex(frappe.ValidationError, "Invalid Cloth label"):
			expand_panel_wise_cloth_mapping_matrix(_matrix(cloth="Unknown Fabric"), _context())

	def test_saved_single_panels_are_preserved_when_they_are_grouped(self):
		target = _matrix(cloth=None)
		saved = {
			"attributes": ["Panel", "Colour"],
			"panels": [
				{
					"panel_values": [panel],
					"rows": [
						{
							"attribute_values": {},
							"values": {"Black": {"cloth": "Main Fabric"}},
						}
					],
				}
				for panel in ("Front", "Back")
			],
		}

		_merge_saved_matrix(target, saved, _context())

		self.assertEqual(
			target["panels"][0]["rows"][0]["values"]["Black"]["cloth"],
			"Main Fabric",
		)


class TestClothNameSpaces(FrappeTestCase):
	def test_cloth_options_ignore_stray_spaces(self):
		doc = frappe._dict(
			cloth_attributes=[frappe._dict(attribute="Panel")],
			cloth_detail=[frappe._dict(name1="MAIN FABRIC ", cloth="Jersey")],
		)
		with patch.object(
			panel_wise_cloth_mapping, "get_matrix_context", return_value=_set_item_consumption()
		):
			context = get_cloth_matrix_context(doc)
		self.assertEqual(context["cloth_options"], ["MAIN FABRIC"])

	def test_spaced_cloth_cell_still_validates(self):
		context = {**_context(), "cloth_options": ["MAIN FABRIC"]}
		expanded = expand_panel_wise_cloth_mapping_matrix(_matrix(" MAIN FABRIC "), context)
		self.assertEqual({item["Cloth"] for item in expanded["items"]}, {"MAIN FABRIC"})

	def test_save_strips_cloth_names_and_their_references(self):
		from essdee_yrp.ipd_validations import strip_cloth_names

		doc = frappe.new_doc("YRP Item Production Detail")
		doc.append("cloth_detail", {"name1": " MAIN FABRIC ", "cloth": "Jersey"})
		doc.cutting_cloths_json = {
			"select_list": ["MAIN FABRIC "],
			"items": [{"Panel": "Front", "Cloth": "MAIN FABRIC "}],
		}
		doc.stiching_accessory_json = {
			"select_list": ["MAIN FABRIC "],
			"items": [{"cloth_type": "MAIN FABRIC "}],
		}
		doc.panel_wise_cloth_mapping_json = {**_matrix("MAIN FABRIC "), "cloth_options": ["MAIN FABRIC "]}
		strip_cloth_names(doc)
		self.assertEqual(doc.cloth_detail[0].name1, "MAIN FABRIC")
		self.assertEqual(doc.cutting_cloths_json["select_list"], ["MAIN FABRIC"])
		self.assertEqual(doc.cutting_cloths_json["items"][0]["Cloth"], "MAIN FABRIC")
		self.assertEqual(doc.stiching_accessory_json["select_list"], ["MAIN FABRIC"])
		self.assertEqual(doc.stiching_accessory_json["items"][0]["cloth_type"], "MAIN FABRIC")
		mapping = doc.panel_wise_cloth_mapping_json
		self.assertEqual(mapping["cloth_options"], ["MAIN FABRIC"])
		self.assertEqual(mapping["panels"][0]["rows"][0]["values"]["Black"]["cloth"], "MAIN FABRIC")
		context = {**_context(), "cloth_options": ["MAIN FABRIC"]}
		self.assertTrue(expand_panel_wise_cloth_mapping_matrix(mapping, context)["items"])
