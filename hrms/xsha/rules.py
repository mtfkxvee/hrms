"""Aturan server tambahan X-Sha untuk absensi, ganti shift, dan izin/sakit.

Dipasang lewat doc_events di hrms/hooks.py supaya file inti HRMS tidak diubah.
Setiap fungsi menyebut ID temuan dari dokumen "Analisis HRMS V1".
"""

import datetime

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, get_datetime, getdate, now_datetime, to_timedelta

from hrms.hr.utils import get_distance_between_coordinates

# Role yang boleh memproses pengajuan karyawan lain selain approver yang ditunjuk.
HR_ROLES = ("HR Manager", "HR User")


def _employee_user(employee: str) -> str | None:
	return frappe.db.get_value("Employee", employee, "user_id")


def _is_hr(user: str | None = None) -> bool:
	user = user or frappe.session.user
	if user == "Administrator":
		return True
	return bool(set(HR_ROLES) & set(frappe.get_roles(user)))


# ---------------------------------------------------------------------------
# Employee Checkin
# ---------------------------------------------------------------------------


def checkin_before_validate(doc, method=None):
	"""A17: check-in milik sendiri selalu memakai jam server.

	Berlaku untuk semua role (termasuk HR) saat membuat log untuk dirinya sendiri.
	Koreksi jam milik sendiri harus lewat Attendance Request. Log dari mesin absen
	atau dibuat HR untuk karyawan lain tidak terpengaruh. Pengecualian: check-in offline
	dari aplikasi (flag xsha_waktu_offline, diisi hrms.xsha.checkin.buat_checkin).
	"""
	if not doc.is_new() or frappe.session.user in ("Administrator", "Guest"):
		return
	if frappe.flags.in_import or frappe.flags.in_patch:
		return
	if doc.flags.get("xsha_waktu_offline"):
		# check-in offline: jam HP terkoreksi yang sudah divalidasi hrms.xsha.offline.waktu_dari_hp
		doc.time = doc.flags.xsha_waktu_offline
		return
	if _employee_user(doc.employee) == frappe.session.user:
		doc.time = now_datetime().replace(microsecond=0)


def get_branch_shift_location(employee: str) -> dict | None:
	"""Shift Location milik cabang karyawan (field Shift Location.branch)."""
	branch = frappe.db.get_value("Employee", employee, "branch")
	if not branch or not frappe.get_meta("Shift Location").has_field("branch"):
		return None
	return frappe.db.get_value(
		"Shift Location",
		{"branch": branch},
		["name", "checkin_radius", "latitude", "longitude"],
		as_dict=True,
	)


def checkin_validate(doc, method=None):
	"""A06: radius juga dicek dari lokasi cabang karyawan.

	Validasi bawaan hanya membaca shift_location pada Shift Assignment aktif. Karyawan
	dengan default shift atau assignment hasil Shift Request (tanpa lokasi) lolos.
	Di sini, jika assignment tidak punya lokasi, dipakai Shift Location cabang karyawan.
	"""
	if not doc.is_new():
		return
	if not frappe.db.get_single_value("HR Settings", "allow_geolocation_tracking"):
		return

	has_assignment_location = frappe.get_all(
		"Shift Assignment",
		filters={
			"employee": doc.employee,
			"shift_type": doc.shift,
			"start_date": ["<=", doc.time],
			"shift_location": ["is", "set"],
			"docstatus": 1,
			"status": "Active",
		},
		or_filters=[["end_date", ">=", doc.time], ["end_date", "is", "not set"]],
		limit=1,
	)
	if has_assignment_location:
		return  # sudah dicek oleh validasi bawaan

	location = get_branch_shift_location(doc.employee)
	if not location or not location.checkin_radius or location.checkin_radius <= 0:
		return

	if not (doc.latitude or doc.longitude):
		frappe.throw(_("Lokasi (latitude dan longitude) wajib untuk check-in."))

	distance = get_distance_between_coordinates(
		location.latitude, location.longitude, doc.latitude, doc.longitude
	)
	if distance > location.checkin_radius:
		from hrms.hr.doctype.employee_checkin.employee_checkin import CheckinRadiusExceededError

		frappe.throw(
			_("Anda berada {0} meter dari {1}. Check-in hanya boleh dalam radius {2} meter.").format(
				int(distance), location.name, location.checkin_radius
			),
			exc=CheckinRadiusExceededError,
		)


