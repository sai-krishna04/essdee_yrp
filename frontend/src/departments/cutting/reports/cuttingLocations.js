import { ref } from "vue"

import { getCuttingReportPermissions } from "../../../api/cuttingReports.js"

const DEFAULT_LOCATIONS = ["Machine Cutting", "Manual Cutting"]
let pending = null

/** Cutting Plan locations served as `cutting_locations` by `get_report_permissions`, else the two built-in ones. */
export function cuttingLocationOptions(permissions) {
	const locations = permissions?.cutting_locations
	return Array.isArray(locations) && locations.length ? locations : DEFAULT_LOCATIONS
}

/** Location filter options for a cutting report, loaded once per page session. */
export function useCuttingLocations() {
	const locations = ref(DEFAULT_LOCATIONS)
	pending ||= getCuttingReportPermissions().then(cuttingLocationOptions, () => {
		pending = null
		return DEFAULT_LOCATIONS
	})
	pending.then((options) => { locations.value = options })
	return locations
}
