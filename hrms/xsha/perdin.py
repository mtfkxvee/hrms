"""Perjalanan Dinas (perdin) X-Sha.

Aturan (disepakati Isna, 11 Des 2026):
- Karyawan mengajukan perdin (tujuan, keperluan, rencana berangkat, perkiraan pulang, catatan).
  Disetujui / ditolak HRD saja (role HRD; HRD tidak boleh menyetujui pengajuannya sendiri).
- Saat perdin, karyawan menekan Mulai Perdin dan Selesai Perdin (selfie + lokasi), terpisah dari
  check-in harian. Mulai Perdin wajib sudah check-out kerja harian. Selama perdin berjalan
  check-in harian ditolak.
- Absensi: tanggal yang jam shift-nya (minimal setengahnya) tertutup perdin berstatus "Perdin".
  Tanggal yang sudah ada absensi kerja biasa tidak diubah (mis. kerja pagi lalu berangkat malam).
  Pulang dini hari lalu tetap masuk kerja = absensi biasa (telat dipotong saldo perdin lewat pop-up).
- Saldo: jam nyata perdin dibulatkan seperti lembur, dikurangi 9 jam tiap 24 jam (sisa jam di luar
  kelipatan 24 dikurangi maksimal 9). Contoh 24 jam -> 15, 48 jam -> 30, 12 jam -> 3.
  Saldo langsung masuk ke PJK Balance (rincian perdin) tanpa konfirmasi, berlaku 1 bulan setelah perdin
  selesai lalu hangus. HRD tetap bisa koreksi manual di PJK Balance.
- Lupa menekan Selesai (atau Mulai): HRD mengisi jam nyata secara manual.
"""

import datetime

import frappe
from frappe import _, bold
from frappe.utils import add_days, cint, flt, get_datetime, getdate, now_datetime, nowdate

from hrms.xsha.lembur import (
	_employee_user,
	_is_hr,
	_is_hrd,
	_rentang_shift,
	bulatkan_jam,
)

DOCTYPE = "Perjalanan Dinas"
STATUS_PERDIN = "Perdin"  # status Attendance
JAM_KERJA = 9
JAM_SEHARI = 24
MAKS_HARI = 31
JAM_BOLEH_MULAI_SEBELUM = 12  # Mulai Perdin paling cepat 12 jam sebelum rencana berangkat
STATUS_AKTIF = ("Pending HR", "Approved", "In Progress")
FOTO_FIELD = {"mulai": "foto_mulai", "selesai": "foto_selesai"}

FIELD_RENCANA = ("employee", "tujuan", "keperluan", "rencana_berangkat", "perkiraan_pulang", "catatan")
FIELD_TURUNAN = ("employee_name", "branch", "department", "company")
_LAYOUT = frozenset(("Section Break", "Column Break", "Tab Break", "HTML", "Button", "Fold", "Heading"))


# ---------------------------------------------------------------------------
# Hitungan (fungsi murni)
# ---------------------------------------------------------------------------


