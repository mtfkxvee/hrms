"""Persetujuan 2 lapis X-Sha: Atasan -> HRD.

Berlaku untuk Leave Application (cuti/izin/sakit), Shift Request (ganti shift), dan
Attendance Request (koreksi absen). Lembur punya alurnya sendiri di hrms/xsha/lembur.py
dengan urutan yang sama.

Alur (dokumen tetap Draft sampai HRD menyetujui):
    1. Atasan    status Open/Draft -> Approved   (hanya approver yang ditunjuk di pengajuan)
    2. HRD       Approved -> Submit (final)      (hanya role HRD)
    Ditolak di tahap mana pun -> Rejected (cuti/shift langsung disubmit sebagai ditolak,
    koreksi absen tetap Draft dan tidak bisa disubmit).
    Pengajuan tanpa atasan langsung ke tahap HRD.
    Ganti shift cukup sampai atasan: persetujuan atasan langsung final (submit), tanpa tahap HRD
    (permintaan HRD, 21 Des 2026; lihat CUKUP_ATASAN).
    Cuti/izin dan koreksi absen yang DIINPUT HRD untuk karyawan lain juga langsung ke tahap HRD
    (tanpa atasan): HRD bisa langsung Submit (lihat input_hrd).

Koreksi absen tidak punya field status/approver bawaan, jadi memakai custom field
custom_approval_status dan custom_approver (dibuat patch hrms.patches.xsha.add_attendance_request_approval_fields).
"""

import frappe
from frappe import _
from frappe.utils import cint

HRD_ROLE = "HRD"
APPROVED, REJECTED = "Approved", "Rejected"

CONFIG = {
	"Leave Application": frappe._dict(
		approver="leave_approver", status="status", open="Open", label=_("pengajuan izin/cuti")
	),
	"Shift Request": frappe._dict(
		approver="approver", status="status", open="Draft", label=_("pengajuan ganti shift")
	),
	"Attendance Request": frappe._dict(
		approver="custom_approver", status="custom_approval_status", open="Open", label=_("koreksi absen")
	),
}

SUPERVISOR, HRD = "supervisor", "hrd"

# Pengajuan yang cukup disetujui atasan: persetujuan atasan = persetujuan akhir (langsung submit).
# Permintaan HRD 21 Des 2026: ganti shift cukup sampai leader. Pengajuan tanpa atasan tetap ke HRD.
CUKUP_ATASAN = {"Shift Request"}


def is_hrd(user: str | None = None) -> bool:
	user = user or frappe.session.user
	return user == "Administrator" or HRD_ROLE in frappe.get_roles(user)


def hrd_users() -> list[str]:
	"""Semua user aktif yang punya role HRD (bukan orang tertentu)."""
	users = frappe.get_all("Has Role", filters={"role": HRD_ROLE, "parenttype": "User"}, pluck="parent")
	users = [u for u in users if u not in ("Administrator", "Guest")]
	return frappe.get_all("User", filters={"name": ["in", users or [""]], "enabled": 1}, pluck="name")


def other_hrd_users(employee: str) -> list[str]:
	"""User role HRD selain pemohon (HRD tidak boleh menyetujui pengajuannya sendiri)."""
	pemohon = frappe.db.get_value("Employee", employee, "user_id")
	return [u for u in hrd_users() if (u or "").lower() != (pemohon or "").lower()]


def supervisor_is_final(employee: str) -> bool:
	"""Tidak ada orang HRD lain yang bisa menyetujui (mis. pemohonnya satu-satunya HRD):
	persetujuan atasan langsung menjadi persetujuan akhir supaya pengajuan tidak macet."""
	return not other_hrd_users(employee)


def atasan_final(doctype: str, employee: str) -> bool:
	"""Persetujuan atasan langsung menjadi persetujuan akhir untuk pengajuan ini."""
	return doctype in CUKUP_ATASAN or supervisor_is_final(employee)


