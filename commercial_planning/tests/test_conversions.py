import frappe
from erpnext.selling.doctype.quotation.mapper import make_sales_order
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, flt, nowdate

from commercial_planning.api import planning as planning_api
from commercial_planning.api import version as version_api
from commercial_planning.tests.test_planning import make_quotation

VERSION = "Commercial Planning Version"
PLAN = "Commercial Planning"


def submitted_quotation(rates=((1, 1000), (2, 500))):
	quotation = make_quotation(rates)
	quotation.submit()
	return quotation


def sales_order_from(quotation, qty=None):
	order = make_sales_order(quotation.name)
	order.delivery_date = add_days(nowdate(), 10)
	for item in order.items:
		item.delivery_date = order.delivery_date
	if qty:
		order.items[0].qty = qty
	return order.insert()


class TestConversions(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")

	def planned_quotation(self, rates=((1, 1000), (2, 500)), cost=None):
		"""Plan on a draft quotation, cost it, then submit (submit locks the version as Round 1)."""
		quotation = make_quotation(rates)
		plan = planning_api.open_for("Quotation", quotation.name)
		if cost is not None:
			lines = [row for row in frappe.get_doc(VERSION, f"{plan}-V01").items if row.row_type == "Cost Item"]
			planning_api.apply_ops(f"{plan}-V01", [{"op": "update", "row_key": r.row_key, "values": {"unit_cost": cost}} for r in lines])
		quotation.reload()
		quotation.submit()
		return quotation, plan, frappe.get_doc(VERSION, f"{plan}-V01")

	def test_sales_order_adds_a_version_and_freezes_the_quotation_version(self):
		quotation, plan, v1 = self.planned_quotation(cost=700)
		self.assertEqual((v1.status, v1.lock_kind, v1.version_name), ("Frozen", "Round", "Round 1"))
		order = sales_order_from(quotation, qty=3)
		plan_doc = frappe.get_doc(PLAN, plan)
		self.assertEqual((plan_doc.sales_order, plan_doc.current_stage), (order.name, "Sales Order"))
		v1, v2 = (frappe.get_doc(VERSION, f"{plan}-V0{n}") for n in (1, 2))
		self.assertEqual((v1.status, v2.status), ("Frozen", "Working"))
		self.assertEqual((v2.stage, v2.purpose, v2.created_from_version), ("Sales Order", "Pricing", v1.name))
		self.assertEqual((v2.source_doctype, v2.source_name), ("Sales Order", order.name))
		self.assertEqual({link.link_doctype for link in v2.item_links}, {"Sales Order Item"})
		self.assertEqual(flt(v2.total_selling), flt(order.net_total))
		category = next(row for row in v2.items if row.row_type == "Category")
		line = next(row for row in v2.items if row.parent_key == category.row_key)
		self.assertEqual((flt(category.qty), flt(line.qty), flt(line.unit_cost)), (3, 3, 700))  # qty follows, edited cost is kept
		self.assertEqual(flt(v1.total_selling), 2000)  # the quotation version keeps what was quoted
		self.assertEqual(planning_api.open_for("Sales Order", order.name), plan)

	def test_sales_order_without_a_quotation_starts_its_own_plan(self):
		source = submitted_quotation()
		order = make_sales_order(source.name)
		for item in order.items:
			item.prevdoc_docname = None
			item.quotation_item = None
			item.delivery_date = add_days(nowdate(), 10)
		order.delivery_date = add_days(nowdate(), 10)
		order.insert()
		plan = planning_api.open_for("Sales Order", order.name)
		version = frappe.get_doc(VERSION, f"{plan}-V01")
		self.assertEqual((version.stage, version.status, version.source_name), ("Sales Order", "Working", order.name))
		self.assertEqual(frappe.db.get_value(PLAN, plan, "created_from"), "Sales Order")
		self.assertEqual(flt(version.total_selling), flt(order.net_total))

	def test_a_second_sales_order_is_not_attached(self):
		quotation, plan, _v1 = self.planned_quotation()
		first = sales_order_from(quotation)
		second = sales_order_from(quotation)
		self.assertEqual(frappe.db.get_value(PLAN, plan, "sales_order"), first.name)
		self.assertEqual(frappe.db.count(VERSION, {"planning": plan}), 2)
		self.assertIsNone(frappe.db.get_value(PLAN, {"sales_order": second.name}))

	def test_amended_quotation_is_followed(self):
		quotation, plan, v1 = self.planned_quotation(cost=400)
		quotation.reload()
		quotation.cancel()
		amended = frappe.copy_doc(quotation)
		amended.docstatus = 0
		amended.amended_from = quotation.name
		amended.workflow_state = None  # as desk Amend does; the workflow sets its first state
		amended.items[0].quantity = 2
		amended.insert()
		plan_doc = frappe.get_doc(PLAN, plan)
		self.assertEqual(plan_doc.quotation, amended.name)
		v1, v2 = (frappe.get_doc(VERSION, f"{plan}-V0{n}") for n in (1, 2))
		self.assertEqual((v1.lock_kind, v2.status, v2.source_name, v2.purpose), ("Round", "Working", amended.name, "Revision"))
		self.assertEqual({link.link_name for link in v2.item_links}, {item.name for item in amended.items})
		self.assertEqual(flt(v2.total_selling), flt(amended.net_total))
		category = next(row for row in v2.items if row.row_type == "Category")
		self.assertEqual(flt(category.qty), 2)
		self.assertEqual(planning_api.open_for("Quotation", amended.name), plan)

	def test_sync_now_applies_changed_qty_and_rate(self):
		"""Sync now takes changed qty and rate from the draft Quotation, not only new rows."""
		from commercial_planning.services import sync

		from commercial_planning.tests.test_finance import latest_version
		from commercial_planning.tests.test_planning import make_quotation

		quotation = make_quotation(((2, 1500),))
		plan = planning_api.open_for("Quotation", quotation.name)
		version = latest_version(plan)
		quotation.reload()
		quotation.items[0].quantity = 5
		quotation.items[0].rate = 999
		quotation.save()
		planning_api.sync_quotation(version)
		revision = frappe.get_doc(VERSION, version)
		self.assertEqual(sync.get_status(revision)["changes"], [])

	def test_sync_now_removes_lines_gone_from_the_quotation_and_adds_new_ones(self):
		from commercial_planning.services import sync
		from commercial_planning.tests.test_finance import latest_version
		from commercial_planning.tests.test_planning import make_quotation

		quotation = make_quotation(((1, 1500), (1, 800)))
		plan = planning_api.open_for("Quotation", quotation.name)
		version = latest_version(plan)
		quotation.reload()
		removed_item = quotation.items[1].item_code
		quotation.remove(quotation.items[1])
		quotation.save()
		planning_api.sync_quotation(version)
		revision = frappe.get_doc(VERSION, version)
		self.assertFalse(any(row.row_type == "Category" and row.item_code == removed_item for row in revision.items))
		self.assertTrue(sync.get_status(revision)["in_sync"])

	def test_revised_quotation_is_followed(self):
		"""ERPNext's Revise (-R1) is a new Quotation: the plan follows it like an amendment, not as a second plan."""
		try:
			from erpnext.selling.doctype.quotation.mapper import make_revision
		except ImportError:
			self.skipTest("Quotation revisions need ERPNext v17")

		quotation, plan, _v1 = self.planned_quotation(cost=400)
		quotation.reload()
		revision = make_revision(quotation.name).insert()
		self.assertEqual(frappe.get_doc(PLAN, plan).quotation, revision.name)
		self.assertEqual(frappe.db.count(PLAN, {"quotation": revision.name}), 1)
		self.assertEqual(frappe.db.get_value("Quotation", revision.name, "cp_plan"), plan)
		v2 = frappe.get_doc(VERSION, f"{plan}-V02")
		self.assertEqual((v2.source_name, v2.purpose), (revision.name, "Revision"))
		self.assertEqual(planning_api.open_for("Quotation", revision.name), plan)

	def test_submitted_quotation_gets_a_new_version_without_cancel(self):
		"""ERPNext's New Version keeps the submitted quotation and adds a draft <name>-R1; the plan adds V02 for it,
		and submitting the revision locks that version as Round 2. Nothing is cancelled."""
		try:
			from erpnext.selling.doctype.quotation.mapper import make_revision
		except ImportError:
			self.skipTest("Quotation revisions need ERPNext v17")

		quotation, plan, v1 = self.planned_quotation(cost=400)
		quotation.reload()
		revision = make_revision(quotation.name).insert()
		quotation.reload()
		self.assertEqual(quotation.docstatus, 1)  # the original stays submitted
		self.assertEqual(frappe.get_doc(PLAN, plan).quotation, revision.name)
		v1, v2 = (frappe.get_doc(VERSION, f"{plan}-V0{n}") for n in (1, 2))
		self.assertEqual((v1.lock_kind, v1.round_no), ("Round", 1))
		self.assertEqual((v2.status, v2.purpose, v2.source_name), ("Working", "Revision", revision.name))

		revision.reload()
		revision.submit()
		v2 = frappe.get_doc(VERSION, f"{plan}-V02")
		self.assertEqual((v2.lock_kind, v2.round_no, v2.status), ("Round", 2, "Frozen"))
		self.assertEqual(frappe.get_doc(VERSION, f"{plan}-V01").lock_kind, "Round")

	def test_create_version_can_apply_changes_from_the_document(self):
		quotation, plan, _v1 = self.planned_quotation()
		order = sales_order_from(quotation)
		v2 = frappe.get_doc(VERSION, f"{plan}-V02")
		order.items[0].qty = 5
		order.save()
		status = planning_api.get_workspace(plan, [v2.name])["sync"][v2.name]
		self.assertEqual(status["changes"][0]["qty"], [1, 5])
		created = version_api.create(plan, reason="Client changed the order", from_version=v2.name, version_name="Order change", stage="Sales Order", purpose="Revision", apply_source_changes=1)
		v3 = frappe.get_doc(VERSION, created["version"])
		category = next(row for row in v3.items if row.row_type == "Category")
		self.assertEqual((flt(category.qty), flt(v3.total_selling)), (5, flt(order.net_total)))
		self.assertEqual(flt(frappe.db.get_value(VERSION, v2.name, "total_selling")), 1000 + 1000)  # the earlier version is untouched
