"""Hidden links on Quotation: its Commercial Planner plan, and the cost template a quotation made from a
Document Template brings with it."""

import frappe

FIELDS = [
	{"fieldname": "cp_plan", "label": "Commercial Planner", "fieldtype": "Link", "options": "Commercial Planning",
	 "hidden": 1, "read_only": 1, "no_copy": 1, "print_hide": 1},
	{"fieldname": "cp_cost_template", "label": "Commercial Cost Template", "fieldtype": "Link",
	 "options": "Commercial Cost Template", "hidden": 1, "print_hide": 1},
]


def execute():
	for field in FIELDS:
		name = f"Quotation-{field['fieldname']}"
		if not frappe.db.exists("Custom Field", name):
			frappe.get_doc({"doctype": "Custom Field", "dt": "Quotation", "insert_after": "company", **field}).insert(ignore_permissions=True)
