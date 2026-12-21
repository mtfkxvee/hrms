# Jalankan: bench --site <site> run-tests --module hrms.xsha.test_cuti_outlet

from frappe.tests.utils import FrappeTestCase

from hrms.xsha.cuti_outlet import is_holiday_list_outlet, tanggal_libur_dari_jadwal


def j(shift, mulai, selesai=None):
	return {"shift_type": shift, "start_date": mulai, "end_date": selesai}


class TestCutiOutlet(FrappeTestCase):
	def test_tanggal_merah_masuk_tetap_dipotong(self):
		# A: 23-25 Des semua masuk (25 = Natal) -> tidak ada hari libur
		jadwal = [j("PAGI 08.00-17.00", "2026-12-23"), j("SIANG 12.00-21.00", "2026-12-24", "2026-12-25")]
		jadwal[0]["end_date"] = "2026-12-23"
		self.assertEqual(tanggal_libur_dari_jadwal(jadwal, "2026-12-23", "2026-12-25"), [])

	def test_libur_mingguan_tidak_dipotong(self):
		# B: 24 Des LIBUR
		jadwal = [
			j("PAGI 08.00-17.00", "2026-12-23", "2026-12-23"),
			j("LIBUR", "2026-12-24", "2026-12-24"),
			j("SIANG 12.00-21.00", "2026-12-25", "2026-12-25"),
		]
		self.assertEqual(tanggal_libur_dari_jadwal(jadwal, "2026-12-23", "2026-12-25"), ["2026-12-24"])

	def test_jadwal_kosong_dianggap_masuk(self):
		self.assertEqual(tanggal_libur_dari_jadwal([], "2026-12-23", "2026-12-25"), [])

	def test_libur_dan_kerja_di_hari_sama_dianggap_masuk(self):
		jadwal = [j("LIBUR", "2026-12-25", "2026-12-25"), j("MIDDLE 10.00-19.00", "2026-12-25", "2026-12-25")]
		self.assertEqual(tanggal_libur_dari_jadwal(jadwal, "2026-12-25", "2026-12-25"), [])

	def test_rentang_dipotong_dan_tanpa_akhir(self):
		jadwal = [j("LIBUR", "2026-12-20", "2026-12-31"), j("PAGI 08.00-17.00", "2026-12-26")]
		self.assertEqual(
			tanggal_libur_dari_jadwal(jadwal, "2026-12-24", "2026-12-27"), ["2026-12-24", "2026-12-25"]
		)

	def test_holiday_list(self):
		self.assertTrue(is_holiday_list_outlet("TANGGAL MERAH OUTLET 2026-2027"))
		self.assertFalse(is_holiday_list_outlet("LIBUR HOLDING 2026-2027"))
		self.assertFalse(is_holiday_list_outlet("normal"))
		self.assertFalse(is_holiday_list_outlet(None))
