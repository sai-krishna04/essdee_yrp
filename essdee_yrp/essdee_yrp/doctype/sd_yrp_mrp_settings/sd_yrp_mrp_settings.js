frappe.ui.form.on("SD YRP MRP Settings", {
	setup(frm) {
		frm.set_query("against", "supplier_preference", () => ({
			filters: {
				istable: 0,
				issingle: 0,
			},
		}));
	},
});

frappe.ui.form.on("SD YRP Supplier Preference", {
	against(frm, cdt, cdn) {
		frappe.model.set_value(cdt, cdn, "against_id", "");
	},

	select_against_ids(frm, cdt, cdn) {
		const row = locals[cdt]?.[cdn];
		if (!row) return;
		if (!row.against) {
			frappe.msgprint(__("Select Against DocType first."));
			return;
		}
		const current = (row.against_id || "")
			.split(",")
			.map((value) => value.trim())
			.filter(Boolean);

		const dialog = new frappe.ui.Dialog({
			title: __("Select {0}", [row.against]),
			fields: [
				{
					fieldname: "selected_ids",
					fieldtype: "MultiSelectPills",
					label: __(row.against),
					reqd: 1,
					default: current,
					get_data(txt) {
						return frappe.db.get_link_options(row.against, txt);
					},
				},
			],
			primary_action_label: __("Apply"),
			primary_action(values) {
				const selected = (values.selected_ids || [])
					.map((value) => String(value).trim())
					.filter(Boolean);
				const unique = [...new Set(selected)];
				frappe.model.set_value(cdt, cdn, "against_id", unique.join(", "));
				dialog.hide();
			},
		});
		dialog.show();
	},
});
