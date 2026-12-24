"""Work Station leave days: the Holidays table, defaulting to its Holiday List or the Company's."""

import erpnext
import frappe
from frappe import _
from frappe.utils import getdate

from essdee_yrp.time_and_action.holidays import HolidayCalendar, get_holiday_calendar

WORK_STATION = "YRP Work Station"
FINISHING_ALLOCATION = "SD YRP Finishing Allocation"
SETTINGS = "SD YRP T and A Settings"
CUTTING_WORK_STATION_FIELDS = {
	"Machine": "machine_cutting_work_station",
	"Manual": "manual_cutting_work_station",
}
HOLIDAY_FIELDS = ("holiday_date", "description", "weekly_off")


def get_default_holiday_list(work_station: str) -> str:
	"""The Work Station's Holiday List, else the default Company's."""
	holiday_list = frappe.db.get_value(WORK_STATION, work_station, "holiday_list")
	if holiday_list:
		return holiday_list
	company = erpnext.get_default_company()
	holiday_list = company and frappe.db.get_value("Company", company, "default_holiday_list")
	if not holiday_list:
		frappe.throw(
			_("Set a Holiday List on Work Station {0} or a Default Holiday List on the Company.").format(
				frappe.bold(work_station)
			)
		)
	return holiday_list


def get_default_holidays(work_station: str) -> list[dict]:
	return frappe.get_all(
		"Holiday",
		filters={"parenttype": "Holiday List", "parent": get_default_holiday_list(work_station)},
		fields=list(HOLIDAY_FIELDS),
		order_by="holiday_date asc",
	)


def get_work_station_calendar(work_station: str) -> HolidayCalendar:
	"""Saved leave days within the default Holiday List's range; the default list until they are saved."""
	default = get_holiday_calendar(get_default_holiday_list(work_station))
	if not frappe.db.get_value(WORK_STATION, work_station, "has_custom_holidays"):
		return default
	days = frappe.get_all(
		"SD YRP Work Station Holiday",
		filters={"parenttype": WORK_STATION, "parent": work_station},
		pluck="holiday_date",
	)
	return HolidayCalendar(
		frozenset(getdate(day) for day in days), default.from_date, default.to_date, default.name
	)


def get_work_station_calendars(work_stations) -> dict[str, HolidayCalendar]:
	"""{Work Station: leave days} of the given Work Stations; blanks are left out."""
	return {
		work_station: get_work_station_calendar(work_station)
		for work_station in set(filter(None, work_stations))
	}


def set_holidays(doc, holidays: list[dict]) -> None:
	"""Replace the Holidays table, sorted by date; a date may appear once."""
	rows = sorted(
		({field: row.get(field) for field in HOLIDAY_FIELDS} for row in holidays),
		key=lambda row: getdate(row["holiday_date"]),
	)
	seen = set()
	for row in rows:
		day = getdate(row["holiday_date"])
		if day in seen:
			frappe.throw(_("{0} is entered more than once.").format(frappe.format(day, "Date")))
		seen.add(day)
	doc.set("holidays", rows)
	doc.has_custom_holidays = 1
	doc.save()


def reschedule_work_station(work_station: str) -> dict:
	"""Recompute the finishing units and cutting types that use this Work Station's leave days."""
	from essdee_yrp.cutting_allocation.allocation import schedule_cutting_type

	allocations = frappe.get_all(
		FINISHING_ALLOCATION, filters={"work_station": work_station}, pluck="name", order_by="name asc"
	)
	for name in allocations:
		doc = frappe.get_doc(FINISHING_ALLOCATION, name)
		doc.flags.ignore_permissions = True
		doc.save()
	cutting_types = [
		cutting_type
		for cutting_type, field in CUTTING_WORK_STATION_FIELDS.items()
		if frappe.db.get_single_value(SETTINGS, field) == work_station
	]
	for cutting_type in cutting_types:
		schedule_cutting_type(cutting_type)
	return {"finishing_allocations": allocations, "cutting_types": cutting_types}