# ---------------------------------------------------------------------------
# Shift Request
# ---------------------------------------------------------------------------


def shift_request_validate(doc, method=None):
	"""S05 + 2 lapis: atasan menyetujui dulu, lalu HRD (hrms/xsha/approval.py)."""
	from hrms.xsha.approval import validate_decision

	validate_decision(doc)


def shift_request_before_submit(doc, method=None):
	from hrms.xsha.approval import validate_submit

	validate_submit(doc)
	if doc.status == "Approved":
		doc.flags.xsha_shift_location = cut_shift_assignments(doc.employee, doc.from_date, doc.to_date)


def shift_request_on_submit(doc, method=None):
	"""S06: setelah ganti shift disetujui, log check-in di rentang itu dihitung ulang shift-nya."""
	if doc.status != "Approved":
		return
	location = doc.flags.get("xsha_shift_location")
	if location:
		for name in frappe.get_all(
			"Shift Assignment",
			filters={"shift_request": doc.name, "docstatus": 1, "shift_location": ["is", "not set"]},
			pluck="name",
		):
			frappe.db.set_value("Shift Assignment", name, "shift_location", location)
	refresh_checkin_shifts(doc.employee, doc.from_date, doc.to_date)
	# disetujui setelah hari H (atasan/HRD telat approve): absensi yang sudah terbentuk ikut pindah shift
	pindahkan_absensi(doc.employee, doc.from_date, doc.to_date, doc.shift_type, doc.name)


def cut_shift_assignments(employee: str, from_date, to_date) -> str | None:
	"""Kosongkan jadwal aktif di rentang Shift Request supaya assignment baru bisa dibuat.

	Jadwal hasil Import Jadwal Shift menutup setiap hari, sehingga Shift Assignment dari
	Shift Request selalu bentrok (MultipleShiftError). Bagian jadwal di luar rentang tetap:
	assignment yang mulai sebelum rentang dipendekkan, sisa setelah rentang dibuat ulang
	dengan shift dan lokasi yang sama, yang seluruhnya di dalam rentang dibatalkan.
	Mengembalikan lokasi check-in jadwal lama untuk dipasang ke assignment baru.
	"""
	start, end = getdate(from_date), getdate(to_date or from_date)
	rows = frappe.get_all(
		"Shift Assignment",
		filters={"employee": employee, "docstatus": 1, "status": "Active", "start_date": ["<=", end]},
		or_filters=[["end_date", ">=", start], ["end_date", "is", "not set"]],
		fields=["name", "company", "shift_type", "shift_location", "start_date", "end_date", "status"],
		order_by="start_date",
	)
	location = next((r.shift_location for r in rows if r.shift_location), None)
	for r in rows:
		r_start = getdate(r.start_date)
		r_end = getdate(r.end_date) if r.end_date else None
		sa = frappe.get_doc("Shift Assignment", r.name)
		sa.flags.ignore_permissions = True
		if r_start < start:
			sa.end_date = add_days(start, -1)
			sa.save()
		else:
			# check-in/absensi yang sudah memakai jadwal ini dipindah ke shift baru sesudah submit
			# (shift_request_on_submit), jadi tidak menghalangi pembatalan
			sa.flags.xsha_ganti_shift = True
			sa.cancel()
		if r_end is None or r_end > end:
			# approver (kepala toko) belum tentu punya izin tulis Shift Assignment
			rest = frappe.get_doc(
				{
					"doctype": "Shift Assignment",
					"employee": employee,
					"company": r.company,
					"shift_type": r.shift_type,
					"shift_location": r.shift_location,
					"start_date": add_days(end, 1),
					"end_date": r_end,
					"status": r.status,
				}
			)
			rest.flags.ignore_permissions = True
			rest.insert()
			rest.submit()
	return location


CHECKIN_SHIFT_FIELDS = ("shift", "offshift", "shift_start", "shift_end", "shift_actual_start", "shift_actual_end")


