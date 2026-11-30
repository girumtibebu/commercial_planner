import json

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, flt, nowdate

from commercial_planning.api import planning as planning_api
from commercial_planning.tests.test_finance import cost_lines, latest_version, make_item
from commercial_planning.tests.test_planning import make_quotation

VERSION = "Commercial Planning Version"


def apply_template_to_new_quotation(template_name):
	"""What Desk does on Templates > pick: copy the template's fields and items onto a new Quotation, then save it."""
	data = json.loads(frappe.db.get_value("Document Template", template_name, "data"))
	base = make_quotation(((1, 1),))
	doc = frappe.get_doc({
		"doctype": "Quotation", "quotation_to": "Customer", "party_name": base.party_name, "company": base.company,
		"transaction_date": nowdate(), "valid_till": add_days(nowdate(), 30),
	})
	for key, value in data.items():
		if key == "items":
			for row in value:
				doc.append("items", row)
		else:
			doc.set(key, value)
	return doc.insert()


class TestQuoteTemplates(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		if not frappe.db.exists("DocType", "Document Template"):
			self.skipTest("Document Templates need Frappe v17")

	def planned_quotation_with_costs(self):
		part = make_item("CP-TEST-PANEL", rate=40)
		quotation = make_quotation(((2, 1500),))
		plan = planning_api.open_for("Quotation", quotation.name)
		version = latest_version(plan)
		category = next(r for r in frappe.get_doc(VERSION, version).items if r.row_type == "Category")
		planning_api.apply_ops(version, [{"op": "add", "parent_key": category.row_key, "values": {
			"row_type": "Cost Item", "item_code": part, "qty": 3, "unit_cost": 40, "description": "Panel"}}])
		return quotation, plan, category, part

	def save_as_template(self, quotation, plan, name):
		"""Desk's Save as Template: the captured fields (items and the plan link the form adds)."""
		items = [{"item_code": i.item_code, "quantity": i.quantity, "rate": i.rate} for i in quotation.items]
		return frappe.get_doc({"doctype": "Document Template", "template_name": name, "reference_doctype": "Quotation",
			"data": json.dumps({"cp_plan": plan, "items": items})}).insert()

	def test_template_stores_the_cost_template_and_no_plan_link(self):
		quotation, plan, _category, _part = self.planned_quotation_with_costs()
		template = self.save_as_template(quotation, plan, f"CP sample {frappe.generate_hash(length=6)}")
		data = json.loads(frappe.db.get_value("Document Template", template.name, "data"))
		self.assertNotIn("cp_plan", data)
		self.assertTrue(data.get("cp_cost_template"), data)
		self.assertTrue(frappe.db.exists("Commercial Cost Template", data["cp_cost_template"]))

	def test_a_priced_first_line_of_the_quoted_item_is_saved(self):
		"""The first line carries the quoted item; once the planner prices it, the template must keep that cost."""
		from commercial_planning.services import quote_templates

		quotation = make_quotation(((2, 1500),))
		plan = planning_api.open_for("Quotation", quotation.name)
		version = latest_version(plan)
		category = next(r for r in frappe.get_doc(VERSION, version).items if r.row_type == "Category")
		first = next(r for r in cost_lines(version) if r.parent_key == category.row_key)
		planning_api.apply_ops(version, [{"op": "update", "row_key": first.row_key, "values": {"unit_cost": 800}}])
		rows = quote_templates.template_rows(plan)
		self.assertEqual([(r["item_code"], flt(r["qty"]), flt(r["unit_cost"])) for r in rows], [(category.item_code, 1, 800)])

	def test_quotation_from_template_gets_its_items_and_planner_costs(self):
		quotation, plan, category, part = self.planned_quotation_with_costs()
		template = self.save_as_template(quotation, plan, f"CP sample {frappe.generate_hash(length=6)}")
		new = apply_template_to_new_quotation(template.name)
		stored = json.loads(frappe.db.get_value("Document Template", template.name, "data"))
		self.assertEqual(frappe.db.get_value("Quotation", new.name, "cp_cost_template"), stored["cp_cost_template"])
		self.assertEqual([i.item_code for i in new.items], [category.item_code])
		self.assertEqual(flt(new.items[0].qty), flt(quotation.items[0].qty))  # the quoted quantity carries over
		new_plan = planning_api.open_for("Quotation", new.name)
		new_version = latest_version(new_plan)
		new_category = next(r for r in frappe.get_doc(VERSION, new_version).items if r.row_type == "Category")
		lines = [r for r in cost_lines(new_version) if r.parent_key == new_category.row_key]
		self.assertEqual([(r.item_code, flt(r.qty), flt(r.unit_cost)) for r in lines], [(part, 3, 40)])
