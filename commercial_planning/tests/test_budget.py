import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt

from commercial_planning.api import planning as planning_api
from commercial_planning.services import budget
from commercial_planning.tests.test_conversions import sales_order_from, submitted_quotation
from commercial_planning.tests.test_projects import make_project

VERSION = "Commercial Planning Version"
ITEM = "Commercial Planning Item"


class TestBudget(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")

	def planned_project(self):
		quotation = submitted_quotation()
		plan = planning_api.open_for("Quotation", quotation.name)
		make_project(sales_order_from(quotation), name=f"Budget test {frappe.generate_hash(length=6)}")
		version = frappe.get_all(VERSION, {"planning": plan}, pluck="name", order_by="version_no desc", limit=1)[0]
		return plan, version

	def test_push_creates_keeps_then_revises_the_project_budget(self):
		plan, version = self.planned_project()
		first = budget.push(version)
		self.assertTrue(first)
		self.assertEqual({r["state"] for r in first}, {"Created"})
		self.assertEqual(frappe.db.get_value(VERSION, version, "reference_role"), "Budget")
		project = frappe.db.get_value("Commercial Planning", plan, "project")
		self.assertEqual(flt(frappe.db.get_value("Project", project, "estimated_costing")), sum(r["amount"] for r in first))
		planned = sum(flt(r.cost_amount) for r in frappe.get_doc(VERSION, version).items if r.row_type in budget.COST_ROWS)
		self.assertAlmostEqual(sum(r["amount"] for r in first), planned, places=2)
		for row in first:
			self.assertEqual(flt(frappe.db.get_value("Budget", row["budget"], "budget_amount")), row["amount"])

		self.assertEqual({r["state"] for r in budget.push(version)}, {"Unchanged"})

		line = frappe.get_all(ITEM, {"parent": version, "row_type": "Cost Item", "cost_amount": [">", 0]}, ["name", "cost_amount"], limit=1)[0]
		frappe.db.set_value(ITEM, line.name, "cost_amount", flt(line.cost_amount) + 100)
		revised = [r for r in budget.push(version) if r["state"] == "Revised"]
		self.assertEqual(len(revised), 1)
		old = next(r["budget"] for r in first if r["account"] == revised[0]["account"])
		self.assertEqual(frappe.db.get_value("Budget", revised[0]["budget"], "revision_of"), old)
		self.assertEqual(frappe.db.get_value("Budget", old, "docstatus"), 2)

		frappe.db.set_single_value("Commercial Planning Settings", "budget_action", "Stop")
		stopped = budget.push(version)
		self.assertEqual({r["state"] for r in stopped}, {"Revised"})  # same amounts, new rule
		for row in stopped:
			self.assertEqual(frappe.db.get_value("Budget", row["budget"], "action_if_annual_budget_exceeded"), "Stop")

	def test_push_needs_a_project(self):
		quotation = submitted_quotation()
		plan = planning_api.open_for("Quotation", quotation.name)
		self.assertRaises(frappe.ValidationError, budget.push, f"{plan}-V01")