def final_approver_users(employee: str, approver: str | None) -> list[str]:
	"""Siapa yang memproses tahap HRD: semua role HRD selain pemohon, atau atasan kalau tidak ada."""
	return other_hrd_users(employee) or ([approver] if approver else [])


def _same_user(a, b) -> bool:
	return (a or "").strip().lower() == (b or "").strip().lower()


def _employee_user(employee: str) -> str | None:
	return frappe.db.get_value("Employee", employee, "user_id")


def _can_final_approve(doc, user) -> bool:
	"""Boleh memberi persetujuan akhir (tahap HRD)."""
	if is_hrd(user):
		return True
	cfg = CONFIG[doc.doctype]
	return atasan_final(doc.doctype, doc.employee) and _same_user(user, doc.get(cfg.approver))


# Pengajuan yang DIINPUT HRD untuk karyawan lain langsung ke tahap HRD (tanpa atasan), jadi HRD
# bisa langsung Submit. Koreksi absen ditambahkan atas permintaan HRD (Bu Hanifa), 23 Des 2026.
INPUT_HRD_DOCTYPES = {"Leave Application", "Attendance Request"}


def _input_hrd(doctype: str, owner: str | None, employee: str | None) -> bool:
	"""Cuti/izin & koreksi absen yang diinput HRD untuk karyawan lain: tanpa tahap atasan."""
	if doctype not in INPUT_HRD_DOCTYPES or not owner or owner in ("Administrator", "Guest"):
		return False
	return not _same_user(owner, _employee_user(employee)) and HRD_ROLE in frappe.get_roles(owner)


def input_hrd(doc) -> bool:
	owner = doc.get("owner") or (frappe.session.user if doc.is_new() else None)
	return _input_hrd(doc.doctype, owner, doc.get("employee"))


def _skip_checks() -> bool:
	return frappe.session.user == "Administrator" or bool(
		frappe.flags.in_import or frappe.flags.in_patch or frappe.flags.in_migrate or frappe.flags.in_install
	)


def _stage_for(status, approver, tanpa_atasan=False) -> str | None:
	if status == APPROVED:
		return HRD
	if status == REJECTED:
		return None
	# Open / Draft (atau kosong pada koreksi absen lama)
	return SUPERVISOR if approver and not tanpa_atasan else HRD


def get_stage(doc, status=None) -> str | None:
	"""Tahap yang sedang ditunggu: "supervisor", "hrd", atau None (sudah diputuskan / bukan Draft)."""
	cfg = CONFIG[doc.doctype]
	if doc.docstatus != 0:
		return None
	return _stage_for(doc.get(cfg.status) if status is None else status, doc.get(cfg.approver), input_hrd(doc))


def get_actions(doc, user: str | None = None) -> dict:
	user = user or frappe.session.user
	cfg = CONFIG[doc.doctype]
	stage = get_stage(doc)
	allowed = False
	if stage and user != _employee_user(doc.employee):
		if user == "Administrator":
			allowed = True
		elif stage == SUPERVISOR:
			allowed = _same_user(user, doc.get(cfg.approver))
		else:
			allowed = _can_final_approve(doc, user)
	return {
		"stage": stage,
		"approver": doc.get(cfg.approver),
		"can_approve": allowed,
		"can_reject": allowed,
	}


# ---------------------------------------------------------------------------
# API untuk aplikasi HRMS (tombol Approve / Reject)
# ---------------------------------------------------------------------------


def _get_doc(doctype: str, name: str):
	if doctype not in CONFIG:
		frappe.throw(_("Jenis pengajuan tidak didukung."))
	doc = frappe.get_doc(doctype, name)
	doc.check_permission("read")
	return doc


@frappe.whitelist()
def get_approval_actions(doctype: str, name: str) -> dict:
	actions = get_actions(_get_doc(doctype, name))
	# nama orang yang ditunggu, supaya karyawan tahu harus follow up ke siapa
	approver = actions.get("approver")
	actions["approver_name"] = (
		frappe.utils.get_fullname(approver) if actions["stage"] == SUPERVISOR and approver else None
	)
	return actions