def hitung_saldo(menit: int) -> dict:
	"""Jam perdin (dibulatkan seperti lembur), potongan jam kerja, dan jam yang masuk saldo."""
	jam = bulatkan_jam(menit)
	potongan = JAM_KERJA * (jam // JAM_SEHARI) + min(jam % JAM_SEHARI, JAM_KERJA)
	return {"jam": jam, "potongan": potongan, "saldo": max(0, jam - potongan)}


def _tumpang(a_mulai, a_selesai, b_mulai, b_selesai) -> float:
	"""Lama (detik) dua rentang waktu yang bertumpuk."""
	return max(0.0, (min(a_selesai, b_selesai) - max(a_mulai, b_mulai)).total_seconds())


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------


def _current_employee() -> str:
	from hrms.xsha.checkin import _current_employee as current

	return current()


def _notify(doc, to_user: str | None, message: str):
	if not to_user or to_user == frappe.session.user:
		return
	notification = frappe.new_doc("PWA Notification")
	notification.from_user = frappe.session.user
	notification.to_user = to_user
	notification.message = message
	notification.reference_document_type = DOCTYPE
	notification.reference_document_name = doc.name
	notification.insert(ignore_permissions=True)


def _hrd_untuk(employee: str) -> list[str]:
	from hrms.xsha.approval import other_hrd_users

	return other_hrd_users(employee)


def _label_rentang(mulai, selesai) -> str:
	mulai, selesai = get_datetime(mulai), get_datetime(selesai)
	return f"{mulai.strftime('%d-%m-%Y %H:%M')} s.d. {selesai.strftime('%d-%m-%Y %H:%M')}"


def perdin_berjalan(employee: str):
	"""Perdin yang sedang berjalan (status In Progress) milik karyawan, atau None."""
	if not frappe.db.table_exists(DOCTYPE):
		return None
	return frappe.db.get_value(
		DOCTYPE, {"employee": employee, "status": "In Progress"}, ["name", "mulai_perdin", "tujuan"], as_dict=True
	)


# ---------------------------------------------------------------------------
# Validasi dokumen (controller Perjalanan Dinas)
# ---------------------------------------------------------------------------


def _isi_turunan(doc):
	if doc.employee:
		emp = frappe.db.get_value(
			"Employee", doc.employee, ["employee_name", "branch", "department", "company"], as_dict=True
		)
		if emp:
			doc.employee_name, doc.branch, doc.department, doc.company = (
				emp.employee_name,
				emp.branch,
				emp.department,
				emp.company,
			)


def _field_terkunci(doc) -> list:
	bebas = set(FIELD_RENCANA) | set(FIELD_TURUNAN)
	return [df for df in doc.meta.fields if df.fieldtype not in _LAYOUT and df.fieldname not in bebas]


def _sama(a, b) -> bool:
	if a in (None, "", 0) and b in (None, "", 0):
		return True
	return str(a) == str(b)


def validate(doc):
	if doc.is_new():
		if not _is_hr():
			for df in _field_terkunci(doc):
				doc.set(df.fieldname, None)
			if _employee_user(doc.employee) != frappe.session.user:
				frappe.throw(_("Kamu hanya bisa mengajukan perjalanan dinas untuk dirimu sendiri."))
		doc.status = "Pending HR"
		_isi_turunan(doc)
		_validate_rencana(doc)
		return

	before = doc.get_doc_before_save()
	if not before:
		return
	aksi = doc.flags.get("perdin_aksi")
	if not aksi and not _is_hr():
		berubah = [
			_(df.label or df.fieldname)
			for df in _field_terkunci(doc)
			if not _sama(doc.get(df.fieldname), before.get(df.fieldname))
		]
		if berubah:
			frappe.throw(
				_("Data berikut hanya bisa diubah lewat tombol persetujuan / Mulai / Selesai: {0}").format(", ".join(berubah)),
				title=_("Tidak Diizinkan"),
			)
	_isi_turunan(doc)
	rencana_berubah = any(not _sama(doc.get(f), before.get(f)) for f in FIELD_RENCANA)
	if rencana_berubah and not aksi:
		if before.status != "Pending HR" and not _is_hr():
			frappe.throw(_("Pengajuan ini sudah diproses dan tidak bisa diubah. Batalkan lalu ajukan ulang."))
		if doc.employee != before.employee and not _is_hr():
			frappe.throw(_("Karyawan pada pengajuan ini tidak bisa diganti."))
		_validate_rencana(doc)


def _validate_rencana(doc):
	if not (doc.rencana_berangkat and doc.perkiraan_pulang):
		frappe.throw(_("Isi rencana berangkat dan perkiraan pulang."))
	berangkat, pulang = get_datetime(doc.rencana_berangkat), get_datetime(doc.perkiraan_pulang)
	if pulang <= berangkat:
		frappe.throw(_("Perkiraan pulang harus setelah rencana berangkat."))
	if (pulang - berangkat).days > MAKS_HARI:
		frappe.throw(_("Perjalanan dinas paling lama {0} hari per pengajuan.").format(MAKS_HARI))
	if not _is_hr() and getdate(berangkat) < getdate(nowdate()):
		frappe.throw(_("Tanggal berangkat {0} sudah lewat. Hubungi HRD.").format(frappe.format(berangkat, "Date")))

	for r in frappe.get_all(
		DOCTYPE,
		filters={"employee": doc.employee, "name": ["!=", doc.name or ""], "status": ["in", STATUS_AKTIF]},
		fields=["name", "rencana_berangkat", "perkiraan_pulang"],
	):
		if _tumpang(berangkat, pulang, get_datetime(r.rencana_berangkat), get_datetime(r.perkiraan_pulang)):
			frappe.throw(_("Waktunya bertabrakan dengan perjalanan dinas {0}.").format(bold(r.name)))


def after_insert(doc):
	for hrd in _hrd_untuk(doc.employee):
		_notify(
			doc,
			hrd,
			f"{bold(doc.employee_name)} mengajukan {bold('Perjalanan Dinas')} ke {frappe.utils.escape_html(doc.tujuan)} "
			f"({_label_rentang(doc.rencana_berangkat, doc.perkiraan_pulang)}): {doc.name}",
		)


def on_trash(doc):
	if doc.status in ("In Progress", "Completed"):
		frappe.throw(
			_(
				"Perjalanan dinas yang sudah berjalan/selesai tidak bisa dihapus karena saldo perdin dan "
				"absensinya sudah tercatat. Koreksi saldo lewat PJK Balance."
			)
		)


# ---------------------------------------------------------------------------
# Hak akses (hooks)
# ---------------------------------------------------------------------------


def has_permission(doc, ptype=None, user=None):
	user = user or frappe.session.user
	if user == "Administrator" or _is_hr(user) or "System Manager" in frappe.get_roles(user):
		return True
	return _employee_user(doc.employee) == user


def get_permission_query_conditions(user=None):
	user = user or frappe.session.user
	if user == "Administrator" or _is_hr(user) or "System Manager" in frappe.get_roles(user):
		return ""
	employees = frappe.get_all("Employee", filters={"user_id": user}, pluck="name")
	if not employees:
		return "1=0"
	return f"`tab{DOCTYPE}`.`employee` in ({', '.join(frappe.db.escape(e) for e in employees)})"


# ---------------------------------------------------------------------------
# Aksi
# ---------------------------------------------------------------------------


def _ambil(name: str, status_boleh: tuple[str, ...]):
	doc = frappe.get_doc(DOCTYPE, name)
	if doc.status not in status_boleh:
		frappe.throw(_("Pengajuan {0} berstatus {1}, aksi ini tidak bisa dilakukan.").format(bold(doc.name), bold(_(doc.status))))
	return doc


def _simpan(doc, aksi: str):
	doc.flags.perdin_aksi = aksi
	doc.flags.ignore_permissions = True
	doc.save()
	return doc.as_dict()


def _wajib_hrd(doc):
	user = frappe.session.user
	if not _is_hrd(user):
		frappe.throw(_("Hanya HRD yang bisa memproses perjalanan dinas."), title=_("Bukan HRD"))
	if user != "Administrator" and _employee_user(doc.employee) == user:
		frappe.throw(_("Kamu tidak bisa memproses perjalanan dinasmu sendiri."))


@frappe.whitelist(methods=["POST"])
def setujui(name: str):
	doc = _ambil(name, ("Pending HR",))
	_wajib_hrd(doc)
	doc.status = "Approved"
	doc.disetujui_hrd_oleh = frappe.session.user
	doc.disetujui_hrd_pada = now_datetime()
	hasil = _simpan(doc, "setujui")
	_notify(
		doc,
		_employee_user(doc.employee),
		f"{bold('Perjalanan Dinas')} {doc.name} ke {frappe.utils.escape_html(doc.tujuan)} {bold('disetujui')}. "
		"Tekan Mulai Perdin saat berangkat.",
	)
	return hasil


@frappe.whitelist(methods=["POST"])
def tolak(name: str, alasan: str):
	doc = _ambil(name, ("Pending HR",))
	_wajib_hrd(doc)
	if not (alasan or "").strip():
		frappe.throw(_("Isi alasan penolakan."))
	doc.status = "Rejected"
	doc.alasan_penolakan = alasan.strip()
	hasil = _simpan(doc, "tolak")
	_notify(
		doc,
		_employee_user(doc.employee),
		f"{bold('Perjalanan Dinas')} {doc.name} {bold('ditolak')}: {frappe.utils.escape_html(doc.alasan_penolakan)}",
	)
	return hasil


@frappe.whitelist(methods=["POST"])
def batalkan(name: str):
	doc = _ambil(name, ("Pending HR", "Approved"))
	if _employee_user(doc.employee) != frappe.session.user and not _is_hr():
		frappe.throw(_("Hanya karyawan yang bersangkutan atau HR yang bisa membatalkan."))
	doc.status = "Cancelled"
	hasil = _simpan(doc, "batalkan")
	if doc.disetujui_hrd_oleh:
		_notify(doc, doc.disetujui_hrd_oleh, f"{bold(doc.employee_name)} membatalkan {bold('Perjalanan Dinas')} {doc.name}")
	return hasil


def _simpan_foto(doc, jenis: str, photo: str | None):
	from hrms.xsha.checkin import decode_photo, validate_photo

	if not photo:
		frappe.throw(_("Selfie wajib diambil."))
	content = decode_photo(photo)
	validate_photo(content)
	stamp = now_datetime().strftime("%Y%m%d-%H%M%S")
	file_doc = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": f"perdin_{jenis}_{doc.employee}_{stamp}_{frappe.generate_hash(length=6)}.jpg",
			"is_private": 1,
			"content": content,
			"attached_to_doctype": DOCTYPE,
			"attached_to_name": doc.name,
			"attached_to_field": FOTO_FIELD[jenis],
		}
	)
	file_doc.flags.ignore_permissions = True
	file_doc.insert()
	return file_doc.file_url


