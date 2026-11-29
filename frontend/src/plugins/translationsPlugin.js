// X-Sha: terjemahan aplikasi memakai kamus sendiri (src/locale), bukan terjemahan bawaan
// Frappe/ERPNext. Terjemahan bawaan banyak yang keliru arti (mis. "Check Out" = "Periksa",
// "Leaves" = "Daun-daun") dan bisa tertimpa app lain (pos_next), jadi tidak dipakai di sini.
// - id: kamus id.json untuk teks bersumber Inggris
// - en: kamus en.json untuk teks X-Sha yang bersumber Indonesia
// Teks yang tidak ada di kamus tampil apa adanya. Cek kelengkapan: python frontend/scripts/cek_kamus.py (dari folder hrms)
import { bahasa } from "@/bahasa"
import id from "@/locale/id.json"
import en from "@/locale/en.json"

const KAMUS = { id, en }

function makeTranslationFunction() {
	const messages = KAMUS[bahasa] || {}

	function translate(txt, replace, context = null) {
		if (!txt || typeof txt != "string") return txt

		let translated_text = ""
		if (context) {
			translated_text = messages[`${txt}:${context}`]
		}
		if (!translated_text) {
			translated_text = messages[txt] || messages[txt.trim()] || txt
		}
		if (replace && typeof replace === "object") {
			translated_text = format(translated_text, replace)
		}

		return translated_text
	}

	function format(str, args) {
		if (str == undefined) return str

		let unkeyed_index = 0
		return str.replace(/\{(\w*)\}/g, (match, key) => {
			if (key === "") {
				key = unkeyed_index
				unkeyed_index++
			}
			if (key == +key) {
				return args[key] !== undefined ? args[key] : match
			}
		})
	}

	return { translate }
}

const { translate } = makeTranslationFunction()

export { translate }

export const translationsPlugin = {
	async isReady() {},
	install(/** @type {import('vue').App} */ app, options) {
		const __ = translate
		app.config.globalProperties.__ = __
		app.provide("$translate", __)
	},
}
