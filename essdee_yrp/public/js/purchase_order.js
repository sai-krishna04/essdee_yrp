function setup_purchase_order_approval_actions(frm) {
	if (
		!frm.doc.is_yrp_managed ||
		frm.doc.docstatus !== 0 ||
		frm.doc.status !== "Pending Approval" ||
		frm.is_new()
	) {
		return;
	}

	const isSystemManager = frappe.user.has_role("System Manager");
	if (!isSystemManager) {
		frm.page.btn_primary.hide();
	}

	frappe.call({
		method: "essdee_yrp.purchase_order_approval.get_purchase_order_approval_state",
		args: { name: frm.doc.name },
		callback(response) {
			const state = response.message || {};
			if (
				frappe.perm.has_perm("Purchase Order", 0, "create") &&
				state.can_send_request
			) {
				frm.add_custom_button(__("Send Request"), () => {
					frappe.call({
						method: "essdee_yrp.purchase_order_approval.send_purchase_order_request",
						args: { name: frm.doc.name },
						freeze: true,
						callback(sendResponse) {
							const result = sendResponse.message || {};
							if (result.status === "Error") {
								frappe.msgprint(result.error || __("Unable to send the Telegram request."));
							}
							frm.reload_doc();
						},
					});
				});
			}

			if (!isSystemManager) {
				return;
			}
			frm.add_custom_button(__("Approve PO"), () => {
				frappe.confirm(__("Approve and submit this Purchase Order?"), () => {
					frappe.call({
						method: "essdee_yrp.purchase_order_approval.approve_purchase_order",
						args: { name: frm.doc.name },
						freeze: true,
						callback() { frm.reload_doc(); },
					});
				});
			});
			frm.add_custom_button(__("Reject PO"), () => {
				frappe.confirm(__("Reject this Purchase Order request?"), () => {
					frappe.call({
						method: "essdee_yrp.purchase_order_approval.reject_purchase_order",
						args: { name: frm.doc.name },
						freeze: true,
						callback() { frm.reload_doc(); },
					});
				});
			});
		},
	});
}

/** Replace Set Target Warehouse with the delivery location's only enabled Warehouse, else clear it. */
async function fill_purchase_order_delivery_warehouse(frm) {
	if (!frm.doc.is_yrp_managed) return;
	const location = frm.doc.default_delivery_location;
	let warehouse = "";
	if (location) {
		const response = await frappe.call({
			method: "essdee_yrp.api.supplier_warehouse.get_single_location_options",
			args: { supplier: location },
		});
		if (frm.doc.default_delivery_location !== location) return;
		warehouse = response?.message?.warehouse || "";
	}
	if ((frm.doc.set_warehouse || "") !== warehouse) await frm.set_value("set_warehouse", warehouse);
}

frappe.ui.form.on("Purchase Order", {
	default_delivery_location(frm) {
		return fill_purchase_order_delivery_warehouse(frm);
	},

	refresh(frm) {
		if (!frm.doc.is_yrp_managed) {
			return;
		}
		setup_purchase_order_approval_actions(frm);
		setup_purchase_order_production_order_actions(frm);
		if (frm.fields_dict.sd_lot) {
			frm.set_df_property("sd_lot", "read_only", frm.doc.docstatus === 1 ? 1 : 0);
		}
		if (frm.doc.docstatus === 1 && frm.doc.open_status === "Open") {
			frm.add_custom_button(__("Manage Linked Lots"), () => manage_linked_lots(frm));
		}
		essdee_yrp.add_send_sms_button(frm, {
			hidden_statuses: ["Closed", "Cancelled", "Partially Cancelled"],
		});
		essdee_yrp.add_send_whatsapp_button(frm, {
			hidden_statuses: ["Closed", "Cancelled", "Partially Cancelled"],
		});
	},
});

