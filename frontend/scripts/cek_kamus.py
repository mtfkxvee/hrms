"""X-Sha: cek kamus bahasa aplikasi X-PEOPLE (frontend/src/locale).

Aturan:
- Setiap teks yang tampil di aplikasi ada di TEPAT SATU kamus:
  id.json untuk teks bersumber Inggris, en.json untuk teks bersumber Indonesia.
- Placeholder ({0}, {1}, ...) di terjemahan sama dengan di teks sumber.
- Tidak ada kunci ganda di file JSON.

Sumber teks: __("...") dan label/title di frontend/src, label & pilihan Select doctype yang
tampil di form aplikasi. Jalankan dari folder hrms:  python frontend/scripts/cek_kamus.py
Keluar dengan kode 1 kalau ada masalah.
"""

import glob
import json
import os
import re
import sys

HRMS = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SRC = os.path.join(HRMS, "frontend", "src")
LOCALE = os.path.join(SRC, "locale")
APPS = os.path.dirname(HRMS)

# doctype yang form/list-nya tampil di aplikasi
DOCTYPES = [
	"Attendance Request", "Employee Advance", "Employee Checkin", "Expense Claim", "Expense Claim Detail",
	"Expense Taxes and Charges", "Expense Claim Advance", "Leave Application", "Overtime Request",
	"Salary Slip", "Salary Detail", "Shift Assignment", "Shift Request", "Employee", "PJK Balance",
	"PJK Balance History", "Perjalanan Dinas",
]
# bukan teks tampilan (kunci/peran internal)
ABAIKAN = {"saya", "tim", "ya", "tidak"}

STR = r'''("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|`(?:[^`\\]|\\.)*`)'''


def unq(s):
	return s[1:-1].replace("\\'", "'").replace('\\"', '"').replace("\\n", "\n")


def load_json_unik(path):
	dup = []

	def hook(pairs):
		seen = {}
		for k, v in pairs:
			if k in seen:
				dup.append(k)
			seen[k] = v
		return seen

	with open(path, encoding="utf-8") as f:
		return json.load(f, object_pairs_hook=hook), dup


def kumpulkan():
	teks = {}

	def add(t, where):
		if t and t.strip() and t not in ABAIKAN:
			teks.setdefault(t, set()).add(where)

	for f in glob.glob(os.path.join(SRC, "**", "*.*"), recursive=True):
		if not f.endswith((".vue", ".js", ".ts")) or os.sep + "locale" + os.sep in f:
			continue
		rel = os.path.relpath(f, SRC).replace("\\", "/")
		src = open(f, encoding="utf-8").read()
		for m in re.finditer(r"__\(\s*" + STR, src):
			add(unq(m.group(1)), f"{rel}:{src.count(chr(10), 0, m.start()) + 1}")
		for m in re.finditer(r"\b(label|title|text|message|placeholder|description|header|subtitle)\s*:\s*" + STR, src):
			v = unq(m.group(2))
			if re.search(r"[A-Za-z]{2}", v) and not v.startswith(("hrms.", "/", "#")) and "${" not in v:
				add(v, f"{rel}:{src.count(chr(10), 0, m.start()) + 1}")
		for m in re.finditer(r"(?:TAB_BUTTONS|TABS|tabButtons|buttons)\s*[=:]\s*\[([^\]]*)\]", src):
			for s in re.findall(STR, m.group(1)):
				v = unq(s)
				if re.search(r"[A-Za-z]{2}", v):
					add(v, f"{rel}:{src.count(chr(10), 0, m.start()) + 1}")
		for m in re.finditer(r"const\s+([A-Z_]{3,})\s*=\s*" + STR, src):
			if re.search(r"__\(\s*" + m.group(1), src):
				add(unq(m.group(2)), rel)

	for dt in DOCTYPES:
		sn = dt.lower().replace(" ", "_")
		paths = [p for base in ("hrms", "erpnext") for p in glob.glob(os.path.join(APPS, base, "**", "doctype", sn, sn + ".json"), recursive=True)]
		add(dt, "doctype")
		if not paths:
			continue
		meta = json.load(open(paths[0], encoding="utf-8"))
		for fld in meta.get("fields", []):
			if fld.get("hidden"):
				continue
			if fld.get("label"):
				add(fld["label"], f"{dt}.{fld['fieldname']}")
			if fld.get("fieldtype") == "Select":
				for o in (fld.get("options") or "").split("\n"):
					if o.strip():
						add(o.strip(), f"{dt}.{fld['fieldname']}")
	return teks


def placeholder(s):
	return sorted(re.findall(r"\{\d*\}", s))


def main():
	sys.stdout.reconfigure(encoding="utf-8")
	idd, dup_id = load_json_unik(os.path.join(LOCALE, "id.json"))
	en, dup_en = load_json_unik(os.path.join(LOCALE, "en.json"))
	masalah = []
	for k in dup_id:
		masalah.append(f"kunci ganda di id.json: {k!r}")
	for k in dup_en:
		masalah.append(f"kunci ganda di en.json: {k!r}")
	for k in set(idd) & set(en):
		masalah.append(f"ada di id.json DAN en.json: {k!r}")
	for nama, kamus in (("id.json", idd), ("en.json", en)):
		for k, v in kamus.items():
			if placeholder(k) != placeholder(v):
				masalah.append(f"placeholder beda di {nama}: {k!r} -> {v!r}")
			if not v.strip():
				masalah.append(f"terjemahan kosong di {nama}: {k!r}")

	teks = kumpulkan()
	for t, where in sorted(teks.items()):
		if t not in idd and t not in en and t.strip() not in idd and t.strip() not in en:
			masalah.append(f"belum diterjemahkan: {t!r}  ({', '.join(sorted(where)[:2])})")

	tidak_terpakai = [k for k in list(idd) + list(en) if k.split(":")[0] not in teks and k not in teks]
	print(f"teks di aplikasi: {len(teks)} | id.json: {len(idd)} | en.json: {len(en)}")
	if tidak_terpakai:
		print(f"info: {len(tidak_terpakai)} kunci tidak ditemukan di kode (mungkin dari data/server): {tidak_terpakai[:15]}")
	for m in masalah:
		print("MASALAH:", m)
	if masalah:
		sys.exit(1)
	print("OK: semua teks punya terjemahan.")


if __name__ == "__main__":
	main()