def pindahkan_absensi(employee: str, from_date, to_date, shift_type: str, shift_request: str | None = None) -> list[str]:
	"""Absensi yang sudah terbentuk di rentang ganti shift dipindah ke shift baru.

	Terjadi bila ganti shift baru disetujui setelah karyawan check-in / absensinya dibuat. Yang diubah:
	shift di absensi dan di check-in pembentuknya, lalu tanda telat / pulang cepat dihitung ulang dari
	jam shift baru. Absensi yang telatnya ditutup PJK tidak dihitung ulang (PJK dihitung dari shift lama).
	"""
	from hrms.hr.doctype.shift_assignment.shift_assignment import get_shift_details

	start, end = getdate(from_date), getdate(to_date or from_date)
	rows = frappe.get_all(
		"Attendance",
		filters={
			"employee": employee,
			"docstatus": 1,
			"attendance_date": ["between", [start, end]],
			"status": ["!=", "On Leave"],
		},
		fields=["name", "attendance_date", "shift", "in_time", "out_time", "late_entry", "early_exit"],
	)
	rows = [r for r in rows if r.shift != shift_type]
	if not rows:
		return []

	st = frappe.get_cached_value(
		"Shift Type",
		shift_type,
		["enable_late_entry_marking", "late_entry_grace_period", "enable_early_exit_marking", "early_exit_grace_period"],
		as_dict=True,
	) or frappe._dict()
	libur = "LIBUR" in shift_type.upper()
	ada_pjk = frappe.get_meta("Employee Checkin").has_field("pjk_jam")
	diubah = []

	for r in rows:
		pakai_pjk = False
		for name in frappe.get_all("Employee Checkin", filters={"attendance": r.name}, pluck="name"):
			log = frappe.get_doc("Employee Checkin", name)
			pakai_pjk = pakai_pjk or (ada_pjk and flt(log.get("pjk_jam")) > 0)
			log.fetch_shift()
			frappe.db.set_value(
				"Employee Checkin", name, {f: log.get(f) for f in CHECKIN_SHIFT_FIELDS}, update_modified=False
			)

		values = {"shift": shift_type}
		if libur:
			values.update(late_entry=0, early_exit=0)
		elif not pakai_pjk:
			mulai = frappe.get_cached_value("Shift Type", shift_type, "start_time")
			# patokan = jam mulai shift di tanggal absensi (shift malam tetap dihitung mulai hari itu)
			jam = get_shift_details(
				shift_type,
				datetime.datetime.combine(getdate(r.attendance_date), datetime.time()) + to_timedelta(mulai or "0:00:00"),
			)
			if jam and r.in_time:
				batas = jam.start_datetime + datetime.timedelta(minutes=cint(st.late_entry_grace_period))
				values["late_entry"] = int(cint(st.enable_late_entry_marking) and get_datetime(r.in_time) > batas)
			if jam and r.out_time:
				batas = jam.end_datetime - datetime.timedelta(minutes=cint(st.early_exit_grace_period))
				values["early_exit"] = int(cint(st.enable_early_exit_marking) and get_datetime(r.out_time) < batas)
		frappe.db.set_value("Attendance", r.name, values)

		pesan = _("Shift diubah dari {0} ke {1}").format(r.shift or "-", shift_type)
		if shift_request:
			pesan += _(" (ganti shift {0})").format(shift_request)
		frappe.get_doc("Attendance", r.name).add_comment("Info", pesan)
		diubah.append(r.name)
	return diubah


def refresh_checkin_shifts(employee: str, from_date, to_date=None) -> list[str]:
	"""Hitung ulang shift pada log check-in yang belum menjadi Attendance."""
	end = getdate(to_date) if to_date else getdate()
	logs = frappe.get_all(
		"Employee Checkin",
		filters={
			"employee": employee,
			"time": ["between", [get_datetime(from_date), get_datetime(add_days(end, 2))]],
			"attendance": ["is", "not set"],
		},
		pluck="name",
	)
	fields = ("shift", "offshift", "shift_start", "shift_end", "shift_actual_start", "shift_actual_end")
	updated = []
	for name in logs:
		log = frappe.get_doc("Employee Checkin", name)
		before = {f: log.get(f) for f in fields}
		log.fetch_shift()
		after = {f: log.get(f) for f in fields}
		if after != before:
			frappe.db.set_value("Employee Checkin", name, after, update_modified=False)
			updated.append(name)
	return updated