@frappe.whitelist()
def get_approval_stages(doctype: str, names) -> dict:
	"""Tahap yang ditunggu tiap pengajuan, untuk label di daftar aplikasi.

	{name: {"stage": "supervisor" | "hrd" | None, "approver_name": ...}}. Memakai aturan yang sama dengan
	tombol Approve (get_stage), jadi cuti yang diinput HRD / karyawan tanpa atasan tertulis "Menunggu HRD".
	"""
	if doctype not in CONFIG:
		frappe.throw(_("Jenis pengajuan tidak didukung."))
	names = frappe.parse_json(names) if isinstance(names, str) else names
	names = [n for n in (names or []) if isinstance(n, str)][:200]
	if not names:
		return {}
	cfg = CONFIG[doctype]
	rows = frappe.get_list(
		doctype,
		filters={"name": ["in", names]},
		fields=["name", "docstatus", "owner", "employee", f"{cfg.status} as status", f"{cfg.approver} as approver"],
		limit_page_length=len(names),
	)
	nama, hasil = {}, {}
	for r in rows:
		stage = None
		if r.docstatus == 0:
			stage = _stage_for(r.status, r.approver, _input_hrd(doctype, r.owner, r.employee))
		approver_name = None
		if stage == SUPERVISOR and r.approver:
			if r.approver not in nama:
				nama[r.approver] = frappe.utils.get_fullname(r.approver)
			approver_name = nama[r.approver]
		hasil[r.name] = {"stage": stage, "approver_name": approver_name}
	return hasil


@frappe.whitelist(methods=["POST"])
def approve(doctype: str, name: str) -> dict:
	doc = _get_doc(doctype, name)
	actions = get_actions(doc)
	if not actions["can_approve"]:
		_throw_not_allowed(doc, actions["stage"])
	cfg = CONFIG[doctype]
	doc.flags.ignore_permissions = True
	doc.set(cfg.status, APPROVED)
	if actions["stage"] == SUPERVISOR and not is_hrd() and not atasan_final(doctype, doc.employee):
		doc.save()  # lanjut ke tahap HRD
	else:
		# HRD, atasan yang juga HRD, atasan pada pengajuan CUKUP_ATASAN (ganti shift), atau atasan saat
		# tidak ada HRD lain = persetujuan akhir
		doc.submit()
	return {"stage": get_stage(doc), "docstatus": doc.docstatus}


@frappe.whitelist(methods=["POST"])
def reject(doctype: str, name: str) -> dict:
	doc = _get_doc(doctype, name)
	actions = get_actions(doc)
	if not actions["can_reject"]:
		_throw_not_allowed(doc, actions["stage"])
	cfg = CONFIG[doctype]
	doc.flags.ignore_permissions = True
	doc.set(cfg.status, REJECTED)
	if doctype == "Attendance Request":
		doc.save()  # koreksi absen ditolak tidak disubmit (submit = absensi dibuat)
	else:
		doc.submit()
	return {"stage": None, "docstatus": doc.docstatus}


def _throw_not_allowed(doc, stage):
	cfg = CONFIG[doc.doctype]
	if not stage:
		frappe.throw(_("Pengajuan ini sudah diproses."))
	if frappe.session.user == _employee_user(doc.employee):
		frappe.throw(
			_("Anda tidak boleh menyetujui atau menolak {0} milik sendiri.").format(cfg.label),
			title=_("Persetujuan Sendiri Tidak Diizinkan"),
		)
	if stage == SUPERVISOR:
		frappe.throw(
			_("{0} ini harus disetujui dulu oleh atasan ({1}), baru diteruskan ke HRD.").format(
				cfg.label.capitalize(), frappe.bold(doc.get(cfg.approver))
			),
			title=_("Menunggu Atasan"),
		)
	frappe.throw(_("Tahap ini hanya bisa diproses oleh HRD."), title=_("Bukan HRD"))


