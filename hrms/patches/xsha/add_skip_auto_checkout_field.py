"""Pengecualian auto checkout X-PEOPLE per karyawan (lihat hrms/xsha/auto_checkout.py).

Custom field Employee:
- custom_tanpa_auto_checkout: dicentang HR untuk karyawan yang tidak dibuatkan check-out
  otomatis (permintaan Lutpi, 29 Nov 2026). Kalau lupa check-out, Attendance-nya kembali ke
  perilaku bawaan (log IN tanpa OUT = 0 jam) dan dibetulkan HR lewat koreksi absen.

Idempotent: aman dijalankan ulang.
"""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

DT = "Employee"

CUSTOM_FIELDS = {
	DT: [
		{
			"fieldname": "custom_tanpa_auto_checkout",
			"label": "Exclude from Auto Checkout",
			"fieldtype": "Check",
			"default": "0",
			"in_standard_filter": 1,
			"description": "Do not create an automatic check-out when this employee forgets to check out (X-PEOPLE)",
			"insert_after": "attendance_device_id",
		},
	]
}


def execute():
	create_custom_fields(CUSTOM_FIELDS, ignore_validate=True)
	frappe.clear_cache(doctype=DT)
