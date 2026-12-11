# Copyright (c) 2026, X-Sha
# Aturan ada di hrms/xsha/perdin.py

from frappe.model.document import Document

from hrms.xsha import perdin


class PerjalananDinas(Document):
	def validate(self):
		perdin.validate(self)

	def after_insert(self):
		perdin.after_insert(self)

	def on_trash(self):
		perdin.on_trash(self)
