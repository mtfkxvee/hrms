// X-Sha: label "Menunggu Atasan" / "Menunggu HRD" di daftar pengajuan (cuti, ganti shift, koreksi absen).
// Tahapnya ditentukan server (hrms.xsha.approval.get_approval_stages) dengan aturan yang sama seperti tombol
// Approve, supaya kasus khusus (cuti diinput HRD, karyawan tanpa atasan) tidak salah label.
// Semua item satu daftar dikumpulkan lalu diminta dalam satu panggilan per doctype.
import { reactive } from "vue"
import { call } from "frappe-ui"

const hasil = reactive({}) // "doctype::name::versi" -> { stage, approver_name }
const antre = {} // doctype -> Map(name -> key)
let jadwal = null

const kunci = (doctype, doc, versi) => `${doctype}::${doc.name}::${versi}`

function kirim() {
	jadwal = null
	for (const [doctype, daftar] of Object.entries(antre)) {
		delete antre[doctype]
		const names = [...daftar.keys()]
		call("hrms.xsha.approval.get_approval_stages", { doctype, names })
			.then((data) => {
				for (const [name, key] of daftar) hasil[key] = data?.[name] || { stage: null }
			})
			.catch(() => {
				// gagal (mis. offline): pakai label cadangan dari status dokumen, tanpa mengulang terus
				for (const key of daftar.values()) hasil[key] = null
			})
	}
}

/**
 * Tahap persetujuan sebuah pengajuan Draft: "supervisor", "hrd", null (sudah diputuskan), atau
 * undefined selama belum ada jawaban server.
 * versi = nilai yang berubah saat tahap berubah (status + docstatus), supaya label ikut diperbarui.
 */
export function tahapPersetujuan(doctype, doc, versi) {
	if (!doc?.name || (doc.docstatus || 0) !== 0) return null
	const key = kunci(doctype, doc, versi)
	if (!(key in hasil)) {
		hasil[key] = undefined
		if (!antre[doctype]) antre[doctype] = new Map()
		antre[doctype].set(doc.name, key)
		if (!jadwal) jadwal = setTimeout(kirim, 0)
	}
	return hasil[key]
}

/** Label badge: Pending Supervisor (Menunggu Atasan) / Pending HR (Menunggu HRD). */
export function labelMenunggu(tahap, cadangan) {
	if (tahap?.stage === "supervisor") return "Pending Supervisor"
	if (tahap?.stage === "hrd") return "Pending HR"
	return cadangan
}
