// X-SHA: persetujuan 2 lapis (Atasan -> HRD) untuk cuti/izin, ganti shift, dan koreksi absen di desk.
// Aturannya di server (hrms/xsha/approval.py); tombol di sini hanya memanggil API yang sama
// dengan aplikasi X-PEOPLE dan link WA.

["Leave Application", "Shift Request", "Attendance Request"].forEach((doctype) => {
	frappe.ui.form.on(doctype, {
		refresh(frm) {
			if (frm.is_new() || frm.doc.docstatus !== 0) return;

			frappe
				.call("hrms.xsha.approval.get_approval_actions", { doctype: doctype, name: frm.doc.name })
				.then(({ message: info }) => {
					if (!info || !info.stage) return;

					const waiting =
						info.stage === "hrd"
							? __("Waiting for HR approval")
							: __("Waiting for supervisor approval ({0})", [info.approver || "-"]);
					frm.dashboard.add_comment(waiting, "blue", true);

					const run = (method) =>
						frappe
							.call({
								method: "hrms.xsha.approval." + method,
								args: { doctype: doctype, name: frm.doc.name },
								freeze: true,
							})
							.then(() => frm.reload_doc());

					if (info.can_approve) {
						const label = info.stage === "hrd" ? __("Approve (HR)") : __("Approve (Supervisor)");
						frm.add_custom_button(
							label,
							() => frappe.confirm(__("Approve this request?"), () => run("approve")),
							__("Actions")
						);
					}
					if (info.can_reject) {
						frm.add_custom_button(
							__("Reject"),
							() => frappe.confirm(__("Reject this request?"), () => run("reject")),
							__("Actions")
						);
					}
				});
		},
	});
});

// X-SHA: Pending Off (libur memotong saldo PJK / Perdin 9 jam/hari). Info sisa saldo untuk atasan/HRD
// sebelum menyetujui; aturan dan pemotongan saldo ada di hrms/xsha/pending_off.py.
frappe.ui.form.on("Leave Application", {
	refresh: xsha_pending_off_info,
	leave_type: xsha_pending_off_info,
	from_date: xsha_pending_off_info,
	to_date: xsha_pending_off_info,
	half_day: xsha_pending_off_info,
	half_day_date: xsha_pending_off_info,
	pending_off_sumber: xsha_pending_off_info,
});

function xsha_pending_off_info(frm) {
	const doc = frm.doc;
	frm.set_intro("");
	const adaSumber = frm.fields_dict.pending_off_sumber;
	if (adaSumber) frm.toggle_display("pending_off_sumber", false);
	if (!doc.employee || !doc.leave_type) return;

	frappe
		.call({
			method: "hrms.xsha.pending_off.cek_saldo",
			args: {
				employee: doc.employee,
				leave_type: doc.leave_type,
				from_date: doc.from_date,
				to_date: doc.to_date,
				half_day: doc.half_day ? 1 : 0,
				half_day_date: doc.half_day ? doc.half_day_date : null,
				name: frm.is_new() ? null : doc.name,
				sumber: doc.pending_off_sumber || "PJK",
			},
		})
		.then(({ message: d }) => {
			if (!d || !d.pending_off) return;
			if (adaSumber) frm.toggle_display("pending_off_sumber", true);
			if (doc.docstatus !== 0) return;
			let msg;
			if (d.sumber === "PJK") {
				msg = __("Pending Off: saldo PJK tersedia {0} jam, dibutuhkan {1} jam ({2} hari x {3} jam).", [
					d.tersedia,
					d.butuh,
					d.hari,
					d.jam_per_hari,
				]);
			} else {
				msg = __(
					"Pending Off ({0}): saldo perdin berlaku {1} jam, PJK {2} jam. Dibutuhkan {3} jam = perdin {4} + PJK {5}.",
					[__(d.sumber), d.tersedia_perdin, d.tersedia, d.butuh, d.jam_perdin, d.jam_pjk]
				);
			}
			if (d.dipesan || d.dipesan_perdin) {
				msg += " " + __("{0} jam sedang dipakai pengajuan Pending Off lain.", [d.dipesan + (d.dipesan_perdin || 0)]);
			}
			frm.set_intro(msg, d.cukup ? "blue" : "red");
		});
}