# ---------------------------------------------------------------------------
# Leave Application
# ---------------------------------------------------------------------------


def get_valid_leave_approvers(employee: str) -> set[str]:
	"""Approver sah: leave_approver di data karyawan + approver departemen (termasuk induknya)."""
	from hrms.api import get_department_approvers

	leave_approver, department = frappe.db.get_value(
		"Employee", employee, ["leave_approver", "department"]
	)
	approvers = {a["name"] for a in get_department_approvers(department, "leave_approvers")}
	if leave_approver:
		approvers.add(leave_approver)
	return approvers


def leave_application_validate(doc, method=None):
	"""I06: approver harus sesuai data karyawan; yang memutuskan harus approver itu atau HR."""
	if doc.leave_approver and (doc.is_new() or doc.has_value_changed("leave_approver")):
		valid = get_valid_leave_approvers(doc.employee)
		if doc.leave_approver not in valid and not _is_hr():
			frappe.throw(
				_("{0} bukan approver cuti untuk karyawan ini.").format(frappe.bold(doc.leave_approver)),
				title=_("Approver Tidak Sah"),
			)

	# 2 lapis: atasan (leave approver) menyetujui dulu, lalu HRD (hrms/xsha/approval.py)
	from hrms.xsha.approval import validate_decision

	validate_decision(doc)


def leave_application_before_submit(doc, method=None):
	from hrms.xsha.approval import validate_submit

	validate_submit(doc)


# Cuti migrasi dari kartu cuti HRD dicatat sebagai CUTI DI LUAR JATAH dan tidak memotong saldo,
# karena alokasi Cuti Tahunan diisi sisa saldo kartu (sudah dikurangi cuti ini). Jika dibatalkan,
# harinya harus kembali ke saldo Cuti Tahunan.
CUTI_MIGRASI = "CUTI DI LUAR JATAH"
CUTI_TAHUNAN = "CUTI TAHUNAN"
PENANDA_MIGRASI_TAHUNAN = "kartu cuti, Cuti Tahunan"


def leave_application_on_cancel(doc, method=None):
	if doc.leave_type != CUTI_MIGRASI or PENANDA_MIGRASI_TAHUNAN not in (doc.description or ""):
		return
	hari = float(doc.total_leave_days or 0)
	if hari <= 0:
		return

	# Pembatalan cuti tidak boleh gagal karena pengembalian saldo: jika gagal, batalkan
	# perubahan saldo saja dan minta HRD menambah alokasi manual.
	frappe.db.savepoint("kembalikan_saldo_cuti")
	try:
		nama = _kembalikan_saldo_tahunan(doc, hari)
	except Exception:
		frappe.db.rollback(save_point="kembalikan_saldo_cuti")
		frappe.log_error(title=f"Gagal kembalikan saldo cuti {doc.name}")
		frappe.msgprint(
			_(
				"Cuti dibatalkan, tetapi saldo Cuti Tahunan {0} gagal dikembalikan otomatis. "
				"Tambahkan {1} hari secara manual di Leave Allocation."
			).format(frappe.bold(doc.employee_name), hari),
			indicator="orange",
			title=_("Saldo Belum Dikembalikan"),
		)
		return

	doc.add_comment("Info", _("Saldo Cuti Tahunan +{0} hari dikembalikan ({1}).").format(hari, nama))
	frappe.msgprint(
		_("Saldo Cuti Tahunan {0} dikembalikan {1} hari.").format(doc.employee_name, hari),
		indicator="green",
		alert=True,
	)