# ---------------------------------------------------------------------------
# doc_events: jaga jalur lain (desk, setValue dari aplikasi) supaya tetap 2 lapis
# ---------------------------------------------------------------------------


def validate_decision(doc):
	"""Dipanggil di validate: perubahan status keputusan harus oleh orang di tahap yang benar."""
	if _skip_checks():
		return
	cfg = CONFIG[doc.doctype]
	before = None if doc.is_new() else doc.get_doc_before_save()
	if before is not None and before.docstatus != 0:
		return
	new = doc.get(cfg.status) or cfg.open
	prev = (before.get(cfg.status) if before is not None else None) or cfg.open
	if new == prev:
		return

	user = frappe.session.user
	if user == _employee_user(doc.employee):
		frappe.throw(
			_("Anda tidak boleh menyetujui atau menolak {0} milik sendiri.").format(cfg.label),
			title=_("Persetujuan Sendiri Tidak Diizinkan"),
		)

	prev_stage = _stage_for(prev, (before if before is not None else doc).get(cfg.approver), input_hrd(doc))
	if prev_stage == SUPERVISOR:
		if not _same_user(user, doc.get(cfg.approver)):
			_throw_not_allowed(doc, SUPERVISOR)
	elif not _can_final_approve(doc, user):
		# tahap HRD, atau mengubah keputusan yang sudah ada
		_throw_not_allowed(doc, HRD)


def validate_submit(doc):
	"""Dipanggil di before_submit: persetujuan akhir hanya oleh HRD."""
	if _skip_checks():
		return
	cfg = CONFIG[doc.doctype]
	user = frappe.session.user
	status = doc.get(cfg.status) or cfg.open

	if user == _employee_user(doc.employee):
		frappe.throw(
			_("Anda tidak boleh menyetujui atau menolak {0} milik sendiri.").format(cfg.label),
			title=_("Persetujuan Sendiri Tidak Diizinkan"),
		)

	if status == REJECTED:
		if doc.doctype == "Attendance Request":
			frappe.throw(_("Koreksi absen yang ditolak tidak bisa disubmit."))
		return  # siapa yang menolak sudah dicek di validate_decision

	if status != APPROVED:
		# Open/Draft: hanya boleh langsung submit kalau tidak ada atasan (tahap HRD)
		tanpa_atasan = input_hrd(doc)
		if doc.get(cfg.approver) and not tanpa_atasan:
			_throw_not_allowed(doc, SUPERVISOR)
		if doc.doctype == "Attendance Request" or tanpa_atasan:
			doc.set(cfg.status, APPROVED)

	if not _can_final_approve(doc, user):
		_throw_not_allowed(doc, HRD)


# ---------------------------------------------------------------------------
# Daftar "To Approve" dan pengingat
# ---------------------------------------------------------------------------


def pending_filters(doctype: str, user: str) -> list[dict]:
	"""Filter pengajuan yang menunggu keputusan `user` (atasan dan/atau HRD)."""
	cfg = CONFIG[doctype]
	filters = [{"docstatus": 0, cfg.status: cfg.open, cfg.approver: user}]
	if is_hrd(user):
		filters.append({"docstatus": 0, cfg.status: APPROVED})
		filters.append({"docstatus": 0, cfg.status: cfg.open, cfg.approver: ["is", "not set"]})
	return filters


def _pending_stage_ok(doctype: str, name: str, user: str, khusus_input_hrd: bool = False) -> bool:
	"""Pengajuan input HRD sudah di tahap HRD: jangan tampil di daftar atasan, tampil di daftar HRD.
	khusus_input_hrd=True: baris hanya boleh tampil kalau memang input HRD (daftar tambahan HRD)."""
	if doctype not in INPUT_HRD_DOCTYPES:
		return not khusus_input_hrd
	cfg = CONFIG[doctype]
	d = frappe.db.get_value(doctype, name, ["owner", "employee", cfg.status], as_dict=True)
	tanpa_atasan = bool(d) and d.get(cfg.status) == cfg.open and _input_hrd(doctype, d.owner, d.employee)
	if not tanpa_atasan:
		return not khusus_input_hrd
	return is_hrd(user) and not _same_user(user, _employee_user(d.employee))


