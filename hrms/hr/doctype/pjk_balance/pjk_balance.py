# Copyright (c) 2026, X-Sha
# PJK Balance: saldo PJK dan saldo Perdin per karyawan (satu dokumen per karyawan).
# - PJK: angka `saldo`. HRD mengubahnya manual (wajib Keterangan Perubahan); sistem lewat ubah_saldo_pjk()
#   (lembur PJK selesai, pengambilan PJK, Pending Off). Tidak hangus.
# - Perdin: tabel `rincian_perdin`, satu baris per perjalanan dinas dengan tanggal hangusnya sendiri
#   (1 bulan setelah perdin selesai). `saldo_perdin` = jumlah sisa yang masih berlaku.
#   Sistem lewat tambah_saldo_perdin() / pakai_saldo_perdin() / kembalikan_saldo_perdin();
#   HRD bisa mengubah Sisa atau menambah baris manual (wajib Keterangan Perubahan).
# Semua perubahan tercatat di Riwayat (kolom Jenis = PJK / Perdin).

import json

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_months, flt, getdate, now_datetime, nowdate

DOCTYPE = "PJK Balance"
RINCIAN = "PJK Balance Perdin"
BULAN_BERLAKU_PERDIN = 1


class PJKBalance(Document):
	def validate(self):
		self.saldo = flt(self.saldo, 1)
		if self.saldo < 0:
			frappe.throw(_("Saldo PJK tidak boleh kurang dari 0."))

		sistem = self.flags.get("pjk_sistem")
		sebelum = 0 if self.is_new() else flt(frappe.db.get_value(DOCTYPE, self.name, "saldo"), 1)
		perubahan = flt(self.saldo - sebelum, 1)
		perubahan_perdin = [] if sistem else self._perubahan_perdin_manual()

		if (perubahan or perubahan_perdin) and not sistem and not (self.keterangan_perubahan or "").strip():
			frappe.throw(
				_("Isi Keterangan Perubahan dulu (alasan saldo PJK/Perdin ditambah/dikurangi)."),
				title=_("Keterangan Wajib"),
			)
		self._hitung_saldo_perdin()
		if perubahan and not sistem:
			self._catat(perubahan, "Manual HRD", None, self.keterangan_perubahan.strip())
		for row, delta in perubahan_perdin:
			self._catat(delta, "Manual HRD", row.perjalanan_dinas, self.keterangan_perubahan.strip(), jenis="Perdin",
						alokasi={row.name: delta})
		self.keterangan_perubahan = None

	def _perubahan_perdin_manual(self):
		"""Baris rincian perdin yang diubah/ditambah HRD di form: [(row, selisih jam)]."""
		lama = {}
		if not self.is_new():
			lama = {
				r.name: flt(r.sisa, 1)
				for r in frappe.get_all(RINCIAN, filters={"parent": self.name, "parenttype": DOCTYPE}, fields=["name", "sisa"])
			}
		hasil = []
		for row in self.get("rincian_perdin") or []:
			row.sisa = flt(row.sisa, 1)
			if row.sisa < 0:
				frappe.throw(_("Sisa saldo perdin tidak boleh kurang dari 0 (baris {0}).").format(row.idx))
			if not row.berlaku_sampai:
				frappe.throw(_("Isi Berlaku Sampai di rincian perdin baris {0}.").format(row.idx))
			if row.name in lama:
				delta = flt(row.sisa - lama[row.name], 1)
			else:  # baris baru dari HRD
				if not row.name:
					row.name = frappe.generate_hash(length=10)
				row.jam = row.jam or row.sisa
				delta = row.sisa
			if delta:
				hasil.append((row, delta))
		hapus = set(lama) - {r.name for r in self.get("rincian_perdin") or []}
		if hapus:
			frappe.throw(_("Baris rincian perdin tidak boleh dihapus. Ubah Sisa menjadi 0 kalau saldonya mau dihilangkan."))
		return hasil

	def _hitung_saldo_perdin(self):
		hari_ini = getdate(nowdate())
		self.saldo_perdin = flt(
			sum(flt(r.sisa) for r in self.get("rincian_perdin") or [] if r.berlaku_sampai and getdate(r.berlaku_sampai) >= hari_ini),
			1,
		)

	def _catat(self, perubahan, sumber, referensi, keterangan, jenis="PJK", alokasi=None):
		if jenis == "Perdin":
			self._hitung_saldo_perdin()
		self.append(
			"riwayat",
			{
				"waktu": now_datetime(),
				"jenis": jenis,
				"sumber": sumber,
				"perubahan": perubahan,
				"saldo_setelah": self.saldo_perdin if jenis == "Perdin" else self.saldo,
				"referensi": referensi,
				"keterangan": keterangan,
				"oleh": frappe.session.user,
				"alokasi": json.dumps(alokasi) if alokasi else None,
			},
		)


