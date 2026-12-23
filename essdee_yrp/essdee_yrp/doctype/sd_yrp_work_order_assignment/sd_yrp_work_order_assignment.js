const WOA_API = "essdee_yrp.wo_assignment.web"

frappe.ui.form.on("SD YRP Work Order Assignment", {
	refresh(frm) {
		if (frm.doc.docstatus === 0) {
			frm.add_custom_button(__("Add / Edit Lot"), () => woa_add_lot_dialog(frm))
		}
		if (frm.doc.docstatus === 1) woa_submitted_buttons(frm)
	},
	process_name(frm) {
		if ((frm.doc.lots || []).length) {
			frm.clear_table("lots")
			frm.clear_table("items")
			frm.refresh_fields()
		}
	},
})

async function woa_submitted_buttons(frm) {
	const workspace = await frappe.xcall(`${WOA_API}.get_workspace`, { name: frm.doc.name })
	const open = workspace.lots.filter((line) => line.line_status === "Open")
	if (open.length === 1) frm.add_custom_button(__("Create Work Order"), () => woa_work_order_dialog(frm, open, false)).addClass("btn-primary")
	if (open.length > 1) {
		frm.add_custom_button(__("Create Bulk Work Order ({0} lots)", [open.length]), () => woa_work_order_dialog(frm, open, true)).addClass("btn-primary")
		frm.add_custom_button(__("Create Work Order for one lot"), () => woa_work_order_dialog(frm, open, false))
	}
	const notClosed = workspace.lots.filter((line) => !line.close_reason)
	if (workspace.can_close && notClosed.length) frm.add_custom_button(__("Close"), () => woa_close_dialog(frm, notClosed))
}

function woa_work_order_dialog(frm, open, bulk) {
	const today = frappe.datetime.get_today()
	const preferredSuppliers = frappe.boot?.essdee_yrp_supplier_preferences?.Supplier
	const fields = [
		...(bulk ? [] : [{ fieldname: "lot_row", fieldtype: "Select", label: __("Lot"), reqd: 1, options: open.map((line) => ({ value: line.name, label: `${line.lot} · ${line.item}` })), default: open[0].name }]),
		{ fieldname: "wo_date", fieldtype: "Date", label: __("WO Date"), reqd: 1, default: today },
		{
			fieldname: "source_location",
			fieldtype: "Link",
			options: "Supplier",
			label: bulk ? __("Source Stock Location") : __("Delivery Location"),
			reqd: 1,
			...(!bulk && Array.isArray(preferredSuppliers) && preferredSuppliers.length
				? { get_query: () => ({ filters: { name: ["in", preferredSuppliers] } }) }
				: {}),
		},
		{ fieldname: "column_break_dates", fieldtype: "Column Break" },
		{ fieldname: "planned_start_date", fieldtype: "Date", label: __("Planned Start Date"), reqd: 1, default: today },
		{ fieldname: "planned_end_date", fieldtype: "Date", label: __("Planned End Date"), reqd: 1 },
		{ fieldname: "expected_delivery_date", fieldtype: "Date", label: __("Expected Delivery Date"), reqd: 1 },
	]
	const dialog = new frappe.ui.Dialog({
		title: bulk ? __("Create Bulk Work Order") : __("Create Work Order"),
		fields,
		primary_action_label: __("Create"),
		async primary_action(values) {
			dialog.disable_primary_action()
			try {
				const method = bulk ? "create_bulk_work_order" : "create_work_order"
				const args = bulk ? { name: frm.doc.name, values } : { name: frm.doc.name, lot_row: values.lot_row, values }
				const result = await frappe.xcall(`${WOA_API}.${method}`, args)
				dialog.hide()
				frappe.set_route("Form", bulk ? "SD YRP Bulk Work Order" : "YRP Work Order", result.created)
			} finally {
				dialog.enable_primary_action()
			}
		},
	})
	dialog.show()
}

function woa_close_dialog(frm, lines) {
	const dialog = new frappe.ui.Dialog({
		title: __("Close"),
		fields: [
			{ fieldname: "lot_rows", fieldtype: "MultiCheck", label: __("Lots"), reqd: 1, options: lines.map((line) => ({ label: `${line.lot} · ${line.item}`, value: line.name, checked: 1 })) },
			{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 },
		],
		primary_action_label: __("Close"),
		async primary_action(values) {
			await frappe.xcall(`${WOA_API}.close_lines`, { name: frm.doc.name, lot_rows: values.lot_rows, reason: values.reason })
			dialog.hide()
			frm.reload_doc()
		},
	})
	dialog.show()
}

