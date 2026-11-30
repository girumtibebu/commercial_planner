import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, flt, nowdate

from commercial_planning.api import planning as planning_api
from commercial_planning.api import version as version_api
from commercial_planning.services import actuals, change_requests, finance, revisions, workspace
from commercial_planning.tests.test_conversions import sales_order_from, submitted_quotation
from commercial_planning.tests.test_projects import make_project

VERSION = "Commercial Planning Version"
PLAN = "Commercial Planning"
SETTINGS = "Commercial Planning Settings"


def cost_lines(version):
	return [row for row in frappe.get_doc(VERSION, version).items if row.row_type == "Cost Item"]


def latest_version(plan):
	return frappe.get_all(VERSION, {"planning": plan}, pluck="name", order_by="version_no desc", limit=1)[0]


def make_item(code, rate=0, stock=1):
	if not frappe.db.exists("Item", code):
		frappe.get_doc({"doctype": "Item", "item_code": code, "item_group": frappe.get_all("Item Group", {"is_group": 0}, pluck="name", limit=1)[0],
			"stock_uom": "Nos", "is_stock_item": stock, "valuation_rate": rate}).insert()
	return code


def make_supplier(name="CP Test Supplier"):
	if not frappe.db.exists("Supplier", name):
		frappe.get_doc({"doctype": "Supplier", "supplier_name": name, "supplier_group": frappe.get_all("Supplier Group", {"is_group": 0}, pluck="name", limit=1)[0]}).insert()
	return name