# ---------------------------------------------------------------------------
# PJK
# ---------------------------------------------------------------------------


def get_saldo(employee: str) -> float:
	if not frappe.db.table_exists(DOCTYPE):
		return 0
	return flt(frappe.db.get_value(DOCTYPE, {"employee": employee}, "saldo"), 1)


def _doc_terkunci(employee: str):
	"""Dokumen saldo karyawan dengan baris terkunci (hindari dobel hitung); dibuat kalau belum ada."""
	name = frappe.db.get_value(DOCTYPE, {"employee": employee}, "name")
	if name:
		frappe.db.get_value(DOCTYPE, name, "name", for_update=True)
		return frappe.get_doc(DOCTYPE, name)
	doc = frappe.new_doc(DOCTYPE)
	doc.employee = employee
	doc.saldo = 0
	return doc


def _simpan_sistem(doc):
	doc.flags.pjk_sistem = True
	doc.flags.ignore_permissions = True
	doc.save()


def ubah_saldo_pjk(employee: str, jam: float, sumber: str, referensi: str | None = None, keterangan: str | None = None):
	"""Tambah (jam > 0) atau kurangi (jam < 0) saldo PJK karyawan dari sistem, tercatat di Riwayat."""
	jam = flt(jam, 1)
	if not jam:
		return
	doc = _doc_terkunci(employee)
	doc.saldo = flt(flt(doc.saldo) + jam, 1)
	if doc.saldo < 0:
		frappe.throw(_("Saldo PJK tidak cukup."))
	doc._catat(jam, sumber, referensi, keterangan)
	_simpan_sistem(doc)
	return doc.saldo


# ---------------------------------------------------------------------------
# Perdin
# ---------------------------------------------------------------------------


def berlaku_sampai_perdin(tanggal_selesai) -> str:
	return str(add_months(getdate(tanggal_selesai), BULAN_BERLAKU_PERDIN))


def rincian_perdin(employee: str, per_tanggal=None) -> list:
	"""Baris saldo perdin yang masih ada sisanya dan berlaku sampai per_tanggal (bawaan: hari ini),
	urut dari yang paling cepat hangus."""
	if not frappe.db.table_exists(RINCIAN):
		return []
	name = frappe.db.get_value(DOCTYPE, {"employee": employee}, "name")
	if not name:
		return []
	return frappe.get_all(
		RINCIAN,
		filters={
			"parent": name,
			"parenttype": DOCTYPE,
			"sisa": [">", 0],
			"berlaku_sampai": [">=", getdate(per_tanggal or nowdate())],
		},
		fields=["name", "perjalanan_dinas", "tanggal_selesai", "berlaku_sampai", "jam", "sisa"],
		order_by="berlaku_sampai asc, idx asc",
	)


def get_saldo_perdin(employee: str, per_tanggal=None) -> float:
	return flt(sum(flt(r.sisa) for r in rincian_perdin(employee, per_tanggal)), 1)


def tambah_saldo_perdin(employee: str, jam: float, perjalanan_dinas: str, tanggal_selesai, keterangan: str | None = None):
	"""Saldo dari perjalanan dinas yang selesai: satu baris rincian baru, berlaku 1 bulan."""
	jam = flt(jam, 1)
	if jam <= 0:
		return
	doc = _doc_terkunci(employee)
	row = doc.append(
		"rincian_perdin",
		{
			"perjalanan_dinas": perjalanan_dinas,
			"tanggal_selesai": getdate(tanggal_selesai),
			"berlaku_sampai": berlaku_sampai_perdin(tanggal_selesai),
			"jam": jam,
			"sisa": jam,
		},
	)
	row.name = frappe.generate_hash(length=10)
	doc._catat(jam, "Perjalanan Dinas", perjalanan_dinas, keterangan, jenis="Perdin", alokasi={row.name: jam})
	_simpan_sistem(doc)
	return doc.saldo_perdin


