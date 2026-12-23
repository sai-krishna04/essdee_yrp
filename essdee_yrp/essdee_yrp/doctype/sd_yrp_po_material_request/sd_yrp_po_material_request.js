// Copyright (c) 2026, anas@essdee.fit and contributors
// For license information, please see license.txt

frappe.ui.form.on("SD YRP PO Material Request", {
	refresh(frm) {
		if (frm.doc.docstatus === 0) {
			frm.add_custom_button(__("Fetch Yarns"), () => fetch_yarns(frm));
		}
		if (frm.doc.docstatus === 1) {
			frm.add_custom_button(__("Purchase Order"), () => create_purchase_order(frm), __("Create"));
		}
		render_lot_programs(frm);
	},
	before_submit(frm) {
		return confirm_lots(frm);
	},
});

const lot_names = (frm) => [...new Set((frm.doc.cloth_programs || []).map((row) => row.lot))];
const escape = (value) => frappe.utils.escape_html(String(value ?? ""));
const kg = (value) => Math.round(Number(value) || 0).toLocaleString();
const signed_kg = (value) => (value > 0 ? `+${kg(value)}` : value ? kg(value) : "—");

function fetch_yarns(frm) {
	if (!(frm.doc.lots || []).some((row) => row.lot)) {
		frappe.msgprint(__("Select at least one Lot."));
		return;
	}
	frm.call({ doc: frm.doc, method: "fetch_yarns", freeze: true, freeze_message: __("Fetching yarns...") })
		.then(() => {
			frm.dirty();
			frm.refresh_fields();
			render_lot_programs(frm);
		});
}

function lot_additions(frm, lot) {
	return (frm.doc.cloth_programs || []).filter((row) => row.lot === lot).map((row) => ({
		cloth_item: row.cloth_item,
		fabric_type: row.fabric_type,
		colour: row.colour || "",
		additional_weight: row.additional_weight || 0,
	}));
}

function render_lot_programs(frm) {
	const $wrapper = frm.fields_dict.cloth_program_html.$wrapper;
	const lots = lot_names(frm);
	if (!lots.length) {
		$wrapper.html(`<div class="text-muted small">${__("Select Lots and click Fetch Yarns.")}</div>`);
		return;
	}
	const active = frm.po_material_active_lot && lots.includes(frm.po_material_active_lot) ? frm.po_material_active_lot : lots[0];
	$wrapper.html(`
		<ul class="nav nav-tabs" style="margin-bottom: 12px;">
			${lots.map((lot) => `<li class="nav-item"><a class="nav-link ${lot === active ? "active" : ""}" href="#" data-lot-tab="${escape(lot)}">${escape(lot)}</a></li>`).join("")}
		</ul>
		${lots.map((lot) => `<div data-lot-pane="${escape(lot)}" style="${lot === active ? "" : "display: none;"}"></div>`).join("")}
	`);
	$wrapper.find("[data-lot-tab]").on("click", function (event) {
		event.preventDefault();
		frm.po_material_active_lot = this.dataset.lotTab;
		$wrapper.find("[data-lot-tab]").removeClass("active");
		$(this).addClass("active");
		$wrapper.find("[data-lot-pane]").hide();
		$wrapper.find(`[data-lot-pane="${CSS.escape(this.dataset.lotTab)}"]`).show();
	});
	lots.forEach((lot) => {
		const $pane = $wrapper.find(`[data-lot-pane="${CSS.escape(lot)}"]`);
		load_lot_preview(frm, lot, $pane);
		bind_add_weight(frm, lot, $pane);
		bind_colour_selection(frm, lot, $pane);
	});
}

function load_lot_preview(frm, lot, $pane) {
	return frappe.call({
		method: "essdee_yrp.api.cloth_program.get_cloth_program_preview",
		args: { lot, additions: JSON.stringify(lot_additions(frm, lot)) },
	}).then((r) => {
		const focused = document.activeElement?.getAttribute("aria-label");
		$pane.html(render_matrix(frm, lot, r.message) + render_yarns(frm, lot));
		if (focused) $pane.find(`[aria-label="${CSS.escape(focused)}"]`).trigger("focus");
	});
}