def get_pending_for_user(doctype: str, employee: str, fields: list, limit=None, order_by="creation desc"):
	user = frappe.session.user
	rows, seen = [], set()
	filters_list = [(f, False) for f in pending_filters(doctype, user)]
	if doctype in INPUT_HRD_DOCTYPES and is_hrd(user):
		# cuti/izin/koreksi absen input HRD yang masih Open tapi ada atasannya: sudah di tahap HRD
		cfg = CONFIG[doctype]
		filters_list.append(({"docstatus": 0, cfg.status: cfg.open, cfg.approver: ["is", "set"]}, True))
	for filters, khusus_input_hrd in filters_list:
		if employee:
			filters["employee"] = ["!=", employee]
		for row in frappe.get_all(doctype, filters=filters, fields=fields, order_by=order_by, limit=limit):
			if row.name not in seen and _pending_stage_ok(doctype, row.name, user, khusus_input_hrd):
				seen.add(row.name)
				rows.append(row)
	# tahap HRD tanpa HRD lain (mis. pengajuan milik satu-satunya HRD): atasan yang memproses
	cfg = CONFIG[doctype]
	for row in frappe.get_all(
		doctype,
		filters={"docstatus": 0, cfg.status: APPROVED, cfg.approver: user},
		fields=fields,
		order_by=order_by,
	):
		if row.name not in seen and atasan_final(doctype, row.employee):
			seen.add(row.name)
			rows.append(row)
	key = order_by.split()[0]
	rows.sort(key=lambda r: (str(r.get(key) or ""), str(r.get("creation") or "")), reverse=order_by.endswith("desc"))
	return rows[: cint(limit)] if limit else rows


def get_all_pending() -> list[tuple[str, dict]]:
	"""[(user, row)] semua pengajuan yang menunggu, untuk email ringkasan harian."""
	out = []
	for doctype, cfg in CONFIG.items():
		if not frappe.get_meta(doctype).has_field(cfg.status):
			continue
		fields = [
			"name",
			"owner",
			"employee",
			"employee_name",
			"from_date",
			"to_date",
			f"{cfg.approver} as approver",
			f"{cfg.status} as status",
		]
		for row in frappe.get_all(
			doctype, filters={"docstatus": 0, cfg.status: ["in", [cfg.open, APPROVED]]}, fields=fields, order_by="from_date asc"
		):
			row.doctype = doctype
			if row.status == cfg.open and row.approver and not _input_hrd(doctype, row.owner, row.employee):
				out.append((row.approver, frappe._dict(row, stage=SUPERVISOR)))
			else:
				users = final_approver_users(row.employee, row.approver)
				out.extend((u, frappe._dict(row, stage=HRD)) for u in users)
	return out


# ---------------------------------------------------------------------------
# Koreksi absen: atasan dan status
# ---------------------------------------------------------------------------


def attendance_request_validate(doc, method=None):
	if not doc.meta.has_field("custom_approver"):
		return  # patch custom field belum jalan
	if doc.is_new():
		from hrms.xsha.lembur import get_atasan

		# atasan selalu dari data karyawan (leave approver / Reports To), tidak dari isian pemohon
		if not (doc.get("custom_approver") and (_skip_checks() or is_hrd())):
			atasan = get_atasan(doc.employee)
			doc.custom_approver = None if _same_user(atasan, _employee_user(doc.employee)) else atasan
		if not doc.get("custom_approval_status"):
			doc.custom_approval_status = "Open"
	elif doc.has_value_changed("custom_approver") and not (_skip_checks() or is_hrd()):
		frappe.throw(_("Atasan koreksi absen hanya bisa diubah oleh HRD."))
	validate_decision(doc)


