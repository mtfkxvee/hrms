"""Bahasa aplikasi X-PEOPLE dikirim sebagai parameter `_lang` di setiap request API
(frontend/src/bahasa.js). Frappe membacanya saat menentukan bahasa request
(frappe.auth.HTTPRequest.set_lang -> frappe.translate.get_language).

Setelah itu `_lang` harus dibuang dari form_dict: beberapa endpoint meneruskan seluruh
form_dict apa adanya, mis. frappe.desk.reportview.get -> DatabaseQuery.execute(**args), yang
gagal dengan "unexpected keyword argument '_lang'" (semua daftar riwayat di aplikasi kosong,
29 Nov 2026).
"""

import frappe


def buang_param_lang():
	"""Hook before_request: dijalankan setelah bahasa request ditetapkan."""
	form_dict = getattr(frappe.local, "form_dict", None)
	if form_dict is not None and "_lang" in form_dict:
		form_dict.pop("_lang", None)
