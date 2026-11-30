import frappe
from frappe import _

from commercial_planning.services import permissions


@frappe.whitelist(methods=["POST"])
def push(version, versions=None):
	"""Make this version the plan's Budget and push it to ERPNext Budgets against the plan's Project."""
	from commercial_planning.services import budget, workspace

	roles = (permissions.PROJECTS_MANAGER,) + permissions.ADMIN_ROLES
	permissions.require(permissions.has_any_role(roles), _("Only Commercial Management or a Projects Manager can push the budget"))
	if not all(frappe.has_permission("Budget", ptype) for ptype in ("create", "submit", "cancel")):
		frappe.throw(
			_("Pushing creates and revises ERPNext Budgets: you need Budget create, submit and cancel permission (for example the Accounts Manager role)"),
			frappe.PermissionError,
		)
	planning = frappe.db.get_value("Commercial Planning Version", version, "planning")
	frappe.has_permission("Commercial Planning", "write", doc=planning, throw=True)
	results = budget.push(version)
	return {"results": results, "workspace": workspace.get_workspace(planning, frappe.parse_json(versions) if versions else None)}
