const DEFAULT_LOCATIONS = ["Machine Cutting", "Manual Cutting"];

/** Fills a Desk Select control with the Cutting Plan locations served by get_report_permissions; `allow_all` adds a blank option. */
export function load_cutting_locations(control, allow_all = false) {
    const set_locations = (locations) => {
        control.df.options = allow_all ? ["", ...locations] : locations;
        control.set_options();
    };
    set_locations(DEFAULT_LOCATIONS);
    frappe.call("essdee_yrp.cutting.reports.get_report_permissions").then((r) => {
        const locations = r.message?.cutting_locations;
        set_locations(Array.isArray(locations) && locations.length ? locations : DEFAULT_LOCATIONS);
    });
}