function manage_linked_lots(frm) {
	frappe.call({
		method: "essdee_yrp.purchase_order_lots.get_purchase_order_lots",
		args: { purchase_order: frm.doc.name },
		callback(r) {
			const current = r.message || [];
			const dialog = new frappe.ui.Dialog({
				title: __("Manage Linked Lots"),
				fields: [
					{
						fieldname: "lots",
						fieldtype: "Table MultiSelect",
						label: __("Lots"),
						options: "SD YRP Lot MultiSelect",
						get_data(txt) {
							return frappe.db.get_link_options("SD YRP Lot", txt);
						},
					},
					{
						fieldname: "comment",
						fieldtype: "Small Text",
						label: __("Reason"),
						reqd: 1,
					},
				],
				primary_action_label: __("Save"),
				primary_action(values) {
					const desired = (values.lots || []).map((row) => row.lot);
					const addLots = desired.filter((lot) => !current.includes(lot));
					const removeLots = current.filter((lot) => !desired.includes(lot));
					if (!addLots.length && !removeLots.length) {
						dialog.hide();
						return;
					}
					frappe.call({
						method: "essdee_yrp.purchase_order_lots.update_po_lot_links",
						args: {
							doc_name: frm.doc.name,
							add_lots: addLots,
							remove_lots: removeLots,
							comment: values.comment,
						},
						freeze: true,
						callback() {
							dialog.hide();
							frm.reload_doc();
						},
					});
				},
			});
			dialog.fields_dict.lots.df.data = current.map((lot) => ({ lot }));
			dialog.show();
			dialog.fields_dict.lots.grid.refresh();
		},
	});
}

const PURCHASE_ORDER_PPO_METHOD = "essdee_yrp.purchase_order_against";

/** Add PPO: the server decides (Draft, or submitted Development PO without PPOs) for submit-permitted users. */
function setup_purchase_order_production_order_actions(frm) {
	if (frm.is_new() || frm.doc.docstatus === 2 || !(frm.doc.__onload || {}).can_manage_production_orders) return;
	frm.add_custom_button(__("Add PPO"), () => edit_purchase_order_production_orders(frm));
}

function edit_purchase_order_production_orders(frm) {
	const dialog = new frappe.ui.Dialog({
		title: __("Production Orders"),
		size: "large",
		fields: [
			{
				fieldname: "production_orders",
				fieldtype: "Table",
				label: __("Production Orders"),
				cannot_delete_rows: !frm.doc.__onload.can_remove_production_orders,
				data: (frm.doc.production_orders || []).map((row) => ({
					production_order: row.production_order,
					item_name: row.item_name,
				})),
				fields: [
					{
						fieldname: "production_order",
						fieldtype: "Link",
						options: "YRP Production Order",
						label: __("PPO"),
						in_list_view: 1,
						reqd: 1,
						get_query: () => ({ query: `${PURCHASE_ORDER_PPO_METHOD}.production_order_query` }),
						onchange() {
							fill_production_order_item(dialog, this.doc);
						},
					},
					{ fieldname: "item_name", fieldtype: "Data", label: __("Item Name"), in_list_view: 1, read_only: 1 },
				],
			},
		],
		primary_action_label: __("Save"),
		primary_action(values) {
			frappe.call({
				method: `${PURCHASE_ORDER_PPO_METHOD}.update_purchase_order_production_orders`,
				args: {
					name: frm.doc.name,
					production_orders: (values.production_orders || []).map((row) => row.production_order).filter(Boolean),
				},
				freeze: true,
				callback() {
					dialog.hide();
					frm.reload_doc();
				},
			});
		},
	});
	dialog.show();
}

function fill_production_order_item(dialog, row) {
	if (!row) return;
	if (!row.production_order) {
		row.item_name = "";
		dialog.fields_dict.production_orders.grid.refresh();
		return;
	}
	frappe.call({
		method: `${PURCHASE_ORDER_PPO_METHOD}.get_purchase_order_production_order`,
		args: { production_order: row.production_order },
		callback(response) {
			row.item_name = (response.message || {}).item_name || "";
			dialog.fields_dict.production_orders.grid.refresh();
		},
	});
}

