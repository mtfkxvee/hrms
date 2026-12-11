"""Pending Off: libur dengan memotong saldo PJK dan/atau saldo Perdin (X-Sha).

Aturan (diminta Lutpi 11 Des 2026; sumber saldo Perdin ditambah 11 Des 2026):
- Diajukan lewat Leave Application dengan Leave Type yang dicentang "Pending Off".
- Tiap hari libur memotong 9 jam (setengah hari = 4,5 jam). Tidak memakai jatah cuti.
- Sumber saldo dipilih di pengajuan (field pending_off_sumber):
    PJK      : saldo PJK saja (perilaku awal)
    Perdin   : saldo perdin yang masih berlaku sampai tanggal libur terakhir
    Gabungan : saldo perdin (yang berlaku) dulu, kurangnya dari PJK
- Saat disimpan, saldo tersedia (saldo dikurangi Pending Off lain yang masih menunggu persetujuan)
  harus cukup; kalau kurang, pengajuan tidak bisa disimpan. Pembagian jam perdin/PJK disimpan di
  pending_off_jam_perdin / pending_off_jam_pjk.
- Persetujuan sama seperti cuti biasa: Atasan -> HRD (hrms/xsha/approval.py).
- Saldo baru dipotong saat disetujui final (submit Approved, dicek ulang) dan dikembalikan bila dibatalkan.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate

from hrms.hr.doctype.pjk_balance.pjk_balance import (
	get_saldo,
	get_saldo_perdin,
	kembalikan_saldo_perdin,
	pakai_saldo_perdin,
	ubah_saldo_pjk,
)

JAM_PER_HARI = 9
FIELD = "is_pending_off"
FIELD_SUMBER = "pending_off_sumber"
SUMBER = "Pending Off"
SUMBER_BATAL = "Pembatalan PJK"
PILIHAN_SUMBER = ("PJK", "Perdin", "Gabungan")


def _ada_field() -> bool:
	return frappe.get_meta("Leave Type").has_field(FIELD)


def _ada_field_sumber() -> bool:
	return frappe.get_meta("Leave Application").has_field(FIELD_SUMBER)


def is_pending_off(leave_type: str | None) -> bool:
	if not leave_type or not _ada_field():
		return False
	return bool(cint(frappe.get_cached_value("Leave Type", leave_type, FIELD)))


def pending_off_types() -> list[str]:
	if not _ada_field():
		return []
	return frappe.get_all("Leave Type", filters={FIELD: 1}, pluck="name")


def jam_untuk(total_leave_days) -> float:
	return flt(flt(total_leave_days) * JAM_PER_HARI, 1)


def _sumber(value) -> str:
	return value if value in PILIHAN_SUMBER else "PJK"


def _menunggu(employee: str, kecuali: str | None = None) -> list:
	"""Pending Off lain yang belum diputuskan (saldonya sedang 'dipesan')."""
	types = pending_off_types()
	if not types:
		return []
	filters = {
		"employee": employee,
		"leave_type": ["in", types],
		"docstatus": 0,
		"status": ["not in", ["Rejected", "Cancelled"]],
	}
	if kecuali:
		filters["name"] = ["!=", kecuali]
	fields = ["name", "total_leave_days", "to_date"]
	if _ada_field_sumber():
		fields += ["pending_off_jam_perdin", "pending_off_jam_pjk"]
	return frappe.get_all("Leave Application", filters=filters, fields=fields)


def _dipesan(r) -> tuple[float, float]:
	"""(jam perdin, jam PJK) yang dipesan satu pengajuan. Pengajuan lama tanpa pembagian = PJK semua."""
	perdin, pjk = flt(r.get("pending_off_jam_perdin")), flt(r.get("pending_off_jam_pjk"))
	if not perdin and not pjk:
		pjk = jam_untuk(r.total_leave_days)
	return perdin, pjk


def jam_dipesan(employee: str, kecuali: str | None = None) -> float:
	"""Jam PJK yang sudah 'dipesan' Pending Off lain yang belum diputuskan."""
	return flt(sum(_dipesan(r)[1] for r in _menunggu(employee, kecuali)), 1)


def jam_perdin_dipesan(employee: str, kecuali: str | None = None) -> float:
	return flt(sum(_dipesan(r)[0] for r in _menunggu(employee, kecuali)), 1)


def tanggal_pending_off_perdin_menunggu(employee: str) -> list:
	"""Tanggal libur terakhir dari Pending Off yang memesan saldo perdin dan belum diputuskan
	(dipakai job hangus supaya saldo yang dipesan tidak hangus sebelum diputuskan)."""
	return [r.to_date for r in _menunggu(employee) if _dipesan(r)[0] > 0]


def info_saldo(employee: str, total_leave_days, kecuali: str | None = None, sumber=None, to_date=None) -> dict:
	sumber = _sumber(sumber)
	butuh = jam_untuk(total_leave_days)
	saldo = get_saldo(employee)
	dipesan = jam_dipesan(employee, kecuali)
	tersedia = flt(saldo - dipesan, 1)

	# dihitung untuk semua sumber supaya form bisa menampilkan saldo perdin sebagai pilihan
	saldo_perdin = get_saldo_perdin(employee, to_date)
	dipesan_perdin = jam_perdin_dipesan(employee, kecuali)
	tersedia_perdin = max(0, flt(saldo_perdin - dipesan_perdin, 1))

	if sumber == "PJK":
		jam_perdin, jam_pjk = 0, butuh
	elif sumber == "Perdin":
		jam_perdin, jam_pjk = butuh, 0
	else:
		jam_perdin = flt(min(butuh, tersedia_perdin), 1)
		jam_pjk = flt(butuh - jam_perdin, 1)

	cukup = butuh > 0 and tersedia_perdin >= jam_perdin and (jam_pjk == 0 or tersedia >= jam_pjk)
	return {
		"sumber": sumber,
		"saldo": saldo,
		"dipesan": dipesan,
		"tersedia": tersedia,
		"saldo_perdin": saldo_perdin,
		"dipesan_perdin": dipesan_perdin,
		"tersedia_perdin": tersedia_perdin,
		"butuh": butuh,
		"jam_perdin": jam_perdin,
		"jam_pjk": jam_pjk,
		"jam_per_hari": JAM_PER_HARI,
		"cukup": cukup,
	}


def _pesan_kurang(info: dict) -> str:
	sumber = info.get("sumber", "PJK")
	if sumber == "PJK":
		pesan = _("Saldo PJK tidak cukup untuk Pending Off: butuh {0} jam, tersedia {1} jam.").format(
			frappe.bold(f"{info['butuh']:g}"), frappe.bold(f"{info['tersedia']:g}")
		)
		if info["dipesan"]:
			pesan += " " + _("({0} jam sudah dipesan pengajuan Pending Off lain yang menunggu persetujuan.)").format(
				f"{info['dipesan']:g}"
			)
		return pesan
	if sumber == "Perdin":
		return _(
			"Saldo perdin yang masih berlaku di tanggal libur tidak cukup: butuh {0} jam, tersedia {1} jam. "
			"Pilih sumber Gabungan atau PJK."
		).format(frappe.bold(f"{info['butuh']:g}"), frappe.bold(f"{flt(info['tersedia_perdin']):g}"))
	return _(
		"Saldo tidak cukup untuk Pending Off: butuh {0} jam, tersedia perdin {1} jam + PJK {2} jam."
	).format(
		frappe.bold(f"{info['butuh']:g}"),
		frappe.bold(f"{flt(info['tersedia_perdin']):g}"),
		frappe.bold(f"{info['tersedia']:g}"),
	)


@frappe.whitelist()
def cek_saldo(
	employee: str,
	leave_type: str | None = None,
	from_date: str | None = None,
	to_date: str | None = None,
	half_day: int = 0,
	half_day_date: str | None = None,
	name: str | None = None,
	sumber: str | None = None,
) -> dict:
	"""Dipanggil form X-PEOPLE / desk: jenis ini Pending Off? sisa saldo cukup atau tidak."""
	from hrms.hr.doctype.leave_application.leave_application import get_number_of_leave_days

	if not is_pending_off(leave_type):
		return {"pending_off": False}
	frappe.get_doc("Employee", employee).check_permission("read")
	hari = 0
	if from_date and to_date:
		hari = get_number_of_leave_days(employee, leave_type, from_date, to_date, cint(half_day), half_day_date)
	info = info_saldo(employee, hari, name, sumber, to_date)
	info.update(pending_off=True, hari=flt(hari), pilihan_sumber=list(PILIHAN_SUMBER))
	return info


# ---------------------------------------------------------------------------
# Kait ke Leave Application (hooks.py)
# ---------------------------------------------------------------------------


def _set_pembagian(doc, info):
	if _ada_field_sumber():
		doc.pending_off_sumber = info["sumber"]
		doc.pending_off_jam_perdin = info["jam_perdin"]
		doc.pending_off_jam_pjk = info["jam_pjk"]


def validate(doc, method=None):
	if not is_pending_off(doc.leave_type):
		if _ada_field_sumber() and doc.docstatus == 0:
			doc.pending_off_jam_perdin = doc.pending_off_jam_pjk = 0
		return
	if doc.docstatus != 0 or doc.status in ("Rejected", "Cancelled"):
		return
	info = info_saldo(
		doc.employee, doc.total_leave_days, None if doc.is_new() else doc.name, doc.get(FIELD_SUMBER), doc.to_date
	)
	if not info["cukup"]:
		frappe.throw(_pesan_kurang(info), title=_("Saldo Tidak Cukup"))
	_set_pembagian(doc, info)


def before_submit(doc, method=None):
	if not is_pending_off(doc.leave_type) or doc.status != "Approved":
		return
	# saat disetujui final, saldo dicek lagi tanpa pesanan pengajuan lain (bisa sudah terpakai untuk
	# telat/pulang cepat); pembagian perdin/PJK dihitung ulang dari saldo saat ini
	sumber = _sumber(doc.get(FIELD_SUMBER))
	butuh = jam_untuk(doc.total_leave_days)
	saldo = get_saldo(doc.employee)
	saldo_perdin = get_saldo_perdin(doc.employee, doc.to_date) if sumber != "PJK" else 0
	if sumber == "PJK":
		jam_perdin = 0
	elif sumber == "Perdin":
		jam_perdin = butuh
	else:
		jam_perdin = flt(min(butuh, saldo_perdin), 1)
	jam_pjk = flt(butuh - jam_perdin, 1)
	if saldo_perdin < jam_perdin or saldo < jam_pjk:
		info = {"sumber": sumber, "butuh": butuh, "tersedia": saldo, "dipesan": 0, "tersedia_perdin": saldo_perdin}
		frappe.throw(_pesan_kurang(info), title=_("Saldo Tidak Cukup"))
	_set_pembagian(doc, {"sumber": sumber, "jam_perdin": jam_perdin, "jam_pjk": jam_pjk})


def on_submit(doc, method=None):
	if not is_pending_off(doc.leave_type) or doc.status != "Approved":
		return
	jam_perdin = flt(doc.get("pending_off_jam_perdin")) if _ada_field_sumber() else 0
	jam_pjk = flt(doc.get("pending_off_jam_pjk")) if _ada_field_sumber() else jam_untuk(doc.total_leave_days)
	if not jam_perdin and not jam_pjk:
		jam_pjk = jam_untuk(doc.total_leave_days)
	periode = doc.from_date if doc.from_date == doc.to_date else f"{doc.from_date} s.d. {doc.to_date}"
	keterangan = f"Pending Off {flt(doc.total_leave_days):g} hari ({periode})"
	if jam_perdin:
		pakai_saldo_perdin(doc.employee, jam_perdin, SUMBER, doc.name, keterangan, per_tanggal=getdate(doc.to_date))
	if jam_pjk:
		ubah_saldo_pjk(doc.employee, -jam_pjk, SUMBER, doc.name, keterangan)


def on_cancel(doc, method=None):
	"""Kembalikan saldo yang pernah dipotong pengajuan ini (dihitung dari riwayat, aman dipanggil ulang)."""
	if not frappe.db.table_exists("PJK Balance History"):
		return
	total = frappe.db.sql(
		"""select coalesce(sum(h.perubahan), 0)
		from `tabPJK Balance History` h
		join `tabPJK Balance` b on b.name = h.parent
		where b.employee = %s and h.referensi = %s and h.sumber in (%s, %s)
		and coalesce(h.jenis, 'PJK') = 'PJK'""",
		(doc.employee, doc.name, SUMBER, SUMBER_BATAL),
	)[0][0]
	if flt(total, 1) < 0:
		ubah_saldo_pjk(doc.employee, -flt(total, 1), SUMBER_BATAL, doc.name, "Pending Off dibatalkan")
	kembalikan_saldo_perdin(doc.employee, doc.name, "Pending Off dibatalkan")
