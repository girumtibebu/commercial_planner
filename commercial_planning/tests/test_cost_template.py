import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt

from commercial_planning.api import planning as planning_api
from commercial_planning.tests.test_finance import cost_lines, latest_version, make_item
from commercial_planning.tests.test_projects import make_project

VERSION = "Commercial Planning Version"
TEMPLATE = "Commercial Cost Template"


class TestCostTemplate(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")

	def make_template(self, rows):
		name = f"CP test {frappe.generate_hash(length=6)}"
		frappe.get_doc({"doctype": TEMPLATE, "template_name": name, "items": rows}).insert()
		return name

	def client_line(self, item, qty=2):
		plan = planning_api.open_for("Project", make_project(name=f"Template {frappe.generate_hash(length=6)}").name)
		version = latest_version(plan)
		planning_api.apply_ops(version, [{"op": "add", "values": {"row_type": "Category", "description": "Stand", "item_code": item, "qty": qty}}])
		category = next(r for r in frappe.get_doc(VERSION, version).items if r.row_type == "Category")
		return version, category

	def test_template_lines_are_priced_from_the_item_and_scale_with_the_client_line(self):
		part = make_item("CP-TEST-PANEL", rate=40)
		template = self.make_template([{"item_code": part, "qty": 3}])
		version, category = self.client_line(make_item("CP-TEST-STAND", rate=0), qty=2)
		planning_api.apply_ops(version, [{"op": "load_template", "row_key": category.row_key, "template": template}])
		lines = [r for r in cost_lines(version) if r.parent_key == category.row_key]
		self.assertEqual([(r.item_code, flt(r.qty), flt(r.unit_cost)) for r in lines], [(part, 6, 40)])
		self.assertEqual(flt(frappe.get_doc(VERSION, version).total_cost), 240)

	def test_loading_again_replaces_the_template_lines_without_duplicates(self):
		part = make_item("CP-TEST-PANEL", rate=40)
		template = self.make_template([{"item_code": part, "qty": 1}])
		version, category = self.client_line(make_item("CP-TEST-STAND", rate=0))
		for _ in range(2):
			planning_api.apply_ops(version, [{"op": "load_template", "row_key": category.row_key, "template": template}])
		lines = [r for r in cost_lines(version) if r.parent_key == category.row_key]
		self.assertEqual(len(lines), 1)

	def test_loading_replaces_the_quote_priced_first_line(self):
		"""A plan opened from a quotation starts the client item's own line at the quote rate; a template replaces it."""
		from commercial_planning.tests.test_planning import make_quotation

		part = make_item("CP-TEST-PANEL", rate=40)
		template = self.make_template([{"item_code": part, "qty": 3}])
		quotation = make_quotation(((2, 1500),))
		plan = planning_api.open_for("Quotation", quotation.name)
		version = latest_version(plan)
		category = next(r for r in frappe.get_doc(VERSION, version).items if r.row_type == "Category")
		planning_api.apply_ops(version, [{"op": "load_template", "row_key": category.row_key, "template": template}])
		lines = [r for r in cost_lines(version) if r.parent_key == category.row_key]
		self.assertEqual([(r.item_code, flt(r.unit_cost)) for r in lines], [(part, 40)])

	def test_saving_a_quotation_template_keeps_its_costs_for_the_next_quotation(self):
		"""Save as Template on a planned quotation keeps its cost lines; a quotation made from that template gets them."""
		import json

		if not frappe.db.exists("DocType", "Document Template"):
			self.skipTest("Document Templates need Frappe v17")

		from commercial_planning.tests.test_planning import make_quotation

		part = make_item("CP-TEST-PANEL", rate=40)
		quotation = make_quotation(((2, 1500),))
		plan = planning_api.open_for("Quotation", quotation.name)
		self.assertEqual(frappe.db.get_value("Quotation", quotation.name, "cp_plan"), plan)
		version = latest_version(plan)
		category = next(r for r in frappe.get_doc(VERSION, version).items if r.row_type == "Category")
		planning_api.apply_ops(version, [{"op": "add", "parent_key": category.row_key,
			"values": {"row_type": "Cost Item", "item_code": part, "qty": 3, "unit_cost": 40, "description": "Panel"}}])
		template = frappe.get_doc({"doctype": "Document Template", "template_name": f"CP test {frappe.generate_hash(length=6)}",
			"reference_doctype": "Quotation", "data": json.dumps({"cp_plan": plan, "items": [{"item_code": category.item_code, "qty": 2, "rate": 1500}]})}).insert()
		data = json.loads(frappe.db.get_value("Document Template", template.name, "data"))
		self.assertNotIn("cp_plan", data)
		cost_name = data["cp_cost_template"]
		self.assertEqual([(r.item_code, flt(r.qty), flt(r.unit_cost)) for r in frappe.get_doc("Commercial Cost Template", cost_name).items],
			[(part, 3 / flt(category.qty), 40)])

		new_quotation = make_quotation(((2, 1500),))
		frappe.db.set_value("Quotation", new_quotation.name, "cp_cost_template", cost_name)
		new_plan = planning_api.open_for("Quotation", new_quotation.name)
		new_version = latest_version(new_plan)
		new_category = next(r for r in frappe.get_doc(VERSION, new_version).items if r.row_type == "Category")
		lines = [r for r in cost_lines(new_version) if r.parent_key == new_category.row_key]
		self.assertEqual([(r.item_code, flt(r.qty), flt(r.unit_cost)) for r in lines], [(part, 3, 40)])

	def test_an_override_cost_wins_and_an_unpriced_item_is_marked(self):
		priced = make_item("CP-TEST-PANEL", rate=40)
		unpriced = make_item("CP-TEST-NOPRICE", rate=0)
		template = self.make_template([{"item_code": priced, "qty": 1, "unit_cost": 55}, {"item_code": unpriced, "qty": 1}])
		version, category = self.client_line(make_item("CP-TEST-STAND", rate=0), qty=1)
		planning_api.apply_ops(version, [{"op": "load_template", "row_key": category.row_key, "template": template}])
		lines = {r.item_code: r for r in cost_lines(version) if r.parent_key == category.row_key}
		self.assertEqual(flt(lines[priced].unit_cost), 55)
		self.assertIn("no buying price", lines[unpriced].notes)