function woa_add_lot_dialog(frm) {
	if (!frm.doc.process_name) {
		frappe.msgprint(__("Select the Process first."))
		return
	}
	const state = { lot: null, grid: null, fabric: null, picks: {}, rates: {} }
	const dialog = new frappe.ui.Dialog({
		title: __("Add Lot"),
		size: "extra-large",
		fields: [
			{ fieldname: "lot", fieldtype: "Link", options: "SD YRP Lot", label: __("Lot"), reqd: 1, onchange: () => load(dialog.get_value("lot")) },
			{ fieldname: "grid_html", fieldtype: "HTML" },
		],
		primary_action_label: __("Assign"),
		primary_action() {
			if (!state.grid) return
			const missing = state.grid.fabrics.filter((fabric) => state.picks[fabric.item]?.size && !(flt(state.rates[fabric.item]) > 0))
			if (missing.length) {
				state.rate_error = true
				state.fabric = missing[0].item
				render()
				return
			}
			woa_assign(frm, state)
			dialog.hide()
		},
	})
	const wrapper = dialog.fields_dict.grid_html.$wrapper

	async function load(lot) {
		if (!lot || lot === state.lot) return
		state.lot = lot
		state.grid = await frappe.xcall(`${WOA_API}.get_lot_grid`, { lot, process_name: frm.doc.process_name, name: frm.is_new() ? null : frm.doc.name, supplier: frm.doc.supplier || null, assignment_date: frm.doc.assignment_date || null })
		state.fabric = state.grid.fabrics[0]?.item || null
		state.picks = {}
		state.rates = Object.fromEntries(state.grid.fabrics.map((fabric) => [fabric.item, fabric.rate ?? null]))
		for (const line of frm.doc.lots || []) {
			if (line.lot === lot && line.rate) state.rates[line.item] = line.rate
		}
		for (const item of frm.doc.items || []) {
			if (item.lot !== lot) continue
			const fabric = state.grid.fabrics.find((row) => row.item === item.item)
			const cell = fabric?.cells.find((row) => row.key === woa_cell_key(item))
			if (cell) (state.picks[item.item] ||= new Map()).set(cell.key, item.quantity)
		}
		render()
	}

	function render() {
		const fabrics = state.grid?.fabrics || []
		if (!fabrics.length) {
			wrapper.html(state.lot ? `<p class="text-muted">${__("No cloth of this Lot goes through {0}.", [frm.doc.process_name])}</p>` : "")
			return
		}
		const fabric = fabrics.find((row) => row.item === state.fabric)
		const picks = state.picks[fabric.item] || new Map()
		const cells = Object.fromEntries(fabric.cells.map((cell) => [`${cell.row}|${cell.col}`, cell]))
		const tabs = fabrics.length > 1 ? `<div class="btn-group mb-3">${fabrics.map((row) => `<button class="btn btn-sm ${row.item === state.fabric ? "btn-primary" : "btn-default"}" data-fabric="${frappe.utils.escape_html(row.item)}">${frappe.utils.escape_html(row.item)} ${(state.picks[row.item]?.size) ? `<span class="badge">${state.picks[row.item].size}</span>` : ""}</button>`).join("")}</div>` : ""
		const head = `<tr><th><button class="btn btn-xs btn-default" data-all>${__("All")}</button></th>${fabric.cols.map((col) => `<th><button class="btn btn-xs btn-default" data-col="${frappe.utils.escape_html(col)}">${frappe.utils.escape_html(col)}</button></th>`).join("")}</tr>`
		const body = fabric.rows.map((row) => `<tr><th><button class="btn btn-xs btn-default" data-row="${frappe.utils.escape_html(row)}">${frappe.utils.escape_html(row)}</button></th>${fabric.cols.map((col) => woa_cell_html(cells[`${row}|${col}`], picks)).join("")}</tr>`).join("")
		const total = fabrics.reduce((sum, row) => sum + [...(state.picks[row.item]?.values() || [])].reduce((s, qty) => s + flt(qty), 0), 0)
		const count = fabrics.reduce((sum, row) => sum + (state.picks[row.item]?.size || 0), 0)
		const rate_missing = state.rate_error && picks.size && !(flt(state.rates[fabric.item]) > 0)
		const rate = `<div class="mb-3"><label class="control-label reqd">${__("Rate")}</label><input type="number" min="0" step="any" class="form-control input-sm" style="width:140px" data-rate value="${state.rates[fabric.item] ?? ""}">${rate_missing ? `<div class="text-danger small">${__("Rate is required")}</div>` : ""}</div>`
		wrapper.html(`${tabs}${rate}<div style="overflow:auto;max-height:56vh"><table class="table table-bordered table-sm text-center">${head}${body}</table></div><p><b>${count}</b> ${__("cells")} · <span data-total>${format_number(total, null, 2)}</span> ${fabric.uom}</p>`)
		wrapper.find("[data-rate]").on("change", (event) => {
			state.rates[fabric.item] = event.currentTarget.value === "" ? null : flt(event.currentTarget.value)
			if (state.rate_error) render()
		})
		wrapper.find("[data-qty]").on("change", (event) => {
			const qty = flt(event.currentTarget.value)
			const map = (state.picks[state.fabric] ||= new Map())
			qty > 0 ? map.set(event.currentTarget.dataset.qty, qty) : map.delete(event.currentTarget.dataset.qty)
			render()
		})
		wrapper.find("[data-fabric]").on("click", (event) => { state.fabric = event.currentTarget.dataset.fabric; render() })
		wrapper.find("[data-cell]").on("click", (event) => toggle([fabric.cells.find((cell) => cell.key === event.currentTarget.dataset.cell)]))
		wrapper.find("[data-row]").on("click", (event) => toggle(fabric.cells.filter((cell) => cell.row === event.currentTarget.dataset.row)))
		wrapper.find("[data-col]").on("click", (event) => toggle(fabric.cells.filter((cell) => cell.col === event.currentTarget.dataset.col)))
		wrapper.find("[data-all]").on("click", () => toggle(fabric.cells))
	}

	function toggle(cells) {
		const picks = (state.picks[state.fabric] ||= new Map())
		const live = cells.filter((cell) => cell.remaining > 0 && !cell.taken)
		const allOn = live.every((cell) => picks.has(cell.key))
		for (const cell of live) allOn ? picks.delete(cell.key) : picks.set(cell.key, picks.get(cell.key) ?? cell.remaining)
		render()
	}

	dialog.show()
}

