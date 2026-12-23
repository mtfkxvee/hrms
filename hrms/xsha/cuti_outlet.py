"""Hari libur cuti karyawan outlet mengikuti jadwal shift (X-Sha).

Aturan (diminta HRD, Bu Hanifa, 21 Des 2026):
- Karyawan outlet liburnya tidak tentu dan tidak semua tanggal merah libur. Jadi hari yang tidak
  memotong cuti adalah hari yang di jadwalnya LIBUR (Shift Assignment ber-shift LIBUR hasil Import
  Jadwal Shift), bukan tanggal di Holiday List.
- Hari yang di jadwalnya masuk kerja tetap memotong cuti, termasuk tanggal merah. Hari yang belum
  ada jadwalnya juga dianggap masuk (memotong cuti).
- Hanya berlaku untuk karyawan yang memakai Holiday List outlet ("TANGGAL MERAH OUTLET ...").
  Karyawan holding (Finance, HR, Marketing, HO) memakai Holiday List LIBUR HOLDING dan tetap
  memakai aturan bawaan: Minggu dan tanggal merah tidak memotong cuti.
- Holiday List outlet tidak diubah, karena tetap dipakai untuk menandai lembur tanggal merah.

Dipakai oleh leave_application.get_number_of_leave_days (jumlah hari cuti, saldo, ledger, form
X-PEOPLE, Pending Off) dan LeaveApplication.update_attendance (absensi On Leave).
"""

import datetime

import frappe
from frappe.utils import getdate

from erpnext.setup.doctype.employee.employee import get_holiday_list_for_employee

PENANDA_HOLIDAY_LIST_OUTLET = "OUTLET"


def is_shift_libur(shift_type: str | None) -> bool:
	return bool(shift_type) and "LIBUR" in shift_type.upper()


def is_holiday_list_outlet(holiday_list: str | None) -> bool:
	return bool(holiday_list) and PENANDA_HOLIDAY_LIST_OUTLET in holiday_list.upper()


def tanggal_libur_dari_jadwal(jadwal, from_date, to_date) -> list[str]:
	"""Tanggal (YYYY-MM-DD) dalam rentang yang di jadwalnya LIBUR.

	jadwal: daftar dict {shift_type, start_date, end_date (boleh kosong)}.
	Kalau di hari yang sama ada shift kerja dan LIBUR sekaligus, hari itu dianggap masuk kerja.
	"""
	awal, akhir = getdate(from_date), getdate(to_date)
	libur, kerja = set(), set()
	for j in jadwal:
		mulai = max(getdate(j["start_date"]), awal)
		selesai = min(getdate(j["end_date"]), akhir) if j.get("end_date") else akhir
		tujuan = libur if is_shift_libur(j.get("shift_type")) else kerja
		hari = mulai
		while hari <= selesai:
			tujuan.add(hari)
			hari += datetime.timedelta(days=1)
	return sorted(str(d) for d in libur - kerja)


def _jadwal(employee: str, from_date, to_date) -> list[dict]:
	return frappe.get_all(
		"Shift Assignment",
		filters={
			"employee": employee,
			"docstatus": 1,
			"status": "Active",
			"start_date": ["<=", getdate(to_date)],
		},
		or_filters=[["end_date", ">=", getdate(from_date)], ["end_date", "is", "not set"]],
		fields=["shift_type", "start_date", "end_date"],
	)


def is_hari_libur(employee: str, tanggal, holiday_list: str | None = None) -> bool:
	"""Hari libur untuk absensi (koreksi absen / kartu check-in).

	Outlet: hanya hari yang di roster-nya LIBUR (tanggal merah tidak otomatis libur).
	Lainnya (holding): aturan bawaan Holiday List (Minggu + tanggal merah).
	"""
	from erpnext.setup.doctype.employee.employee import is_holiday

	libur = libur_cuti_outlet(employee, tanggal, tanggal, holiday_list)
	if libur is None:
		return bool(is_holiday(employee, getdate(tanggal)))
	return str(getdate(tanggal)) in libur


def libur_cuti_outlet(employee: str, from_date, to_date, holiday_list: str | None = None) -> list[str] | None:
	"""Tanggal libur (tidak memotong cuti) untuk karyawan outlet, atau None kalau bukan outlet.

	None berarti pemanggil memakai aturan bawaan (Holiday List).
	"""
	if not holiday_list:
		holiday_list = get_holiday_list_for_employee(employee, raise_exception=False)
	if not is_holiday_list_outlet(holiday_list):
		return None
	return tanggal_libur_dari_jadwal(_jadwal(employee, from_date, to_date), from_date, to_date)
