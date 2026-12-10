# X-Sha: alokasi Cuti Tahunan otomatis (dijalankan harian lewat scheduler_events).
#
# A. Karyawan genap 1 tahun masa kerja (Date of Joining + 1 tahun) mendapat jatah proporsional
#    1 hari per bulan tersisa di tahun itu:
#      - genap tgl 1-14  (minggu 1-2): 13 - bulan hari, berlaku dari tanggal genap s/d 31 Des
#      - genap tgl 15+   (minggu 3-4): 12 - bulan hari, berlaku dari tgl 1 bulan berikutnya s/d 31 Des
#      - genap Desember tgl 15+: tidak ada; ikut jatah 12 hari 1 Januari
# B. Setiap 1 Januari semua karyawan aktif yang sudah genap 1 tahun mendapat 12 hari (1 Jan - 31 Des).
#    Sisa tahun lalu tidak dibawa (alokasi lama berakhir 31 Des).
#
# Karyawan yang sudah punya alokasi Cuti Tahunan di periode itu (mis. diinput manual HRD) dilewati.
# Jadwal mengejar hari yang terlewat (server mati) sampai HARI_KEJAR hari ke belakang.
from datetime import date

import frappe
from frappe.utils import add_days, add_years, formatdate, getdate

CUTI_TAHUNAN = "CUTI TAHUNAN"
JATAH_SETAHUN = 12
HARI_KEJAR = 7


def tanggal_genap(date_of_joining) -> date:
	# add_years: 29 Feb -> 28 Feb tahun berikutnya
	return getdate(add_years(getdate(date_of_joining), 1))


def hitung_jatah_pertama(genap: date) -> tuple[int, date | None]:
	"""(jumlah hari, berlaku mulai) untuk karyawan yang pertama kali genap 1 tahun."""
	if genap.day <= 14:
		return 13 - genap.month, genap
	if genap.month == 12:
		return 0, None
	return 12 - genap.month, date(genap.year, genap.month + 1, 1)


def jalankan(hari_ini=None):
	hari_ini = getdate(hari_ini)
	karyawan = frappe.get_all(
		"Employee",
		filters={"status": "Active", "date_of_joining": ("is", "set")},
		fields=["name", "employee_name", "company", "date_of_joining"],
	)
	for emp in karyawan:
		genap = tanggal_genap(emp.date_of_joining)

		# A. genap 1 tahun dalam HARI_KEJAR hari terakhir (termasuk hari ini)
		if add_days(hari_ini, -(HARI_KEJAR - 1)) <= genap <= hari_ini:
			jatah, mulai = hitung_jatah_pertama(genap)
			if jatah > 0:
				minggu = "minggu 1-2" if genap.day <= 14 else "minggu 3-4"
				_buat_alokasi(
					emp,
					jatah,
					mulai,
					date(genap.year, 12, 31),
					f"Otomatis: genap 1 tahun {formatdate(genap)} ({minggu}) -> {jatah} hari",
				)

		# B. reset tahunan: 1 Januari (dikejar s/d HARI_KEJAR hari pertama Januari)
		awal_tahun = date(hari_ini.year, 1, 1)
		if hari_ini <= add_days(awal_tahun, HARI_KEJAR - 1) and genap <= awal_tahun:
			_buat_alokasi(
				emp,
				JATAH_SETAHUN,
				awal_tahun,
				date(hari_ini.year, 12, 31),
				f"Otomatis: jatah Cuti Tahunan {hari_ini.year}",
			)


def _buat_alokasi(emp, jatah: int, mulai: date, sampai: date, keterangan: str):
	sudah_ada = frappe.db.exists(
		"Leave Allocation",
		{
			"employee": emp.name,
			"leave_type": CUTI_TAHUNAN,
			"docstatus": 1,
			"from_date": ("<=", sampai),
			"to_date": (">=", mulai),
		},
	)
	if sudah_ada:
		return

	try:
		alokasi = frappe.get_doc(
			{
				"doctype": "Leave Allocation",
				"employee": emp.name,
				"company": emp.company,
				"leave_type": CUTI_TAHUNAN,
				"from_date": mulai,
				"to_date": sampai,
				"new_leaves_allocated": jatah,
				"description": keterangan,
			}
		)
		alokasi.flags.ignore_permissions = True
		alokasi.insert()
		alokasi.submit()
		frappe.db.commit()
	except Exception:
		frappe.db.rollback()
		frappe.log_error(title=f"Gagal alokasi Cuti Tahunan otomatis {emp.name}")
