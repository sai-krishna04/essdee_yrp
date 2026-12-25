const NO_MATCH_SENTINEL = "__essdee_no_preferred_supplier__"
const DELIVERY_LOCATION_FIELDNAMES = new Set([
	"delivery_location",
	"default_delivery_location",
])
const SUPPLIER_PREFERENCE_FIELDNAMES = new Set([
	"to_supplier",
	...DELIVERY_LOCATION_FIELDNAMES,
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

/**
 * Pick the default From Location on a new Delivery Challan:
 * - Never autofill `from_location` with the Work Order's receiver (`supplier`) itself.
 * - Prefer an explicit current value (if different from receiver), else the Work Order's
 *   `delivery_location` (where the stock is issued from), else the user's mapped unit.
 */
export function resolveDcFromLocation({
	currentFromLocation = "",
	workOrderDeliveryLocation = "",
	receiverSupplier = "",
	userDefaultFromSupplier = getDefaultFromSupplier(),
} = {}) {
	const current = String(currentFromLocation || "").trim()
	const receiver = String(receiverSupplier || "").trim()
	const woDelivery = String(workOrderDeliveryLocation || "").trim()
	const userDefault = String(userDefaultFromSupplier || "").trim()
	if (current && (!receiver || current !== receiver)) return current
	if (woDelivery && (!receiver || woDelivery !== receiver)) return woDelivery
	if (userDefault && (!receiver || userDefault !== receiver)) return userDefault
	return ""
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

export function isDeliveryLocationField({
	doctype,
	fieldname = "",
	label = "",
	placeholder = "",
	ariaLabel = "",
} = {}) {
	if (doctype !== "Supplier") return false
	if (DELIVERY_LOCATION_FIELDNAMES.has(String(fieldname || "").trim().toLowerCase())) return true
	const text = `${label || ""} ${placeholder || ""} ${ariaLabel || ""}`
	return /\bdelivery\s+location\b/i.test(text)
}

export function getAllowedSuppliersForField(fieldMeta, boot = globalThis.window?.frappe?.boot) {
	const preferred = getPreferredToSuppliers(boot)
	if (!preferred.length) return []
	if (!isDeliveryLocationField(fieldMeta)) return preferred
	return [...new Set([...preferred, ...getUserMappedSuppliers(boot)])]
}

export function applySupplierPreferenceFilters(filters, fieldMeta, boot = globalThis.window?.frappe?.boot) {
	if (!isToSupplierField(fieldMeta)) return filters
	const allowed = getAllowedSuppliersForField(fieldMeta, boot)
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
	const allowed = getAllowedSuppliersForField(fieldMeta, boot)
	if (!allowed.length) return rows
	const allowedSet = new Set(allowed)
	return (rows || []).filter((row) => {
		const name = typeof row === "string" ? row : row?.name
		return allowedSet.has(name)
	})
}
