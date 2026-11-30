"""A Quotation's Document Template carries its planner costs: saving it copies the plan's cost lines into a
Commercial Cost Template, and the template's data points at that cost template for the next quotation."""

import json

import frappe
from frappe import _
from frappe.utils import flt

VERSION = "Commercial Planning Version"
CATEGORY, COST_ITEM = "Category", "Cost Item"


def saved(doc, method=None):
	"""Document Template after insert: a quotation template saved from a planned quotation keeps its costs."""
	if doc.reference_doctype != "Quotation":
		return
	data = json.loads(doc.data or "{}")
	plan = data.pop("cp_plan", None)
	if not plan:
		return
	rows = template_rows(plan)
	if rows:
		template = frappe.get_doc({
			"doctype": "Commercial Cost Template", "template_name": f"{doc.template_name} · {doc.name}",
			"description": _("Costs saved with the quotation template {0}").format(doc.template_name),
			"items": rows,
		}).insert(ignore_permissions=True)
		data["cp_cost_template"] = template.name
	frappe.db.set_value("Document Template", doc.name, "data", json.dumps(data))


def template_rows(plan):
	"""Cost lines of the plan's latest version, per client line. A client line's untouched first line (its item at the
	quote rate, no note) is left out: the template's lines replace it."""
	version = frappe.get_doc(VERSION, frappe.get_all(VERSION, {"planning": plan}, pluck="name", order_by="version_no desc", limit=1)[0])
	categories = {row.row_key: row for row in version.items if row.row_type == CATEGORY}
	rows = []
	for line in version.items:
		category = categories.get(line.parent_key)
		if line.row_type != COST_ITEM or not category or not line.item_code:
			continue
		untouched = line.item_code == category.item_code and not line.notes and flt(line.unit_cost) == flt(category.rate)
		if untouched:  # still the quoted item at its quote rate: a placeholder, not a cost
			continue
		rows.append({
			"item_code": line.item_code, "description": line.description,
			"qty": flt(line.qty) / (flt(category.qty) or 1), "unit_cost": flt(line.unit_cost),
			"for_item": category.item_code,
		})
	return rows


def clear_foreign_plan(doc, method=None):
	"""A template's stored plan link (from Update, which skips the save hook) must not point at another quotation's plan."""
	if doc.get("cp_plan") and frappe.db.get_value("Commercial Planning", doc.cp_plan, "quotation") != doc.name:
		doc.cp_plan = None
