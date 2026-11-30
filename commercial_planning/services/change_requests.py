"""Change requests after the job is won: urgent requests and scope changes, made as a budget revision.

- A revision is the change request: new client lines (the extra scope) and their cost lines.
- Contingency first: a cost increase that fits in the plan's remaining contingency is approved at once and
  drawn from it. Otherwise the approval rule decides (Settings thresholds): within it, approved at once;
  beyond it, the approver role decides (see revisions.submit).
- Approved client lines with a price are added to the won Sales Order with ERPNext's Update Items, so the
  order keeps its name and links, and its version history records the change. Each planner line keeps the
  order row it became (added_to_order, order_item)."""

import json

import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate

PLAN = "Commercial Planning"
VERSION = "Commercial Planning Version"
SETTINGS = "Commercial Planning Settings"
CATEGORY = "Category"


# ------------------------------------------------------------------ contingency
def contingency_used(planning):
	return flt(
		frappe.db.sql(
			f"select sum(contingency_used) from `tab{VERSION}` where planning = %s and revision_status = 'Approved'", planning
		)[0][0]
	)


def contingency_left(planning):
	return flt(frappe.db.get_value(PLAN, planning, "contingency")) - contingency_used(planning)


def default_contingency(planning):
	"""On agreement, a plan without a contingency gets the Settings percentage of the agreed cost."""
	from commercial_planning.services import revisions

	pct = flt(frappe.db.get_single_value(SETTINGS, "default_contingency_pct"))
	agreed = revisions.agreed_version(planning)
	if not pct or not agreed or flt(frappe.db.get_value(PLAN, planning, "contingency")):
		return None
	amount = flt(flt(agreed.total_cost) * pct / 100, 2)
	frappe.db.set_value(PLAN, planning, "contingency", amount, update_modified=False)
	return amount


def covered_by_contingency(revision):
	"""The cost increase over the current Estimate, when the remaining contingency covers it; else None."""
	from commercial_planning.services import revisions

	increase = flt(revision.total_cost) - flt(revisions.estimate_version(revision.planning).total_cost)
	if increase <= 0 or increase > contingency_left(revision.planning):
		return None
	return flt(increase, 2)


# ------------------------------------------------------------------ the won order
def lines_to_add(version, row_keys=None):
	"""Client lines added after agreement, priced, and not yet on any order."""
	wanted = set(row_keys or [])
	return [
		row
		for row in version.items
		if row.row_type == CATEGORY
		and not row.parent_key
		and row.after_agreement
		and not row.get("added_to_order")
		and not row.variation_order
		and flt(row.rate) > 0
		and (not wanted or row.row_key in wanted)
	]


def add_to_sales_order(version, row_keys=None):
	"""Add an approved change request's priced client lines to the won Sales Order (Update Items)."""
	from erpnext.controllers.accounts_controller import update_child_qty_rate

	from commercial_planning.services.quote_sync import units_to_item

	if version.revision_status != "Approved":
		frappe.throw(_("Approve {0} before adding it to the Sales Order").format(version.name))
	plan = frappe.get_doc(PLAN, version.planning)
	if not plan.sales_order:
		frappe.throw(_("The plan has no Sales Order"))
	rows = lines_to_add(version, row_keys)
	if not rows:
		frappe.throw(_("No priced client lines in {0} are waiting to be added").format(version.name))
	order = frappe.get_doc("Sales Order", plan.sales_order)
	if order.docstatus != 1:
		frappe.throw(_("{0} is not submitted").format(order.name))
	service_item = frappe.db.get_single_value(SETTINGS, "default_service_item")
	delivery = max(getdate(order.delivery_date or nowdate()), getdate(nowdate()))
	before = {item.name for item in order.items}
	keep = [
		{"docname": item.name, "item_code": item.item_code, "qty": item.qty, "rate": item.rate, "uom": item.uom,
		 "conversion_factor": item.conversion_factor, "delivery_date": str(item.delivery_date or delivery)}
		for item in order.items
	]
	new = []
	for row in rows:
		item_code = row.item_code or service_item
		if not item_code:
			frappe.throw(_("Set an item on {0}, or a default service item in Settings").format(row.description))
		new.append({"item_code": item_code, "qty": units_to_item(row, "Sales Order Item")["qty"], "rate": flt(row.rate),
			"uom": row.uom or frappe.db.get_value("Item", item_code, "stock_uom"), "conversion_factor": 1,
			"delivery_date": str(delivery)})
	update_child_qty_rate("Sales Order", json.dumps(keep + new), order.name)
	added = [item for item in frappe.get_doc("Sales Order", order.name).items if item.name not in before]
	for row, item in zip(rows, added):
		# the order row shows the planner's wording, not the service item's name
		frappe.db.set_value("Sales Order Item", item.name, {"item_name": row.description[:140], "description": row.description})
		frappe.db.sql(
			f"""update `tabCommercial Planning Item` item join `tab{VERSION}` ver on ver.name = item.parent
			set item.added_to_order = %s, item.order_item = %s where ver.planning = %s and item.row_key = %s""",
			(order.name, item.name, plan.name, row.row_key),
		)
	names = ", ".join(row.description for row in rows)
	note = _("Change request {0} added to {1}: {2}").format(version.name, order.name, names)
	frappe.get_doc(PLAN, plan.name).add_comment("Info", note)
	frappe.get_doc("Sales Order", order.name).add_comment("Info", note)
	return {"sales_order": order.name, "added": [item.name for item in added]}
