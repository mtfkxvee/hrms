"""Endpoint check-in X-Sha untuk aplikasi PWA.

Menggantikan alur lama (upload selfie publik saat foto diambil, lalu insert log terpisah):
- A07: selfie disimpan sebagai file private dan di-attach ke log check-in
- A08: foto yang terlalu gelap ditolak di server
- A09: foto dan log dibuat dalam satu request; jika check-in gagal, file ikut dibatalkan
- A10: respons memberi tahu jika log berada di luar shift (tidak akan dihitung)
- A17: jam memakai jam server (lihat rules.checkin_before_validate), kecuali check-in
  offline yang dikirim belakangan lewat hrms.xsha.offline.sync_checkin
"""

import base64
import io
import re

import frappe
from frappe import _
from frappe.utils import cint, flt, now_datetime

SELFIE_FIELD = "custom_foto_selfie"
MAX_PHOTO_BYTES = 3 * 1024 * 1024
# Rata-rata kecerahan (0-255) minimal. Foto kamera tertutup biasanya < 15.
MIN_BRIGHTNESS = 35


def _current_employee() -> str:
	employee = frappe.db.get_value(
		"Employee", {"user_id": frappe.session.user, "status": "Active"}, "name"
	)
	if not employee:
		frappe.throw(_("Akun Anda belum terhubung ke data karyawan aktif. Hubungi HR."))
	return employee


def decode_photo(photo: str) -> bytes:
	"""Terima data URL / base64 JPEG atau PNG, kembalikan bytes."""
	if "," in photo and photo.startswith("data:"):
		photo = photo.split(",", 1)[1]
	try:
		content = base64.b64decode(photo, validate=True)
	except Exception:
		frappe.throw(_("Format foto tidak valid."))

	if len(content) > MAX_PHOTO_BYTES:
		frappe.throw(_("Ukuran foto terlalu besar (maksimal 3 MB)."))
	if not (content[:3] == b"\xff\xd8\xff" or content[:8] == b"\x89PNG\r\n\x1a\n"):
		frappe.throw(_("Foto harus berformat JPEG atau PNG."))
	return content


def photo_brightness(content: bytes) -> float:
	from PIL import Image, ImageStat

	with Image.open(io.BytesIO(content)) as img:
		img = img.convert("L")
		img.thumbnail((200, 200))
		return ImageStat.Stat(img).mean[0]


def validate_photo(content: bytes):
	if photo_brightness(content) < MIN_BRIGHTNESS:
		frappe.throw(
			_("Foto terlalu gelap. Pastikan wajah terlihat jelas dan kamera tidak tertutup, lalu foto ulang."),
			title=_("Foto Tidak Jelas"),
		)


def selfie_required() -> bool:
	field = frappe.get_meta("Employee Checkin").get_field(SELFIE_FIELD)
	return bool(field and field.reqd)