function bind_add_weight(frm, lot, $pane) {
	let timer = null;
	$pane.on("input", "[data-addition]", function () {
		const row = (frm.doc.cloth_programs || []).find((program) => program.lot === lot
			&& program.cloth_item === this.dataset.clothItem && program.fabric_type === this.dataset.fabricType
			&& (program.colour || "") === this.dataset.colour);
		if (!row) return;
		frappe.model.set_value(row.doctype, row.name, "additional_weight", Math.trunc(Number(this.value) || 0));
		clearTimeout(timer);
		timer = setTimeout(() => load_lot_preview(frm, lot, $pane), 350);
	});
}

function colour_rows(frm, lot, cloth_item, colour) {
	return (frm.doc.cloth_programs || []).filter((row) => row.lot === lot
		&& row.cloth_item === cloth_item && (row.colour || "") === colour);
}

function bind_colour_selection(frm, lot, $pane) {
	$pane.on("change", "[data-select-colour]", function () {
		const checked = this.checked ? 1 : 0;
		colour_rows(frm, lot, this.dataset.clothItem, this.dataset.colour)
			.forEach((row) => frappe.model.set_value(row.doctype, row.name, "selected", checked));
		load_lot_preview(frm, lot, $pane);
	});
}

function colour_header(frm, lot, table, colour, editable) {
	const value = colour === "No Colour" ? "" : colour;
	const checked = colour_rows(frm, lot, table.cloth_item, value).some((row) => row.selected);
	return `<th class="text-right"><label style="margin: 0; font-weight: inherit;">
		<input type="checkbox" data-select-colour ${checked ? "checked" : ""} ${editable ? "" : "disabled"}
			data-cloth-item="${escape(table.cloth_item)}" data-colour="${escape(value)}"
			aria-label="${escape(__("Select {0}", [colour]))}"> ${escape(colour)}</label></th>`;
}

function render_matrix(frm, lot, preview) {
	const editable = frm.doc.docstatus === 0;
	return preview.tables.map((table) => {
		const cells = (values) => table.colours.map((colour) => `<th class="text-right">${kg(values[colour])}</th>`).join("");
		const body = table.fabric_groups.map((group) => `
			${group.routes.map((route) => `
				<tr>
					<td>${escape(route.fabric_type)}</td>
					<td>${escape(route.dia)}</td>
					${table.colours.map((colour) => `<td class="text-right">${route.weights[colour] ? kg(route.weights[colour]) : "—"}</td>`).join("")}
					<td class="text-right"><strong>${kg(route.total)}</strong></td>
				</tr>`).join("")}
			<tr class="active">
				<th>${escape(__("Total {0}", [group.fabric_type]))}</th><th></th>
				${cells(group.colour_totals)}
				<th class="text-right">${kg(group.total)}</th>
			</tr>
			<tr class="text-primary">
				<th>${__("Add Weight")}</th>
				<th class="small text-muted">${__("Kg, negative reduces")}</th>
				${table.colours.map((colour) => `
					<th style="padding: 5px;">
						<input type="number" step="1" class="form-control input-sm text-right" style="min-width: 82px;"
							value="${group.additions[colour] || ""}" placeholder="0" data-addition ${editable ? "" : "disabled"}
							data-cloth-item="${escape(table.cloth_item)}" data-fabric-type="${escape(group.fabric_type)}"
							data-colour="${escape(colour === "No Colour" ? "" : colour)}"
							aria-label="${escape(__("Add Weight for {0} / {1} / {2}", [table.cloth_item, group.fabric_type, colour]))}">
					</th>`).join("")}
				<th class="text-right">${signed_kg(group.additional_total)}</th>
			</tr>`).join("");
		return `
			<div style="margin-bottom: 20px;">
				<h5 style="margin-bottom: 4px;">${escape(table.cloth_item)}</h5>
				<div class="text-muted small" style="margin-bottom: 8px;">${__("Knitting Program Kg")}</div>
				<div class="table-responsive">
					<table class="table table-bordered table-hover">
						<thead><tr>
							<th>${__("Fabric Type")}</th><th>${__("Dia")}</th>
							${table.colours.map((colour) => colour_header(frm, lot, table, colour, editable)).join("")}
							<th class="text-right">${__("Total")}</th>
						</tr></thead>
						<tbody>${body}</tbody>
						<tfoot><tr>
							<th>${__("Total")}</th><th></th>
							${cells(table.colour_totals)}
							<th class="text-right">${kg(table.total)}</th>
						</tr></tfoot>
					</table>
				</div>
			</div>`;
	}).join("") + `
		<div class="text-right small" style="margin: -8px 0 16px;">
			${__("Extra")}: <strong>${escape(preview.extra_percentage)}%</strong>
			<span style="margin-left: 18px;">${__("Added Kg")}: <strong>${signed_kg(preview.display_totals.manual_additional_weight)}</strong></span>
			<span style="margin-left: 18px;">${__("Total Knitting Program Kg")}: <strong>${kg(preview.display_totals.program_weight)}</strong></span>
		</div>`;
}

