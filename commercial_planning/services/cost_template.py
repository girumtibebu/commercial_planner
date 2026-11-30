"""Cost lines from a Commercial Cost Template. A row's cost is its override, else the item's buying price."""

import frappe
from frappe import _
from frappe.utils import flt

BUYING_LIST = "Standard Buying"  # the price list of what we pay suppliers


def item_cost(item_code):
	"""The buying price, else the item's valuation rate; 0 when neither is set."""
	price = frappe.db.get_value("Item Price", {"item_code": item_code, "price_list": BUYING_LIST}, "price_list_rate")
	return flt(price or frappe.db.get_value("Item", item_code, "valuation_rate"))


def load_for_categories(version_name, template_name):
	"""Load a cost template on every client line of a version (the rows for each line's item)."""
	from commercial_planning.api import planning as planning_api

	keys = frappe.get_all("Commercial Planning Item", {"parent": version_name, "row_type": "Category"}, pluck="row_key")
	if keys:
		planning_api.apply_ops(version_name, [{"op": "load_template", "row_key": key, "template": template_name} for key in keys])


def line_values(template_name, category):
	"""One cost line per template row, scaled by the client line's qty. Unpriced rows are marked in their notes."""
	from commercial_planning.services.tree import COST_ITEM, new_row_key

	template = frappe.get_doc("Commercial Cost Template", template_name)
	label = _("From {0}").format(template.name)
	lines = []
	for row in template.items:
		if row.for_item and row.for_item != category.item_code:
			continue
		unit = flt(row.unit_cost) or item_cost(row.item_code)
		notes = label if unit else _("{0} · no buying price").format(label)
		lines.append({
			"row_type": COST_ITEM, "row_key": new_row_key(), "notes": notes,
			"description": row.description or frappe.db.get_value("Item", row.item_code, "item_name"),
			"item_code": row.item_code, "qty": flt(row.qty or 1) * flt(category.qty or 1),
			"days": category.days or 1, "uom": category.uom, "unit_cost": unit, "pricing_basis": "Manual",
		})
	return lines
