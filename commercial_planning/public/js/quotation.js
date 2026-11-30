frappe.ui.form.on("Quotation", {
	refresh(frm) {
		commercial_planning.add_button(frm);
		commercial_planning.show_sync_notice(frm);
		link_plan(frm);
		keep_plan_in_template(frm);
		if (!frm._cp_plan_focus) {
			frm._cp_plan_focus = true;
			window.addEventListener("focus", () => link_plan(frm));
		}
	},
});

/** A plan opened on this quotation after the form loaded: keep the form's link current, so Save as Template captures it. */
function link_plan(frm) {
	if (frm.is_new()) return;
	frappe.call({
		method: "commercial_planning.api.planning.plan_for",
		args: { doctype: "Quotation", name: frm.doc.name },
		callback: (r) => {
			if (r.message && frm.doc.cp_plan !== r.message) frm.doc.cp_plan = r.message;
		},
	});
}

/** Save as Template copies only the fields the form's doctype metadata lists; add the plan link explicitly. */
function keep_plan_in_template(frm) {
	const manager = frm.toolbar && frm.toolbar.template_manager;
	if (!manager || manager._cp_plan_kept) return;
	manager._cp_plan_kept = true;
	const capture = manager._capture_template_data;
	manager._capture_template_data = function () {
		const data = capture.call(this);
		if (data && frm.doc.cp_plan) data.cp_plan = frm.doc.cp_plan;
		return data;
	};
}
