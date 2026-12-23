const NO_MATCH_SENTINEL = "__essdee_no_preferred_supplier__"
const SUPPLIER_PREFERENCE_FIELDNAMES = new Set([
	"to_supplier",
	"delivery_location",
	"default_delivery_location",
])

export function getPreferredToSuppliers(boot = globalThis.window?.frappe?.boot) {
	const raw = boot?.essdee_yrp_supplier_preferences?.Supplier
	if (!Array.isArray(raw)) return []
	return [...new Set(raw.map((value) => String(value || "").trim()).filter(Boolean))]
}

export function getUserMappedSuppliers(boot = globalThis.window?.frappe?.boot) {
	const raw = boot?.essdee_yrp_user_suppliers
	if (!Array.isArray(raw)) return []
	return [...new Set(raw.map((value) => String(value || "").trim()).filter(Boolean))]
}

export function getDefaultFromSupplier(boot = globalThis.window?.frappe?.boot) {
	return getUserMappedSuppliers(boot)[0] || ""
}

export function isToSupplierField({
	doctype,
	fieldname = "",
	label = "",
	placeholder = "",
	ariaLabel = "",
	applySupplierPreference = false,
} = {}) {
	if (doctype !== "Supplier") return false
	if (applySupplierPreference) return true
	if (SUPPLIER_PREFERENCE_FIELDNAMES.has(String(fieldname || "").trim().toLowerCase())) return true
	const text = `${label || ""} ${placeholder || ""} ${ariaLabel || ""}`
	return /\b(?:to\s+supplier|delivery\s+location)\b/i.test(text)
}

export function applySupplierPreferenceFilters(filters, fieldMeta, boot = globalThis.window?.frappe?.boot) {
	if (!isToSupplierField(fieldMeta)) return filters
	const allowed = getPreferredToSuppliers(boot)
	if (!allowed.length) return filters

	const next = filters && typeof filters === "object" && !Array.isArray(filters) ? { ...filters } : {}
	const existing = next.name
	if (Array.isArray(existing) && existing.length >= 2) {
		const op = String(existing[0] || "").trim().toLowerCase()
		const target = existing[1]
		if (op === "in" && Array.isArray(target)) {
			const intersection = allowed.filter((item) => target.includes(item))
			next.name = ["in", intersection.length ? intersection : [NO_MATCH_SENTINEL]]
		} else if (op === "not in" && Array.isArray(target)) {
			const filtered = allowed.filter((item) => !target.includes(item))
			next.name = ["in", filtered.length ? filtered : [NO_MATCH_SENTINEL]]
		} else if (op === "!=") {
			const filtered = allowed.filter((item) => item !== target)
			next.name = ["in", filtered.length ? filtered : [NO_MATCH_SENTINEL]]
		} else if (op === "=") {
			next.name = allowed.includes(target) ? ["=", target] : ["in", [NO_MATCH_SENTINEL]]
		} else {
			next.name = ["in", allowed]
		}
	} else if (typeof existing === "string" && existing.trim()) {
		next.name = allowed.includes(existing) ? existing : ["in", [NO_MATCH_SENTINEL]]
	} else {
		next.name = ["in", allowed]
	}
	return next
}

export function filterSupplierPreferenceRows(rows, fieldMeta, boot = globalThis.window?.frappe?.boot) {
	if (!isToSupplierField(fieldMeta)) return rows
	const allowed = getPreferredToSuppliers(boot)
	if (!allowed.length) return rows
	const allowedSet = new Set(allowed)
	return (rows || []).filter((row) => {
		const name = typeof row === "string" ? row : row?.name
		return allowedSet.has(name)
	})
}