function woa_cell_html(cell, picks) {
	if (!cell || (!cell.program && !cell.remaining)) return "<td></td>"
	if (cell.taken) return `<td class="text-muted" title="${frappe.utils.escape_html(cell.taken_by || "")}">${cell.taken_kind}</td>`
	const on = picks.has(cell.key)
	const key = frappe.utils.escape_html(cell.key)
	const value = on ? picks.get(cell.key) : cell.remaining
	return `<td title="${__("Remaining {0}", [format_number(cell.remaining, null, 2)])}"><div style="display:flex;gap:4px;align-items:center;justify-content:center"><button class="btn btn-xs ${on ? "btn-primary" : "btn-default"}" data-cell="${key}">${on ? "✓" : "&nbsp;&nbsp;"}</button><input type="number" min="0" step="any" class="form-control input-xs" style="width:80px;height:24px;padding:2px 4px;text-align:right" data-qty="${key}" value="${value}"></div></td>`
}

function woa_cell_key(row) {
	return row.item_variant || row.reference_item_variant || [row.colour || "", row.dia || "", row.size || ""].join("|")
}

function woa_assign(frm, state) {
	frm.doc.lots = (frm.doc.lots || []).filter((row) => row.lot !== state.lot)
	frm.doc.items = (frm.doc.items || []).filter((row) => row.lot !== state.lot)
	for (const fabric of state.grid.fabrics) {
		const picks = state.picks[fabric.item] || new Map()
		const cells = fabric.cells.filter((cell) => picks.has(cell.key))
		if (!cells.length) continue
		const keys = { lot: state.lot, item: fabric.item, production_detail: fabric.production_detail }
		frm.add_child("lots", { ...keys, rate: state.rates[fabric.item] || 0, quantity: cells.reduce((sum, cell) => sum + flt(picks.get(cell.key)), 0) })
		for (const cell of cells) {
			frm.add_child("items", { ...keys, colour: cell.colour, dia: cell.dia, size: cell.size, reference_item_variant: cell.reference_item_variant, item_variant: cell.item_variant, knit_colour: cell.knit_colour, knit_dia: cell.knit_dia, quantity: picks.get(cell.key) })
		}
	}
	frm.doc.lots.forEach((row, index) => { row.idx = index + 1 })
	frm.doc.items.forEach((row, index) => { row.idx = index + 1 })
	frm.dirty()
	frm.refresh_fields()
}