def attendance_request_on_update(doc, method=None):
	"""Bagikan dokumen ke atasan supaya bisa dibuka di aplikasi (seperti cuti/shift)."""
	notify_hrd_stage(doc)
	approver = doc.get("custom_approver")
	if approver and not frappe.has_permission(doc=doc, ptype="read", user=approver):
		frappe.share.add_docshare(
			doc.doctype, doc.name, approver, read=1, flags={"ignore_share_permission": True}, notify=0
		)


# ---------------------------------------------------------------------------
# Notifikasi aplikasi ke karyawan
# ---------------------------------------------------------------------------


def pwa_notification_before_insert(doc, method=None):
	"""Notifikasi bawaan "has been Approved" terkirim saat atasan menyetujui (status -> Approved),
	padahal pengajuan masih menunggu HRD. Ubah pesannya supaya karyawan tidak salah paham."""
	if doc.reference_document_type not in CONFIG or not doc.reference_document_name:
		return
	cfg = CONFIG[doc.reference_document_type]
	values = frappe.db.get_value(
		doc.reference_document_type,
		doc.reference_document_name,
		["docstatus", "employee", cfg.status],
		as_dict=True,
	)
	if not values or doc.to_user != _employee_user(values.employee):
		return  # hanya notifikasi ke pemohon (bukan notifikasi ke HRD)
	if values.docstatus == 0 and values.get(cfg.status) == APPROVED:
		doc.message = (
			f"{frappe.bold('Your')} {frappe.bold(doc.reference_document_type)} {doc.reference_document_name}"
			f" has been approved by your supervisor ({frappe.bold(frappe.utils.get_fullname(doc.from_user))})"
			" and is waiting for HR approval"
		)


def notify_final_approval(doc, method=None):
	"""on_submit: kabari karyawan di aplikasi bahwa HRD sudah menyetujui (persetujuan akhir)."""
	cfg = CONFIG[doc.doctype]
	if doc.get(cfg.status) != APPROVED or not frappe.db.exists("DocType", "PWA Notification"):
		return
	if doc.doctype != "Attendance Request" and doc.has_value_changed(cfg.status):
		return  # status baru berubah di submit ini: notifikasi bawaan "Approved" sudah terkirim
	from_user, to_user = frappe.session.user, _employee_user(doc.employee)
	if not to_user or to_user == from_user:
		return
	notification = frappe.new_doc("PWA Notification")
	notification.from_user = from_user
	notification.to_user = to_user
	notification.message = (
		f"{frappe.bold('Your')} {frappe.bold(doc.doctype)} {doc.name} has been {frappe.bold('Approved')}"
		f" by HR ({frappe.bold(frappe.utils.get_fullname(from_user))})"
	)
	notification.reference_document_type = doc.doctype
	notification.reference_document_name = doc.name
	notification.insert(ignore_permissions=True)


def notify_hrd_stage(doc, method=None):
	"""on_update: setelah atasan menyetujui, kabari orang HRD di aplikasi (selain WA dan email harian)."""
	cfg = CONFIG[doc.doctype]
	if doc.docstatus != 0 or doc.get(cfg.status) != APPROVED or not doc.has_value_changed(cfg.status):
		return
	if not frappe.db.exists("DocType", "PWA Notification"):
		return
	from_user = frappe.session.user
	for user in final_approver_users(doc.employee, doc.get(cfg.approver)):
		if user == from_user:
			continue
		notification = frappe.new_doc("PWA Notification")
		notification.from_user = from_user
		notification.to_user = user
		notification.message = (
			f"{frappe.bold(doc.employee_name)}'s {frappe.bold(doc.doctype)} {doc.name} was approved by the"
			" supervisor and is waiting for your approval (HR)"
		)
		notification.reference_document_type = doc.doctype
		notification.reference_document_name = doc.name
		notification.insert(ignore_permissions=True)