def _cek_lokasi(latitude, longitude):
	if frappe.db.get_single_value("HR Settings", "allow_geolocation_tracking") and not (latitude or longitude):
		frappe.throw(_("Lokasi wajib untuk mencatat perjalanan dinas."))


def _wajib_sudah_checkout(employee: str, sekarang):
	"""Mulai perdin hanya setelah check-out kerja harian (log terakhir 24 jam ke belakang bukan IN)."""
	terakhir = frappe.db.get_value(
		"Employee Checkin",
		{"employee": employee, "time": ["between", [sekarang - datetime.timedelta(hours=24), sekarang]]},
		["log_type", "time"],
		order_by="time desc",
		as_dict=True,
	)
	if terakhir and terakhir.log_type == "IN":
		frappe.throw(
			_("Kamu masih tercatat check-in kerja sejak {0}. Check-out kerja harian dulu, baru Mulai Perdin.").format(
				get_datetime(terakhir.time).strftime("%d-%m-%Y %H:%M")
			),
			title=_("Belum Check-out"),
		)


@frappe.whitelist(methods=["POST"])
def mulai_perdin(name: str, latitude=None, longitude=None, photo: str | None = None):
	doc = _ambil(name, ("Approved",))
	if _employee_user(doc.employee) != frappe.session.user:
		frappe.throw(_("Hanya karyawan yang bersangkutan yang bisa memulai perdin ini."))
	sekarang = now_datetime()
	berangkat, pulang = get_datetime(doc.rencana_berangkat), get_datetime(doc.perkiraan_pulang)
	if sekarang < berangkat - datetime.timedelta(hours=JAM_BOLEH_MULAI_SEBELUM):
		frappe.throw(
			_("Perdin baru bisa dimulai mulai {0}.").format(
				(berangkat - datetime.timedelta(hours=JAM_BOLEH_MULAI_SEBELUM)).strftime("%d-%m-%Y %H:%M")
			)
		)
	if sekarang > pulang:
		frappe.throw(_("Perkiraan pulang perdin ini sudah lewat. Minta HRD mengisi jam perdin secara manual."))
	lain = perdin_berjalan(doc.employee)
	if lain:
		frappe.throw(_("Perjalanan dinas {0} masih berjalan.").format(bold(lain.name)))
	_wajib_sudah_checkout(doc.employee, sekarang)
	_cek_lokasi(latitude, longitude)
	doc.foto_mulai = _simpan_foto(doc, "mulai", photo)
	doc.mulai_perdin = sekarang
	doc.mulai_latitude, doc.mulai_longitude = flt(latitude), flt(longitude)
	doc.status = "In Progress"
	return _simpan(doc, "mulai")


