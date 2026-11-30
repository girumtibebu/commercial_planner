"""Finance page: read the plan's money, and draft ERPNext documents from it. Drafting needs the user's own
ERPNext rights for that document (Sales Invoice, Purchase Invoice, Payment Entry, Journal Entry)."""

import frappe
from frappe import _

from commercial_planning.services import finance, permissions

PLAN = "Commercial Planning"


def require_plan(plan, ptype="read"):
	permissions.require(permissions.can_view_plans(), _("You do not have access to Commercial Planning"))
	frappe.has_permission(PLAN, ptype, doc=plan, throw=True)


@frappe.whitelist()
def get_finance(plan):
	require_plan(plan)
	return finance.overview(plan)


@frappe.whitelist(methods=["POST"])
def draft_sales_invoice(plan, sales_order):
	require_plan(plan, "write")
	return finance.draft_sales_invoice(plan, sales_order)


@frappe.whitelist(methods=["POST"])
def draft_purchase_invoice(plan, purchase_order):
	require_plan(plan, "write")
	return finance.draft_purchase_invoice(plan, purchase_order)


@frappe.whitelist(methods=["POST"])
def draft_advance(plan, purchase_order):
	require_plan(plan, "write")
	return finance.draft_advance(plan, purchase_order)


@frappe.whitelist(methods=["POST"])
def record_expense(version, row_key, amount, description=None, posting_date=None):
	plan = frappe.db.get_value("Commercial Planning Version", version, "planning")
	require_plan(plan, "write")
	return finance.record_expense(version, row_key, amount, description, posting_date)
