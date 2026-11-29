// X-Sha: pilihan bahasa aplikasi X-PEOPLE (English default, Bahasa Indonesia).
// Pilihan disimpan per perangkat (localStorage), TIDAK mengubah User.language, supaya
// bahasa ERP Desk user yang sama tidak ikut berubah. Bahasa dikirim ke server lewat
// parameter `_lang` di setiap request API (urutan pertama di frappe.translate.get_language),
// sehingga pesan error/validasi dari server ikut bahasa yang dipilih.
const KEY = "xp:bahasa"
export const DAFTAR_BAHASA = ["en", "id"]
export const BAHASA_DEFAULT = "en"

function baca() {
	try {
		const v = localStorage.getItem(KEY)
		return DAFTAR_BAHASA.includes(v) ? v : BAHASA_DEFAULT
	} catch (e) {
		return BAHASA_DEFAULT
	}
}

export const bahasa = baca()

export function gantiBahasa(lang) {
	if (!DAFTAR_BAHASA.includes(lang) || lang === bahasa) return
	try {
		localStorage.setItem(KEY, lang)
	} catch (e) {
		// penyimpanan diblokir: tidak bisa mengingat pilihan, jangan muat ulang sia-sia
		return
	}
	window.location.reload()
}

function urlApiSendiri(url) {
	if (!url.includes("/api/")) return false
	return !url.startsWith("http") || url.startsWith(location.origin)
}

function tambahLangKeUrl(url) {
	if (/[?&]_lang=/.test(url)) return url
	return url + (url.includes("?") ? "&" : "?") + "_lang=" + bahasa
}

function headerJson(headers) {
	if (!headers) return false
	const ct = headers instanceof Headers ? headers.get("Content-Type") : headers["Content-Type"] || headers["content-type"]
	return Boolean(ct && ct.includes("application/json"))
}

// Body JSON: Frappe tidak membaca query string kalau body-nya JSON, jadi _lang disisipkan ke body.
function tambahLangKeBody(init) {
	const body = init?.body
	if (!body) return init
	if (typeof body === "string" && headerJson(init.headers)) {
		try {
			const data = JSON.parse(body)
			if (data && typeof data === "object" && !Array.isArray(data) && !("_lang" in data)) {
				return { ...init, body: JSON.stringify({ ...data, _lang: bahasa }) }
			}
		} catch (e) {
			// bukan JSON valid: biarkan apa adanya
		}
		return init
	}
	if (body instanceof FormData && !body.has("_lang")) body.append("_lang", bahasa)
	else if (body instanceof URLSearchParams && !body.has("_lang")) body.append("_lang", bahasa)
	return init
}

export function pasangBahasaRequest() {
	if (window.__xpBahasaRequest) return
	window.__xpBahasaRequest = true
	const fetchAsli = window.fetch.bind(window)
	window.fetch = (input, init) => {
		try {
			if (typeof input === "string" && urlApiSendiri(input)) {
				return fetchAsli(tambahLangKeUrl(input), tambahLangKeBody(init))
			}
		} catch (e) {
			// penanda bahasa tidak boleh mengganggu request
		}
		return fetchAsli(input, init)
	}
}

pasangBahasaRequest()
