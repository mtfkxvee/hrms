// Copyright (c) 2026, X-Sha
// Perjalanan Dinas: diajukan dari X-PEOPLE, disetujui HRD. Mulai/Selesai Perdin dari aplikasi.
// Aturan dan aksi ada di hrms/xsha/perdin.py.

frappe.ui.form.on("Perjalanan Dinas", {
	refresh(frm) {
		if (frm.is_new()) return;
		const panggil = (method, args) =>
			frappe.call({ method: `hrms.xsha.perdin.${method}`, args: { name: frm.doc.name, ...args } }).then(() => frm.reload_doc());
		frappe.call({ method: "hrms.xsha.perdin.get_info_aksi", args: { name: frm.doc.name } }).then(({ message: a }) => {
			if (!a) return;
			if (a.bisa_setujui) frm.add_custom_button(__("Setujui"), () => panggil("setujui"), __("Aksi"));
			if (a.bisa_tolak)
				frm.add_custom_button(
					__("Tolak"),
					() => frappe.prompt({ fieldname: "alasan", fieldtype: "Small Text", label: __("Alasan Penolakan"), reqd: 1 },
						(v) => panggil("tolak", { alasan: v.alasan }), __("Tolak Perjalanan Dinas")),
					__("Aksi")
				);
			if (a.bisa_selesai_manual)
				frm.add_custom_button(
					__("Isi Jam Perdin Manual"),
					() => {
						const fields = [];
						if (frm.doc.status === "Approved")
							fields.push({ fieldname: "mulai", fieldtype: "Datetime", label: __("Mulai Perdin"), reqd: 1, default: frm.doc.rencana_berangkat });
						fields.push({ fieldname: "selesai", fieldtype: "Datetime", label: __("Selesai Perdin"), reqd: 1 });
						frappe.prompt(fields, (v) => panggil("selesaikan_manual", v), __("Karyawan lupa menekan Mulai/Selesai"));
					},
					__("Aksi")
				);
			if (a.bisa_batalkan) frm.add_custom_button(__("Batalkan"), () => frappe.confirm(__("Batalkan perjalanan dinas ini?"), () => panggil("batalkan")), __("Aksi"));
		});
	},
});
