"""Pending Off: libur dengan memotong saldo PJK (X-Sha).

Aturan (diminta Lutpi 11 Des 2026):
- Diajukan lewat Leave Application dengan Leave Type yang dicentang "Pending Off".
- Tiap hari libur memotong 9 jam PJK (setengah hari = 4,5 jam). Tidak memakai jatah cuti.
- Saat disimpan, saldo PJK tersedia (saldo dikurangi Pending Off lain yang masih menunggu
  persetujuan) harus cukup; kalau kurang, pengajuan tidak bisa disimpan.
- Persetujuan sama seperti cuti biasa: Atasan -> HRD (hrms/xsha/approval.py).
- Saldo baru dipotong saat disetujui final (submit Approved) dan dikembalikan bila dibatalkan.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

from hrms.hr.doctype.pjk_balance.pjk_balance import get_saldo, ubah_saldo_pjk

JAM_PER_HARI = 9
FIELD = "is_pending_off"
SUMBER = "Pending Off"
SUMBER_BATAL = "Pembatalan PJK"


def _ada_field() -> bool:
	return frappe.get_meta("Leave Type").has_field(FIELD)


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


def jam_dipesan(employee: str, kecuali: str | None = None) -> float:
	"""Jam PJK yang sudah 'dipesan' Pending Off lain yang belum diputuskan."""
	types = pending_off_types()
	if not types:
		return 0
	filters = {
		"employee": employee,
		"leave_type": ["in", types],
		"docstatus": 0,
		"status": ["not in", ["Rejected", "Cancelled"]],
	}
	if kecuali:
		filters["name"] = ["!=", kecuali]
	hari = frappe.get_all("Leave Application", filters=filters, pluck="total_leave_days")
	return jam_untuk(sum(flt(h) for h in hari))


def info_saldo(employee: str, total_leave_days, kecuali: str | None = None) -> dict:
	saldo = get_saldo(employee)
	dipesan = jam_dipesan(employee, kecuali)
	tersedia = flt(saldo - dipesan, 1)
	butuh = jam_untuk(total_leave_days)
	return {
		"saldo": saldo,
		"dipesan": dipesan,
		"tersedia": tersedia,
		"butuh": butuh,
		"jam_per_hari": JAM_PER_HARI,
		"cukup": butuh > 0 and tersedia >= butuh,
	}


def _pesan_kurang(info: dict) -> str:
	pesan = _("Saldo PJK tidak cukup untuk Pending Off: butuh {0} jam, tersedia {1} jam.").format(
		frappe.bold(f"{info['butuh']:g}"), frappe.bold(f"{info['tersedia']:g}")
	)
	if info["dipesan"]:
		pesan += " " + _("({0} jam sudah dipesan pengajuan Pending Off lain yang menunggu persetujuan.)").format(
			f"{info['dipesan']:g}"
		)
	return pesan


@frappe.whitelist()
def cek_saldo(
	employee: str,
	leave_type: str | None = None,
	from_date: str | None = None,
	to_date: str | None = None,
	half_day: int = 0,
	half_day_date: str | None = None,
	name: str | None = None,
) -> dict:
	"""Dipanggil form X-PEOPLE / desk: jenis ini Pending Off? sisa PJK cukup atau tidak."""
	from hrms.hr.doctype.leave_application.leave_application import get_number_of_leave_days

	if not is_pending_off(leave_type):
		return {"pending_off": False}
	frappe.get_doc("Employee", employee).check_permission("read")
	hari = 0
	if from_date and to_date:
		hari = get_number_of_leave_days(employee, leave_type, from_date, to_date, cint(half_day), half_day_date)
	info = info_saldo(employee, hari, name)
	info.update(pending_off=True, hari=flt(hari))
	return info


# ---------------------------------------------------------------------------
# Kait ke Leave Application (hooks.py)
# ---------------------------------------------------------------------------


def validate(doc, method=None):
	if not is_pending_off(doc.leave_type) or doc.docstatus != 0:
		return
	if doc.status in ("Rejected", "Cancelled"):
		return
	info = info_saldo(doc.employee, doc.total_leave_days, None if doc.is_new() else doc.name)
	if not info["cukup"]:
		frappe.throw(_pesan_kurang(info), title=_("Saldo PJK Tidak Cukup"))


def before_submit(doc, method=None):
	if not is_pending_off(doc.leave_type) or doc.status != "Approved":
		return
	# saat disetujui final, saldo dicek lagi (bisa sudah terpakai untuk PJK telat/pulang cepat)
	saldo, butuh = get_saldo(doc.employee), jam_untuk(doc.total_leave_days)
	if saldo < butuh:
		info = {"butuh": butuh, "tersedia": saldo, "dipesan": 0}
		frappe.throw(_pesan_kurang(info), title=_("Saldo PJK Tidak Cukup"))


def on_submit(doc, method=None):
	if not is_pending_off(doc.leave_type) or doc.status != "Approved":
		return
	jam = jam_untuk(doc.total_leave_days)
	periode = doc.from_date if doc.from_date == doc.to_date else f"{doc.from_date} s.d. {doc.to_date}"
	ubah_saldo_pjk(
		doc.employee,
		-jam,
		SUMBER,
		doc.name,
		f"Pending Off {flt(doc.total_leave_days):g} hari ({periode})",
	)


def on_cancel(doc, method=None):
	"""Kembalikan PJK yang pernah dipotong pengajuan ini (dihitung dari riwayat, aman dipanggil ulang)."""
	if not frappe.db.table_exists("PJK Balance History"):
		return
	total = frappe.db.sql(
		"""select coalesce(sum(h.perubahan), 0)
		from `tabPJK Balance History` h
		join `tabPJK Balance` b on b.name = h.parent
		where b.employee = %s and h.referensi = %s and h.sumber in (%s, %s)""",
		(doc.employee, doc.name, SUMBER, SUMBER_BATAL),
	)[0][0]
	if flt(total, 1) < 0:
		ubah_saldo_pjk(doc.employee, -flt(total, 1), SUMBER_BATAL, doc.name, "Pending Off dibatalkan")
