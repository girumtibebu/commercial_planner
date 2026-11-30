import frappe


def execute():
	"""The agreed budget is pushed to ERPNext by default; Settings can switch it off."""
	frappe.db.set_single_value("Commercial Planning Settings", "auto_push_budget", 1)