/** Row PPO: shown for approval Item Groups; picked PPOs join the Production Orders table at once. */
frappe.ui.form.on("Purchase Order", {
	setup(frm) {
		apply_po_delivery_location_preference(frm);
		frm.set_query("production_order", "items", (doc, cdt, cdn) => ({
			query: `${PURCHASE_ORDER_PPO_METHOD}.production_order_query`,
			filters: { lot: locals[cdt][cdn].lot || "" },
		}));
	},
	refresh(frm) {
		apply_po_delivery_location_preference(frm);
		const baseline = frm.__production_order_baseline;
		if (!baseline || baseline.name !== frm.doc.name || !frm.is_dirty()) {
			frm.__production_order_baseline = { name: frm.doc.name, names: (frm.doc.production_orders || []).map((row) => row.production_order) };
		}
		load_production_order_item_groups(frm);
	},
});

frappe.ui.form.on("Purchase Order Item", {
	item_code(frm, cdt, cdn) {
		if (locals[cdt][cdn].production_order) frappe.model.set_value(cdt, cdn, "production_order", "");
	},
	production_order(frm) {
		sync_purchase_order_production_orders(frm);
	},
	items_remove(frm) {
		sync_purchase_order_production_orders(frm);
	},
});

async function load_production_order_item_groups(frm) {
	if ((frm.doc.__onload || {}).production_order_item_groups) return;
	const response = await frappe.call({ method: `${PURCHASE_ORDER_PPO_METHOD}.get_production_order_item_groups` });
	frm.doc.__onload = { ...(frm.doc.__onload || {}), production_order_item_groups: response.message || [] };
	frm.refresh_field("items");
}

/** Keep loaded rows, drop live additions no item row picks any more, append newly picked PPOs. */
function sync_purchase_order_production_orders(frm) {
	if (frm.doc.docstatus !== 0) return;
	const picked = [...new Set((frm.doc.items || []).map((row) => row.production_order).filter(Boolean))];
	const baseline = new Set((frm.__production_order_baseline || {}).names || []);
	for (const row of [...(frm.doc.production_orders || [])]) {
		if (!baseline.has(row.production_order) && !picked.includes(row.production_order)) frappe.model.clear_doc(row.doctype, row.name);
	}
	const present = new Set((frm.doc.production_orders || []).map((row) => row.production_order));
	for (const production_order of picked.filter((name) => !present.has(name))) {
		const row = frm.add_child("production_orders", { production_order });
		frappe.call({
			method: `${PURCHASE_ORDER_PPO_METHOD}.get_purchase_order_production_order`,
			args: { production_order },
			callback(response) {
				row.item_name = (response.message || {}).item_name || "";
				frm.refresh_field("production_orders");
			},
		});
	}
	(frm.doc.production_orders || []).forEach((row, index) => { row.idx = index + 1; });
	frm.refresh_field("production_orders");
}

function apply_po_delivery_location_preference(frm) {
	if (frm.is_new() && !frm.doc.default_delivery_location && !frm.doc.deliver_to_supplier && !frm.__essdee_delivery_location_autofilled) {
		const mapped = frappe.boot?.essdee_yrp_user_suppliers?.[0];
		if (mapped) {
			frm.__essdee_delivery_location_autofilled = true;
			frm.set_value("default_delivery_location", mapped);
		}
	}
	const preferred = frappe.boot?.essdee_yrp_supplier_preferences?.Supplier;
	if (!Array.isArray(preferred) || !preferred.length || !frm.fields_dict?.default_delivery_location) return;
	const own = Array.isArray(frappe.boot?.essdee_yrp_user_suppliers) ? frappe.boot.essdee_yrp_user_suppliers : [];
	const allowed = [...new Set([...preferred, ...own])];
	frm.set_query("default_delivery_location", () => ({
		filters: {
			is_company_location: frm.doc.deliver_to_supplier ? 0 : 1,
			name: ["in", allowed],
		},
	}));
}