def pakai_saldo_perdin(
	employee: str, jam: float, sumber: str, referensi: str, keterangan: str | None = None, per_tanggal=None
) -> dict:
	"""Kurangi saldo perdin `jam` jam dari baris yang paling cepat hangus (yang masih berlaku per_tanggal).
	Mengembalikan {nama baris: jam dipakai}. Gagal (throw) kalau saldo kurang."""
	jam = flt(jam, 1)
	if jam <= 0:
		return {}
	doc = _doc_terkunci(employee)
	batas = getdate(per_tanggal or nowdate())
	baris = sorted(
		(r for r in doc.get("rincian_perdin") or [] if flt(r.sisa) > 0 and getdate(r.berlaku_sampai) >= batas),
		key=lambda r: (getdate(r.berlaku_sampai), r.idx),
	)
	if flt(sum(flt(r.sisa) for r in baris), 1) < jam:
		frappe.throw(_("Saldo perdin tidak cukup."))
	sisa_butuh, alokasi = jam, {}
	for r in baris:
		if sisa_butuh <= 0:
			break
		ambil = flt(min(flt(r.sisa), sisa_butuh), 1)
		r.sisa = flt(flt(r.sisa) - ambil, 1)
		sisa_butuh = flt(sisa_butuh - ambil, 1)
		alokasi[r.name] = -ambil
	doc._catat(-jam, sumber, referensi, keterangan, jenis="Perdin", alokasi=alokasi)
	_simpan_sistem(doc)
	return alokasi


def kembalikan_saldo_perdin(employee: str, referensi: str, keterangan: str | None = None) -> float:
	"""Kembalikan semua saldo perdin yang pernah dipakai `referensi` (check-in / Pending Off) ke baris asalnya,
	dihitung dari riwayat sehingga aman dipanggil ulang. Baris yang sudah lewat masa berlaku tetap
	diisi kembali, tapi tidak terhitung di saldo (dihanguskan job harian)."""
	name = frappe.db.get_value(DOCTYPE, {"employee": employee}, "name")
	if not name:
		return 0
	riwayat = frappe.get_all(
		"PJK Balance History",
		filters={"parent": name, "parenttype": DOCTYPE, "jenis": "Perdin", "referensi": referensi,
				 "sumber": ["in", ["Pengambilan Perdin", "Pending Off", "Pembatalan Perdin"]]},
		fields=["alokasi"],
	)
	per_baris = {}
	for h in riwayat:
		for baris, jam in json.loads(h.alokasi or "{}").items():
			per_baris[baris] = flt(per_baris.get(baris, 0) + flt(jam), 1)
	per_baris = {b: -j for b, j in per_baris.items() if j < 0}
	if not per_baris:
		return 0
	doc = _doc_terkunci(employee)
	total, alokasi = 0, {}
	for r in doc.get("rincian_perdin") or []:
		if r.name in per_baris:
			r.sisa = flt(flt(r.sisa) + per_baris[r.name], 1)
			alokasi[r.name] = per_baris[r.name]
			total = flt(total + per_baris[r.name], 1)
	if total:
		doc._catat(total, "Pembatalan Perdin", referensi, keterangan, jenis="Perdin", alokasi=alokasi)
		_simpan_sistem(doc)
	return total


def hanguskan_saldo_perdin():
	"""Job harian: sisa saldo perdin yang sudah lewat masa berlaku dinolkan dan dicatat "Perdin Hangus".
	Baris yang masih dipesan Pending Off yang menunggu persetujuan (tanggal liburnya dalam masa berlaku)
	ditunda sampai pengajuan itu diputuskan."""
	if not frappe.db.table_exists(RINCIAN):
		return
	hari_ini = getdate(nowdate())
	baris = frappe.get_all(
		RINCIAN,
		filters={"parenttype": DOCTYPE, "sisa": [">", 0], "berlaku_sampai": ["<", hari_ini]},
		fields=["parent"],
		distinct=True,
	)
	for parent in {b.parent for b in baris}:
		try:
			frappe.db.savepoint("xsha_perdin_hangus")
			employee = frappe.db.get_value(DOCTYPE, parent, "employee")
			from hrms.xsha.pending_off import tanggal_pending_off_perdin_menunggu

			ditahan = tanggal_pending_off_perdin_menunggu(employee)
			doc = _doc_terkunci(employee)
			for r in doc.get("rincian_perdin") or []:
				if flt(r.sisa) <= 0 or getdate(r.berlaku_sampai) >= hari_ini:
					continue
				if any(getdate(t) <= getdate(r.berlaku_sampai) for t in ditahan):
					continue
				jam = flt(r.sisa, 1)
				r.sisa = 0
				doc._catat(
					-jam,
					"Perdin Hangus",
					r.perjalanan_dinas,
					_("Saldo perdin lewat masa berlaku ({0})").format(frappe.format(r.berlaku_sampai, "Date")),
					jenis="Perdin",
					alokasi={r.name: -jam},
				)
			_simpan_sistem(doc)
			frappe.db.commit()
		except Exception:
			frappe.db.rollback(save_point="xsha_perdin_hangus")
			frappe.log_error(title=f"Perdin hangus {parent}")