def _kembalikan_saldo_tahunan(doc, hari: float) -> str:
	hari_ini = getdate()
	nama = frappe.db.get_value(
		"Leave Allocation",
		{
			"employee": doc.employee,
			"leave_type": CUTI_TAHUNAN,
			"docstatus": 1,
			"from_date": ("<=", hari_ini),
			"to_date": (">=", hari_ini),
		},
		"name",
		order_by="to_date desc",
	)
	if nama:
		# jalur standar HRMS saat HRD menambah "New Leaves Allocated" pada alokasi yang sudah submit:
		# on_update_after_submit memvalidasi ulang dan membuat Leave Ledger Entry selisihnya
		alokasi = frappe.get_doc("Leave Allocation", nama)
		alokasi.new_leaves_allocated = float(alokasi.new_leaves_allocated or 0) + hari
		alokasi.flags.ignore_permissions = True
		alokasi.save()
		alokasi.add_comment(
			"Info", _("+{0} hari dari pembatalan {1} (cuti migrasi kartu cuti)").format(hari, doc.name)
		)
		return nama

	alokasi = frappe.get_doc(
		{
			"doctype": "Leave Allocation",
			"employee": doc.employee,
			"company": doc.company or frappe.db.get_value("Employee", doc.employee, "company"),
			"leave_type": CUTI_TAHUNAN,
			"from_date": hari_ini,
			"to_date": getdate(f"{hari_ini.year}-12-31"),
			"new_leaves_allocated": hari,
			"description": _("Pengembalian saldo dari pembatalan {0}").format(doc.name),
		}
	)
	alokasi.flags.ignore_permissions = True
	alokasi.insert()
	alokasi.submit()
	return alokasi.name


# ---------------------------------------------------------------------------
# Employee
# ---------------------------------------------------------------------------

_SKIP_FIELDTYPES = frozenset(
	("Section Break", "Column Break", "Tab Break", "HTML", "Button", "Table", "Table MultiSelect", "Fold", "Heading")
)


def _normalized(df, value):
	if value in (None, ""):
		return None
	if df.fieldtype in ("Int", "Check"):
		return frappe.utils.cint(value)
	if df.fieldtype in ("Float", "Currency", "Percent"):
		return frappe.utils.flt(value)
	if df.fieldtype == "Date":
		return getdate(value)
	if df.fieldtype == "Datetime":
		return get_datetime(value)
	return frappe.utils.cstr(value)


def employee_validate(doc, method=None):
	"""Karyawan yang menyimpan data Employee miliknya sendiri hanya boleh mengubah
	field profil (lihat hrms.xsha.profile). Menutup celah role Employee Self Service
	yang punya write ke semua field Employee (rekening, approver, shift, departemen).
	"""
	if doc.is_new() or not doc.user_id or frappe.session.user != doc.user_id:
		return
	if _is_hr() or frappe.flags.in_import or frappe.flags.in_patch or frappe.flags.in_migrate:
		return

	from hrms.xsha.profile import SELF_DERIVED_FIELDS, SELF_EDITABLE_FIELDS

	allowed = set(SELF_EDITABLE_FIELDS) | set(SELF_DERIVED_FIELDS)
	before = doc.get_doc_before_save()
	if not before:
		return

	blocked = []
	for df in doc.meta.fields:
		if df.fieldtype in _SKIP_FIELDTYPES or df.fieldname in allowed:
			continue
		if _normalized(df, doc.get(df.fieldname)) != _normalized(df, before.get(df.fieldname)):
			blocked.append(_(df.label or df.fieldname))

	if blocked:
		frappe.throw(
			_("Anda tidak boleh mengubah data berikut sendiri: {0}. Hubungi HR.").format(", ".join(blocked)),
			title=_("Perubahan Ditolak"),
		)


# ---------------------------------------------------------------------------
# Attendance Request
# ---------------------------------------------------------------------------


@frappe.whitelist()
def can_approve_attendance_request(name: str) -> bool:
	"""Dipertahankan untuk aplikasi versi lama; aplikasi baru memakai hrms.xsha.approval.get_approval_actions."""
	from hrms.xsha.approval import get_approval_actions

	return get_approval_actions("Attendance Request", name)["can_approve"]


def attendance_request_before_submit(doc, method=None):
	"""Koreksi absen: atasan menyetujui dulu, persetujuan akhir (submit) hanya oleh HRD.
	A20: tidak boleh menyetujui koreksi absen milik sendiri."""
	from hrms.xsha.approval import validate_submit

	validate_submit(doc)