class TestFinance(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.set_single_value(SETTINGS, {"auto_push_budget": 1, "default_contingency_pct": 10, "budget_action": "Warn"})

	def won(self, unit_cost=400):
		"""A quotation (1 x 1000, 2 x 500) won as a Sales Order, its lines costed: the agreed cost is 3 x unit_cost."""
		quotation = submitted_quotation()
		plan = planning_api.open_for("Quotation", quotation.name)
		order = sales_order_from(quotation)
		version = latest_version(plan)
		planning_api.apply_ops(version, [{"op": "update", "row_key": r.row_key, "values": {"unit_cost": unit_cost}} for r in cost_lines(version)])
		order.submit()
		return plan, frappe.get_doc("Sales Order", order.name)

	def test_agreement_sets_contingency_and_pushes_the_budget(self):
		plan, _order = self.won()
		doc = frappe.get_doc(PLAN, plan)
		agreed = revisions.agreed_version(plan)
		self.assertTrue(doc.project)
		self.assertEqual(flt(doc.contingency), flt(flt(agreed.total_cost) * 0.1, 2))
		budgets = frappe.get_all("Budget", {"project": doc.project, "docstatus": 1}, ["budget_amount"])
		self.assertEqual(sum(flt(b.budget_amount) for b in budgets), flt(agreed.total_cost))
		self.assertEqual(flt(frappe.db.get_value("Project", doc.project, "estimated_costing")), flt(agreed.total_cost))

	def test_auto_push_can_be_switched_off(self):
		frappe.db.set_single_value(SETTINGS, "auto_push_budget", 0)
		plan, _order = self.won()
		project = frappe.db.get_value(PLAN, plan, "project")
		self.assertFalse(frappe.db.exists("Budget", {"project": project}))

	def test_client_billing_and_actual_margin(self):
		plan, order = self.won()
		invoice = frappe.get_doc("Sales Invoice", finance.draft_sales_invoice(plan, order.name))
		self.assertEqual(invoice.docstatus, 0)
		self.assertEqual(flt(finance.billing(frappe.get_doc(PLAN, plan))["drafts"]), flt(order.base_net_total))
		invoice.submit()
		summary = workspace.get_workspace(plan)["summary"]
		self.assertEqual(flt(summary["billed"]), flt(order.base_net_total))
		self.assertEqual(flt(summary["actual_margin"]), flt(summary["billed"]) - flt(summary["spent"]))
		self.assertRaises(frappe.ValidationError, finance.draft_sales_invoice, plan, order.name)  # nothing left to bill

	def test_supplier_invoice_and_advance_drafts(self):
		plan, _order = self.won()
		doc = frappe.get_doc(PLAN, plan)
		item = make_item("CP-TEST-SERVICE", stock=0)
		po = frappe.get_doc({
			"doctype": "Purchase Order", "company": doc.company, "supplier": make_supplier(),
			"transaction_date": nowdate(), "schedule_date": add_days(nowdate(), 5),
			"items": [{"item_code": item, "qty": 1, "rate": 700, "schedule_date": add_days(nowdate(), 5), "project": doc.project}],
		}).insert()
		po.submit()
		self.assertIn(po.name, finance.purchase_orders(doc))
		invoice = finance.draft_purchase_invoice(plan, po.name)
		self.assertEqual(frappe.db.get_value("Purchase Invoice", invoice, "docstatus"), 0)
		payment = finance.draft_advance(plan, po.name)
		self.assertEqual(frappe.db.get_value("Payment Entry", payment, "docstatus"), 0)
		row = next(r for r in finance.purchasing(doc) if r.name == po.name)
		self.assertEqual(len(row.invoices), 1)

	def test_line_expense_counts_on_its_line(self):
		plan, _order = self.won()
		version = revisions.agreed_version(plan).name
		line = cost_lines(version)[0]
		entry = frappe.get_doc("Journal Entry", finance.record_expense(version, line.row_key, 250, "Taxi to venue"))
		self.assertEqual(entry.docstatus, 0)
		entry.submit()
		actuals.sync(plan)
		booked = frappe.get_all("Commercial Planning Actual", {"planning": plan, "source_name": entry.name}, ["row_key", "amount"])
		self.assertEqual([(b.row_key, flt(b.amount)) for b in booked], [(line.row_key, 250)])

	def test_change_request_within_contingency_is_approved(self):
		plan, _order = self.won()
		left = change_requests.contingency_left(plan)
		self.assertGreater(left, 0)
		revision = version_api.create(plan, reason="Extra lighting", from_version=revisions.estimate_version(plan).name,
			version_name="CR 1", stage="Project", purpose="Revision")["version"]
		line = cost_lines(revision)[0]
		extra = flt(left / 2, 2)
		planning_api.apply_ops(revision, [{"op": "update", "row_key": line.row_key, "values": {"unit_cost": flt(line.unit_cost) + extra / flt(line.qty or 1)}}])
		doc = revisions.submit(frappe.get_doc(VERSION, revision))
		self.assertEqual(doc.revision_status, "Approved")
		self.assertAlmostEqual(flt(doc.contingency_used), extra, places=2)
		self.assertAlmostEqual(change_requests.contingency_left(plan), left - extra, places=2)

	def test_change_request_lines_are_added_to_the_sales_order(self):
		plan, order = self.won()
		revision = version_api.create(plan, reason="Client asked for a banner", from_version=revisions.estimate_version(plan).name,
			version_name="CR 2", stage="Project", purpose="Revision")["version"]
		item = make_item("CP-TEST-EXTRA", stock=0)
		planning_api.apply_ops(revision, [{"op": "add", "values": {"row_type": "Category", "description": "Extra banner", "item_code": item, "qty": 1, "rate": 300}}])
		doc = revisions.submit(frappe.get_doc(VERSION, revision))
		if doc.revision_status != "Approved":
			doc = revisions.approve(doc)
		before = len(order.items)
		result = change_requests.add_to_sales_order(frappe.get_doc(VERSION, revision))
		order.reload()
		self.assertEqual(len(order.items), before + 1)
		added = next(i for i in order.items if i.name == result["added"][0])
		self.assertEqual((added.item_name, flt(added.rate)), ("Extra banner", 300))
		row = next(r for r in frappe.get_doc(VERSION, revision).items if r.description == "Extra banner" and r.row_type == "Category")
		self.assertEqual(row.added_to_order, order.name)
		self.assertEqual(flt(revisions.agreed_totals(plan)["price"]), flt(revisions.agreed_version(plan).total_selling) + 300)
		self.assertRaises(frappe.ValidationError, change_requests.add_to_sales_order, frappe.get_doc(VERSION, revision))
