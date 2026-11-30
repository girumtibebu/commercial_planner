from frappe.model.document import Document


class CommercialPlanningExpense(Document):
	"""Links a cost line to the Journal Entry drafted for an expense paid on it (see services/finance.py)."""
