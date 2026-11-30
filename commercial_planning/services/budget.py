"""Push a plan version to ERPNext as the project budget.

The version's cost lines are totalled per expense account: the line item's default expense account for the
plan's company, else the company's default expense account. Each account gets one ERPNext Budget against the
plan's Project. A changed amount or rule revises that Budget the ERPNext way (cancel, then a new linked one).
The Project's estimated cost is set to the version's total, for ERPNext's Costing tab.
The agreed budget is pushed by itself when the Sales Order is submitted (setting "auto_push_budget")."""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, nowdate

PLAN = "Commercial Planning"
VERSION = "Commercial Planning Version"
SETTINGS = "Commercial Planning Settings"
COST_ROWS = ("Cost Item", "Adjustment")  # categories only hold their children's sum


def push(version_name, system=False):
	"""`system`: an automatic push (document events); the caller of a manual push checks Budget permissions."""
	from commercial_planning.services import version as version_service

	version = frappe.get_doc(VERSION, version_name)
	plan = frappe.get_doc(PLAN, version.planning)
	if not plan.project:
		frappe.throw(_("Link a Project to {0} before pushing its budget").format(plan.name))
	totals = account_totals(version, plan)
	if not totals:
		frappe.throw(_("{0} has no cost to budget").format(version.name))
	settings = frappe.get_single(SETTINGS)
	years = fiscal_years(plan)
	results = [apply(plan, account, amount, years, settings) for account, amount in sorted(totals.items())]
	set_estimate(plan.project, sum(totals.values()), system)
	version_service.set_reference_role(version, "Budget", system=True)
	return results


def auto_push(plan_name):
	"""The agreed budget becomes the Project's ERPNext budget once the plan has both. Quiet when not ready."""
	from commercial_planning.services import revisions

	if not cint(frappe.db.get_single_value(SETTINGS, "auto_push_budget")):  # on by default (patch auto_push_budget_on)
		return None
	if not frappe.db.get_value(PLAN, plan_name, "project"):
		return None
	agreed = revisions.agreed_version(plan_name)
	if not agreed or not any(flt(row.cost_amount) for row in agreed.items if row.row_type in COST_ROWS):
		return None
	results = push(agreed.name, system=True)
	lines = ", ".join(f"{r['account']}: {r['state']}" + (f" ({r['message']})" if r["message"] else "") for r in results)
	frappe.get_doc(PLAN, plan_name).add_comment("Info", _("Agreed budget pushed to ERPNext: {0}").format(lines))
	return results


def set_estimate(project, amount, system=False):
	"""ERPNext's Project Costing tab compares spend with this estimate."""
	if not system:
		frappe.has_permission("Project", "write", doc=project, throw=True)
	frappe.get_doc("Project", project).db_set("estimated_costing", flt(amount, 2))


def account_totals(version, plan):
	company_currency = frappe.get_cached_value("Company", plan.company, "default_currency")
	rate = 1 if plan.currency == company_currency else exchange_rate(plan.currency, company_currency)
	totals = {}
	for row in version.items:
		if row.row_type not in COST_ROWS or not flt(row.cost_amount):
			continue
		account = expense_account(row.item_code, plan.company)
		if not account:
			frappe.throw(_("Set a Default Expense Account on company {0}, or an expense account on item {1}").format(plan.company, row.item_code or row.description))
		totals[account] = totals.get(account, 0) + flt(row.cost_amount) * rate
	return {account: flt(amount, 2) for account, amount in totals.items() if flt(amount, 2) > 0}


def item_account(item_code, company):
	if not item_code:
		return None
	return frappe.db.get_value("Item Default", {"parent": item_code, "company": company}, "expense_account")


def expense_account(item_code, company):
	"""The account a cost line books to: its item's, else the company default."""
	return item_account(item_code, company) or frappe.get_cached_value("Company", company, "default_expense_account")


def exchange_rate(from_currency, to_currency):
	from erpnext.setup.utils import get_exchange_rate

	rate = flt(get_exchange_rate(from_currency, to_currency))
	if not rate:
		frappe.throw(_("No exchange rate from {0} to {1}").format(from_currency, to_currency))
	return rate


def fiscal_years(plan):
	from erpnext.accounts.utils import get_fiscal_year

	start, end = frappe.db.get_value("Project", plan.project, ["expected_start_date", "expected_end_date"])
	start = getdate(start or nowdate())
	end = max(getdate(end or start), start)
	return get_fiscal_year(start, company=plan.company)[0], get_fiscal_year(end, company=plan.company)[0]


def apply(plan, account, amount, years, settings):
	"""Create, update or revise the project's Budget for one account. Errors are reported, not raised."""
	wanted = actions(settings)
	existing = frappe.get_all(
		"Budget",
		{"budget_against": "Project", "project": plan.project, "company": plan.company, "account": account, "docstatus": ["<", 2]},
		["name", "docstatus", "budget_amount", *wanted],
		order_by="creation desc",
		limit=1,
	)
	current = existing[0] if existing else None
	same_rules = current and all((current.get(field) or None) == (value or None) for field, value in wanted.items())
	if current and current.docstatus == 1 and flt(current.budget_amount, 2) == amount and same_rules:
		return result(account, amount, "Unchanged", current.name)
	frappe.db.savepoint("cp_budget")
	try:
		if current and current.docstatus == 1:
			doc, state = revision_of(current.name), "Revised"
		elif current:
			doc, state = frappe.get_doc("Budget", current.name), "Updated"
		else:
			doc, state = new_budget(plan, account, years), "Created"
		doc.budget_amount = amount
		doc.update(wanted)
		doc.flags.ignore_permissions = True  # a manual push checked Budget rights first; an automatic one is the system's
		if doc.is_new():
			doc.insert()
		else:
			doc.save()
		doc.submit()
	except frappe.ValidationError as err:
		frappe.db.rollback(save_point="cp_budget")
		frappe.clear_last_message()
		return result(account, amount, "Error", current.name if current else None, frappe.utils.strip_html(str(err)))
	return result(account, amount, state, doc.name)


def revision_of(name):
	"""ERPNext's Revise Budget: cancel the Budget and start a linked copy (not yet saved)."""
	old = frappe.get_doc("Budget", name)
	old.flags.ignore_permissions = True
	old.cancel()
	new = frappe.copy_doc(old)
	new.docstatus = 0
	new.revision_of = old.name
	return new


def new_budget(plan, account, years):
	return frappe.get_doc(
		{
			"doctype": "Budget",
			"budget_against": "Project",
			"project": plan.project,
			"company": plan.company,
			"account": account,
			"from_fiscal_year": years[0],
			"to_fiscal_year": years[1],
			"distribution_frequency": "Monthly",
			"distribute_equally": 1,
		}
	)


def actions(settings):
	"""The Budget's checks, from Commercial Planning Settings. A change here revises pushed Budgets."""
	action = settings.budget_action or "Warn"
	on_po = 1 if settings.budget_on_purchase_order else 0
	rules = {
		"applicable_on_booking_actual_expenses": 1,
		"action_if_annual_budget_exceeded": action,
		"action_if_accumulated_monthly_budget_exceeded": "Ignore",  # project spend is not spread evenly over months
		"applicable_on_purchase_order": on_po,
	}
	if on_po:  # ERPNext fills its own PO defaults when the check is off, and ignores them
		rules.update({"action_if_annual_budget_exceeded_on_po": action, "action_if_accumulated_monthly_budget_exceeded_on_po": "Ignore"})
	return rules


def result(account, amount, state, budget=None, message=None):
	return {"account": account, "amount": amount, "state": state, "budget": budget, "message": message}