def _jam(td) -> str:
	"""timedelta jam Shift Type -> '12.00'."""
	menit = int(td.total_seconds() // 60) % (24 * 60)
	return f"{menit // 60:02d}.{menit % 60:02d}"


@frappe.whitelist()
def shift_hari_ini() -> dict:
	"""Info untuk kartu check-in: jadwal shift hari ini milik user yang login, supaya karyawan
	tahu jam masuknya sebelum check-in (mis. jadwal SIANG tapi datang pagi). Hanya membaca."""
	from frappe.utils import getdate

	employee = frappe.db.get_value(
		"Employee", {"user_id": frappe.session.user, "status": "Active"}, ["name", "default_shift"], as_dict=True
	)
	if not employee:
		return {}
	hari_ini = getdate()

	shift_types = frappe.get_all(
		"Shift Assignment",
		filters={"employee": employee.name, "docstatus": 1, "status": "Active", "start_date": ["<=", hari_ini]},
		or_filters=[["end_date", ">=", hari_ini], ["end_date", "is", "not set"]],
		pluck="shift_type",
		order_by="start_date",
	)
	if not shift_types and employee.default_shift:
		shift_types = [employee.default_shift]

	shifts = []
	for nama in dict.fromkeys(shift_types):
		st = frappe.db.get_value("Shift Type", nama, ["start_time", "end_time", "holiday_list"], as_dict=True)
		if not st:
			continue
		libur = "LIBUR" in nama.upper()
		shifts.append(
			{
				"shift": nama,
				# "CISARUNI MALAM 20.00-08.00" -> "CISARUNI MALAM" (jam ditampilkan terpisah)
				"label": re.sub(r"\s*\d{1,2}[.:]\d{2}\s*-\s*\d{1,2}[.:]\d{2}\s*$", "", nama) or nama,
				"libur": libur,
				"jam": None if libur else f"{_jam(st.start_time)}–{_jam(st.end_time)}",
				# tanggal libur menurut absen otomatis (ShiftType.get_holiday_list): di tanggal ini
				# tidak check-in TIDAK ditandai Absent; kalau masuk tetap tercatat hadir.
				"hari_libur": _hari_libur(st.holiday_list, employee.name, hari_ini),
			}
		)

	cuti = frappe.db.get_value(
		"Leave Application",
		{"employee": employee.name, "docstatus": 1, "status": "Approved",
		 "from_date": ["<=", hari_ini], "to_date": [">=", hari_ini]},
		"leave_type",
	)
	# belum di-submit = masih menunggu atasan (Draft) atau HRD (Approved oleh atasan, docstatus 0)
	pengajuan = frappe.db.get_value(
		"Shift Request",
		{"employee": employee.name, "docstatus": 0, "status": ["in", ["Draft", "Approved"]],
		 "from_date": ["<=", hari_ini], "to_date": [">=", hari_ini]},
		"shift_type",
	)
	return {
		"tanggal": str(hari_ini),
		"shifts": shifts,
		"cuti": cuti,
		"pengajuan_shift": pengajuan,
		# libur menurut holiday list karyawan (dipakai kalau tidak ada jadwal shift)
		"hari_libur": _hari_libur(None, employee.name, hari_ini),
	}


def _hari_libur(shift_holiday_list, employee, tanggal):
	"""Keterangan libur (mis. 'Hari Raya Natal') kalau `tanggal` libur, else None.
	Holiday list sama persis dgn absen otomatis: Shift Type.holiday_list, kalau kosong holiday
	list karyawan (ShiftType.get_holiday_list -> get_dates_for_attendance melewati tanggal ini).
	Holiday list outlet tidak dipakai (lihat cuti_outlet)."""
	from erpnext.setup.doctype.employee.employee import get_holiday_list_for_employee

	from hrms.xsha.cuti_outlet import is_holiday_list_outlet

	holiday_list = shift_holiday_list or get_holiday_list_for_employee(employee, False)
	# outlet: libur cuma dari roster (shift LIBUR), tanggal merah tetap hari kerja kalau terjadwal
	# - sama dgn absen otomatis (shift_type.get_dates_for_attendance)
	if not holiday_list or is_holiday_list_outlet(holiday_list):
		return None
	hari = frappe.db.get_value("Holiday", {"parent": holiday_list, "holiday_date": tanggal}, "description")
	if hari is None:
		return None
	# deskripsi holiday bisa berisi HTML / kosong
	return re.sub(r"<[^>]+>", "", hari or "").strip() or _("Hari libur")


@frappe.whitelist(methods=["POST"])
def create_checkin(
	log_type: str, latitude=None, longitude=None, photo: str | None = None, ambil_pjk=0
) -> dict:
	# ambil_pjk=N: karyawan memilih "Ya, pakai PJK" N jam di pop-up (hrms.xsha.pjk.cek_pjk)
	return buat_checkin(log_type, latitude, longitude, photo, ambil_pjk=ambil_pjk)


def buat_checkin(
	log_type: str,
	latitude=None,
	longitude=None,
	photo: str | None = None,
	waktu_offline=None,
	offline_id: str | None = None,
	ambil_pjk=0,
) -> dict:
	"""Buat log check-in milik user yang login.

	waktu_offline diisi hanya oleh hrms.xsha.offline.sync_checkin: jam check-in yang
	tercatat di HP saat server tidak bisa dihubungi (sudah divalidasi di sana).
	"""
	if log_type not in ("IN", "OUT"):
		frappe.throw(_("Jenis log tidak valid."))

	employee = _current_employee()
	# X-Sha: selama perjalanan dinas berjalan, absen harian tidak dipakai (hrms/xsha/perdin.py)
	from hrms.xsha.perdin import tolak_checkin_saat_perdin

	tolak_checkin_saat_perdin(employee, waktu_offline or now_datetime())
	has_selfie_field = frappe.get_meta("Employee Checkin").has_field(SELFIE_FIELD)

	content = None
	if photo:
		content = decode_photo(photo)
		validate_photo(content)
	elif has_selfie_field and selfie_required():
		frappe.throw(_("Selfie wajib diambil sebelum check-in."))

	file_doc = None
	try:
		if content and has_selfie_field:
			stamp = now_datetime().strftime("%Y%m%d-%H%M%S")
			file_doc = frappe.get_doc(
				{
					"doctype": "File",
					"file_name": f"selfie_{employee}_{stamp}_{frappe.generate_hash(length=6)}.jpg",
					"is_private": 1,
					"content": content,
				}
			)
			file_doc.flags.ignore_permissions = True
			file_doc.insert()

		checkin = frappe.get_doc(
			{
				"doctype": "Employee Checkin",
				"employee": employee,
				"log_type": log_type,
				"time": now_datetime(),
				"latitude": flt(latitude) if latitude not in (None, "") else None,
				"longitude": flt(longitude) if longitude not in (None, "") else None,
			}
		)
		if file_doc:
			checkin.set(SELFIE_FIELD, file_doc.file_url)
		if waktu_offline:
			# A17 tetap berlaku untuk check-in biasa; jam offline dipakai lewat flag ini
			checkin.flags.xsha_waktu_offline = waktu_offline
			checkin.time = waktu_offline
			checkin.custom_offline = 1
			checkin.custom_offline_id = offline_id
			checkin.custom_waktu_terkirim = now_datetime()
		pjk_dipakai = None
		if not waktu_offline:
			from hrms.xsha import pjk

			# dihitung ulang di server; kalau sudah tidak memenuhi, jadi check-in biasa
			pjk_dipakai = pjk.siapkan(checkin, ambil_pjk)
		checkin.insert()
		if pjk_dipakai:
			pjk.potong_saldo(checkin, pjk_dipakai)

		if file_doc:
			file_doc.db_set(
				{
					"attached_to_doctype": "Employee Checkin",
					"attached_to_name": checkin.name,
					"attached_to_field": SELFIE_FIELD,
				}
			)
	except Exception:
		# File fisik baru juga dihapus oleh File.on_rollback saat request di-rollback,
		# tapi hapus eksplisit supaya tidak bergantung pada urutan rollback.
		if file_doc and file_doc.name:
			try:
				file_doc.delete(ignore_permissions=True)
			except Exception:
				pass
		raise

	return {
		"name": checkin.name,
		"log_type": checkin.log_type,
		"time": checkin.time,
		"shift": checkin.shift,
		"offshift": cint(checkin.offshift),
		"pjk_jam": flt(checkin.get("pjk_jam")),
		"perdin_jam": flt(checkin.get("perdin_jam")),
	}
