import json
import os

import frappe
from frappe import _

MRP_SETTINGS_DOCTYPE = "SD YRP MRP Settings"
ACTION_SETTING_FIELD = "supplier_bill_i2a_action"
CONFIG_PATH = os.path.join("..", "i2a_config", "supplier_bill_extraction.json")


def get_action_name() -> str:
	"""The I2A Action that reads supplier bills, set in MRP Settings."""
	action = frappe.db.get_single_value(MRP_SETTINGS_DOCTYPE, ACTION_SETTING_FIELD)
	if not action:
		frappe.throw(_("Set Supplier Bill I2A Action in MRP Settings."))
	return action


def load_config() -> dict:
	path = os.path.abspath(os.path.join(frappe.get_app_path("essdee_yrp"), CONFIG_PATH))
	with open(path) as handle:
		return json.load(handle)


def _public(values: dict) -> dict:
	return {key: value for key, value in values.items() if not key.startswith("_")}


def deploy_supplier_bill_config() -> list[str]:
	"""Idempotent setup from i2a_config/supplier_bill_extraction.json, like essdee's deploy_lr_config.

	bench --site <site> execute essdee_yrp.supplier_bill.i2a.deploy_supplier_bill_config
	"""
	config = load_config()
	log = []
	for account in map(_public, config.get("ai_provider_accounts", [])):
		if frappe.db.exists("AI Provider Account", account["account_name"]):
			log.append(f"AI Provider Account exists (kept key): {account['account_name']}")
			continue
		frappe.get_doc(account).insert(ignore_permissions=True)
		log.append(f"AI Provider Account created (PASTE API KEY IN DESK): {account['account_name']}")
	for model in map(_public, config.get("ai_models", [])):
		if frappe.db.exists("AI Model", model["model_label"]):
			log.append(f"AI Model exists (kept): {model['model_label']}")
			continue
		frappe.get_doc(model).insert(ignore_permissions=True)
		log.append(f"AI Model created: {model['model_label']}")

	action = _public(config["i2a_action"])
	action["output_schema"] = json.dumps(action["output_schema"], indent=1)
	name = action["action_name"]
	if frappe.db.exists("I2A Action", name):
		doc = frappe.get_doc("I2A Action", name)
		doc.update(action)
		doc.save(ignore_permissions=True)
		log.append(f"I2A Action updated: {name}")
	else:
		frappe.get_doc(action).insert(ignore_permissions=True)
		log.append(f"I2A Action created: {name}")

	frappe.db.set_single_value(MRP_SETTINGS_DOCTYPE, ACTION_SETTING_FIELD, name)
	log.append(f"MRP Settings.{ACTION_SETTING_FIELD} = {name}")
	return log