def _selesaikan(doc, selesai):
	"""Hitung realisasi, masukkan saldo perdin, tandai absensi. doc.mulai_perdin sudah terisi."""
	from hrms.hr.doctype.pjk_balance.pjk_balance import berlaku_sampai_perdin, tambah_saldo_perdin

	mulai, selesai = get_datetime(doc.mulai_perdin), get_datetime(selesai)
	if selesai <= mulai:
		frappe.throw(_("Jam selesai harus setelah jam mulai perdin."))
	if selesai > now_datetime() + datetime.timedelta(minutes=5):
		frappe.throw(_("Jam selesai tidak boleh di masa depan."))
	if (selesai - mulai).days > MAKS_HARI:
		frappe.throw(_("Periksa jam mulai/selesai: perdin lebih dari {0} hari.").format(MAKS_HARI))
	menit = int((selesai - mulai).total_seconds() // 60)
	h = hitung_saldo(menit)
	doc.selesai_perdin = selesai
	doc.menit_realisasi = menit
	doc.jam_perdin = h["jam"]
	doc.jam_potongan = h["potongan"]
	doc.jam_saldo = h["saldo"]
	doc.berlaku_sampai = berlaku_sampai_perdin(selesai) if h["saldo"] else None
	doc.status = "Completed"
	doc.tanggal_absensi = ", ".join(str(t) for t in sinkron_absensi(doc, selesai)) or None
	if h["saldo"]:
		tambah_saldo_perdin(
			doc.employee,
			h["saldo"],
			doc.name,
			getdate(selesai),
			f"Perdin {doc.tujuan}: {h['jam']} jam - {h['potongan']} jam kerja",
		)


@frappe.whitelist(methods=["POST"])
def selesai_perdin(name: str, latitude=None, longitude=None, photo: str | None = None):
	doc = _ambil(name, ("In Progress",))
	if _employee_user(doc.employee) != frappe.session.user:
		frappe.throw(_("Hanya karyawan yang bersangkutan yang bisa menyelesaikan perdin ini."))
	_cek_lokasi(latitude, longitude)
	doc.foto_selesai = _simpan_foto(doc, "selesai", photo)
	doc.selesai_latitude, doc.selesai_longitude = flt(latitude), flt(longitude)
	_selesaikan(doc, now_datetime())
	hasil = _simpan(doc, "selesai")
	_kabari_selesai(doc)
	return hasil


@frappe.whitelist(methods=["POST"])
def selesaikan_manual(name: str, selesai: str, mulai: str | None = None):
	"""HRD: karyawan lupa menekan Selesai (status In Progress, isi `selesai`), atau tidak menekan Mulai
	sama sekali (status Approved, isi `mulai` dan `selesai`). Format waktu: YYYY-MM-DD HH:MM."""
	doc = _ambil(name, ("Approved", "In Progress"))
	_wajib_hrd(doc)
	if not selesai:
		frappe.throw(_("Isi jam selesai perdin."))
	if doc.status == "Approved":
		if not mulai:
			frappe.throw(_("Karyawan tidak menekan Mulai Perdin. Isi jam mulai dan jam selesai."))
		doc.mulai_perdin = get_datetime(mulai)
	doc.selesai_diisi_manual = 1
	_selesaikan(doc, get_datetime(selesai))
	hasil = _simpan(doc, "selesai_manual")
	doc.add_comment(
		"Info",
		_("Jam perdin diisi manual oleh {0}: {1}").format(
			frappe.utils.get_fullname(frappe.session.user), _label_rentang(doc.mulai_perdin, doc.selesai_perdin)
		),
	)
	_kabari_selesai(doc)
	return hasil


def _kabari_selesai(doc):
	pesan = f"{bold('Perjalanan Dinas')} {doc.name} selesai: {doc.jam_perdin} jam perdin, saldo perdin +{flt(doc.jam_saldo):g} jam"
	if doc.berlaku_sampai:
		pesan += f" (berlaku sampai {frappe.format(doc.berlaku_sampai, 'Date')})"
	_notify(doc, _employee_user(doc.employee), pesan)
	for hrd in _hrd_untuk(doc.employee):
		_notify(doc, hrd, f"{bold(doc.employee_name)}: {pesan}")


# ---------------------------------------------------------------------------
# Absensi
# ---------------------------------------------------------------------------


def _shift_tanggal(employee: str, tanggal) -> str | None:
	tanggal = getdate(tanggal)
	shift = frappe.db.get_value(
		"Shift Assignment",
		{
			"employee": employee,
			"docstatus": 1,
			"status": "Active",
			"start_date": ["<=", tanggal],
			"end_date": [">=", tanggal],
		},
		"shift_type",
		order_by="start_date desc",
	) or frappe.db.get_value(
		"Shift Assignment",
		{"employee": employee, "docstatus": 1, "status": "Active", "start_date": ["<=", tanggal], "end_date": ["is", "not set"]},
		"shift_type",
		order_by="start_date desc",
	)
	return shift or frappe.db.get_value("Employee", employee, "default_shift")


def tertutup_perdin(employee: str, tanggal, mulai, selesai) -> tuple[bool, str | None]:
	"""(apakah tanggal itu dihitung Perdin, shift tanggal itu). Dihitung Perdin kalau minimal setengah
	jam shift-nya tertutup perdin; hari libur / tanpa shift: minimal setengah jam kerja (4,5 jam)."""
	shift = _shift_tanggal(employee, tanggal)
	rentang = _rentang_shift(shift, tanggal) if shift and "LIBUR" not in shift.upper() else None
	if rentang:
		s_mulai, s_selesai = rentang[0], rentang[1]
		perlu = (s_selesai - s_mulai).total_seconds() / 2
		return _tumpang(mulai, selesai, s_mulai, s_selesai) >= perlu > 0, shift
	awal = datetime.datetime.combine(getdate(tanggal), datetime.time())
	return _tumpang(mulai, selesai, awal, awal + datetime.timedelta(days=1)) >= JAM_KERJA * 3600 / 2, None


def _ada_cuti(employee: str, tanggal) -> bool:
	return bool(
		frappe.db.exists(
			"Leave Application",
			{"employee": employee, "docstatus": 1, "status": "Approved", "from_date": ["<=", tanggal], "to_date": [">=", tanggal]},
		)
	)


def sinkron_absensi(doc, sampai) -> list:
	"""Buat Attendance "Perdin" untuk tanggal yang tertutup perdin [mulai_perdin, sampai], sampai hari ini.
	Absensi kerja biasa / cuti tidak diubah; Absent (karena tidak check-in) diganti Perdin."""
	mulai, sampai = get_datetime(doc.mulai_perdin), get_datetime(sampai)
	hari_ini = getdate(nowdate())
	hasil = []
	tanggal = add_days(getdate(mulai), -1)  # shift malam yang mulai sehari sebelumnya
	while getdate(tanggal) <= min(getdate(sampai), hari_ini):
		tanggal = getdate(tanggal)
		kena, shift = tertutup_perdin(doc.employee, tanggal, mulai, sampai)
		if kena and not _ada_cuti(doc.employee, tanggal):
			ada = frappe.get_all(
				"Attendance",
				filters={"employee": doc.employee, "attendance_date": tanggal, "docstatus": ["<", 2]},
				fields=["name", "status", "docstatus"],
			)
			if all(a.status == "Absent" for a in ada):
				for a in ada:
					att = frappe.get_doc("Attendance", a.name)
					att.flags.ignore_permissions = True
					att.cancel() if att.docstatus == 1 else att.delete(ignore_permissions=True)
				_buat_absensi(doc, tanggal, shift)
				hasil.append(tanggal)
			elif any(a.status == STATUS_PERDIN for a in ada):
				hasil.append(tanggal)
		tanggal = add_days(tanggal, 1)
	return hasil


def _buat_absensi(doc, tanggal, shift):
	att = frappe.get_doc(
		{
			"doctype": "Attendance",
			"employee": doc.employee,
			"attendance_date": tanggal,
			"status": STATUS_PERDIN,
			"company": doc.company,
			"shift": shift if shift and "LIBUR" not in shift.upper() else None,
		}
	)
	att.flags.ignore_permissions = True
	att.flags.xsha_perdin = doc.name
	att.insert()
	att.submit()
	att.add_comment("Info", _("Perjalanan dinas {0}").format(doc.name))


def attendance_before_validate(doc, method=None):
	"""Absent otomatis (tidak check-in) di tanggal yang tertutup perdin berjalan/selesai -> Perdin."""
	if doc.status != "Absent" or doc.docstatus != 0 or doc.flags.get("xsha_perdin") or not frappe.db.table_exists(DOCTYPE):
		return
	tanggal = getdate(doc.attendance_date)
	for p in frappe.get_all(
		DOCTYPE,
		filters={
			"employee": doc.employee,
			"status": ["in", ["In Progress", "Completed"]],
			"mulai_perdin": ["<", add_days(tanggal, 2)],
		},
		fields=["name", "mulai_perdin", "selesai_perdin", "status"],
	):
		sampai = get_datetime(p.selesai_perdin) if p.selesai_perdin else now_datetime()
		if sampai < datetime.datetime.combine(add_days(tanggal, -1), datetime.time()):
			continue
		kena, _shift = tertutup_perdin(doc.employee, tanggal, get_datetime(p.mulai_perdin), sampai)
		if kena:
			doc.status = STATUS_PERDIN
			doc.flags.xsha_perdin = p.name
			return


def sinkron_perdin_berjalan():
	"""Job per jam: tandai absensi Perdin untuk perdin yang masih berjalan (sampai jam sekarang)."""
	if not frappe.db.table_exists(DOCTYPE):
		return
	for name in frappe.get_all(DOCTYPE, filters={"status": "In Progress"}, pluck="name"):
		try:
			frappe.db.savepoint("xsha_perdin_absen")
			sinkron_absensi(frappe.get_doc(DOCTYPE, name), now_datetime())
			frappe.db.commit()
		except Exception:
			frappe.db.rollback(save_point="xsha_perdin_absen")
			frappe.log_error(title=f"Absensi perdin {name}")


def tolak_checkin_saat_perdin(employee: str, waktu=None):
	"""Dipanggil hrms.xsha.checkin.buat_checkin: selama perdin berjalan check-in harian ditolak.
	Check-in offline yang jamnya sebelum perdin dimulai tetap diterima."""
	p = perdin_berjalan(employee)
	if p and (not waktu or not p.mulai_perdin or get_datetime(waktu) >= get_datetime(p.mulai_perdin)):
		frappe.throw(
			_("Kamu sedang perjalanan dinas ({0}). Check-in harian tidak dipakai; tekan Selesai Perdin kalau sudah kembali.").format(
				p.name
			),
			title=_("Sedang Perdin"),
		)


# ---------------------------------------------------------------------------
# Data untuk aplikasi
# ---------------------------------------------------------------------------

LIST_FIELDS = [
	"name",
	"employee",
	"employee_name",
	"tujuan",
	"rencana_berangkat",
	"perkiraan_pulang",
	"status",
	"mulai_perdin",
	"selesai_perdin",
	"jam_saldo",
	"creation",
]


@frappe.whitelist()
def get_perdin_list(employee: str | None = None, for_approval: int = 0, limit: int | None = 10) -> list[dict]:
	user = frappe.session.user
	if cint(for_approval):
		if not _is_hrd(user):
			return []
		own = set(frappe.get_all("Employee", filters={"user_id": user}, pluck="name"))
		rows = frappe.get_all(
			DOCTYPE, filters={"status": "Pending HR"}, fields=LIST_FIELDS, order_by="creation desc", limit=limit
		)
		# perdin yang perkiraan pulangnya sudah lewat tapi belum diselesaikan: HRD perlu isi manual
		rows += frappe.get_all(
			DOCTYPE,
			filters={"status": ["in", ["Approved", "In Progress"]], "perkiraan_pulang": ["<", now_datetime()]},
			fields=LIST_FIELDS,
			order_by="perkiraan_pulang desc",
			limit=limit,
		)
		rows = [r for r in rows if r.employee not in own]
		return rows[: cint(limit)] if limit else rows

	employee = employee or _current_employee()
	if _employee_user(employee) != user and not _is_hr(user):
		frappe.throw(_("Tidak diizinkan."), frappe.PermissionError)
	return frappe.get_all(
		DOCTYPE, filters={"employee": employee}, fields=LIST_FIELDS, order_by="rencana_berangkat desc, creation desc", limit=limit
	)


@frappe.whitelist()
def get_perdin_aktif() -> list[dict]:
	"""Perdin milik karyawan yang bisa dimulai / sedang berjalan (panel di Home)."""
	employee = frappe.db.get_value("Employee", {"user_id": frappe.session.user, "status": "Active"}, "name")
	if not employee or not frappe.db.table_exists(DOCTYPE):
		return []
	sekarang = now_datetime()
	hasil = []
	for r in frappe.get_all(
		DOCTYPE,
		filters={"employee": employee, "status": ["in", ["Approved", "In Progress"]]},
		fields=LIST_FIELDS + ["keperluan"],
		order_by="rencana_berangkat asc",
	):
		berangkat = get_datetime(r.rencana_berangkat)
		if r.status == "In Progress" or (
			berangkat - datetime.timedelta(hours=JAM_BOLEH_MULAI_SEBELUM) <= sekarang <= get_datetime(r.perkiraan_pulang)
		):
			hasil.append(r)
	return hasil


@frappe.whitelist()
def get_info_aksi(name: str) -> dict:
	"""Tombol apa yang boleh ditampilkan aplikasi untuk user ini pada pengajuan ini."""
	doc = frappe.get_doc(DOCTYPE, name)
	doc.check_permission("read")
	user = frappe.session.user
	pemohon = _employee_user(doc.employee) == user
	hrd = _is_hrd(user) and (not pemohon or user == "Administrator")
	return {
		"bisa_setujui": doc.status == "Pending HR" and hrd,
		"bisa_tolak": doc.status == "Pending HR" and hrd,
		"bisa_batalkan": doc.status in ("Pending HR", "Approved") and (pemohon or _is_hr(user)),
		"bisa_selesai_manual": hrd and doc.status in ("Approved", "In Progress"),
	}