function yarn_table(frm, lot) {
	const rows = (frm.doc.yarns || []).filter((row) => row.lot === lot);
	if (!rows.length) return `<div class="text-muted small">${__("No yarn rows.")}</div>`;
	const total = rows.reduce((sum, row) => sum + (row.qty || 0), 0);
	return `
		<table class="table table-bordered table-sm">
			<thead><tr><th>${__("Yarn Item")}</th><th>${__("Yarn Colour")}</th><th class="text-right">${__("Qty (Kg)")}</th></tr></thead>
			<tbody>${rows.map((row) => `<tr><td>${escape(row.yarn_item)}</td><td>${escape(row.yarn_colour)}</td><td class="text-right">${format_number(row.qty, null, 3)}</td></tr>`).join("")}</tbody>
			<tfoot><tr><th colspan="2">${__("Total")}</th><th class="text-right">${format_number(total, null, 3)}</th></tr></tfoot>
		</table>`;
}

function render_yarns(frm, lot) {
	const note = frm.is_dirty() ? `<span class="text-warning small" style="margin-left: 8px;">${__("Save to recalculate yarn")}</span>` : "";
	return `<h5 style="margin-bottom: 8px;">${__("Yarn Required")}${note}</h5>${yarn_table(frm, lot)}`;
}

function confirm_lots(frm) {
	const lots = lot_names(frm);
	return new Promise((resolve) => {
		const next = (index) => {
			if (index >= lots.length) return resolve();
			const dialog = new frappe.ui.Dialog({
				title: __("Confirm Yarn for Lot {0} ({1} of {2})", [lots[index], index + 1, lots.length]),
				size: "large",
				fields: [{ fieldname: "yarns", fieldtype: "HTML" }],
				primary_action_label: __("Confirm"),
				primary_action() {
					confirmed = true;
					dialog.hide();
					setTimeout(() => next(index + 1), 300);
				},
				secondary_action_label: __("Cancel"),
				secondary_action: () => dialog.hide(),
			});
			let confirmed = false;
			dialog.onhide = () => {
				if (confirmed) return;
				frappe.validated = false;
				resolve();
			};
			const additions = lot_additions(frm, lots[index]).filter((row) => row.additional_weight);
			dialog.fields_dict.yarns.$wrapper.html(`
				${yarn_table(frm, lots[index])}
				<div class="text-muted small">${additions.length
					? __("Add Weight saved to the Lot's Cloth Program: {0}", [additions.map((row) => escape(`${row.cloth_item} / ${row.fabric_type} / ${row.colour || __("No Colour")}: ${signed_kg(row.additional_weight)} Kg`)).join("; ")])
					: __("No Add Weight for this Lot.")}</div>`);
			dialog.show();
		};
		next(0);
	});
}

function create_purchase_order(frm) {
	const preferredSuppliers = frappe.boot?.essdee_yrp_supplier_preferences?.Supplier;
	frappe.prompt([
		{
			label: __("Delivery Location"),
			fieldname: "delivery_location",
			fieldtype: "Link",
			options: "Supplier",
			reqd: 1,
			...(Array.isArray(preferredSuppliers) && preferredSuppliers.length
				? { get_query: () => ({ filters: { name: ["in", preferredSuppliers] } }) }
				: {}),
		},
		{ label: __("Delivery Date"), fieldname: "delivery_date", fieldtype: "Date", reqd: 1 },
	], (values) => {
		frappe.call({
			method: "essdee_yrp.essdee_yrp.doctype.sd_yrp_po_material_request.sd_yrp_po_material_request.make_purchase_order",
			args: { name: frm.doc.name, ...values },
			freeze: true,
			callback(r) {
				if (r.message) {
					frappe.model.sync(r.message);
					frappe.set_route("Form", r.message.doctype, r.message.name);
				}
			},
		});
	}, __("Create Purchase Order"));
}
