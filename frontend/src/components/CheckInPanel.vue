<template>
	<div class="flex flex-col bg-white rounded w-full py-6 px-4 border-none">
		<h2 class="text-lg font-bold text-gray-900">
			{{ __("Hey, {0} 👋", [employee?.data?.first_name]) }}
		</h2>

		<!-- X-Sha: jadwal hari ini, supaya tidak check-in di luar shift (mis. jadwal SIANG tapi datang pagi) -->
		<div v-if="infoShift" class="text-sm mt-1.5" :class="infoShift.warna">
			<FeatherIcon name="clock" class="w-3.5 inline -mt-0.5 mr-1" />{{ infoShift.teks }}
			<div v-if="shiftHariIni.data?.pengajuan_shift" class="text-xs text-orange-600 mt-0.5">
				{{ __("Pengajuan ganti shift ke {0} menunggu persetujuan", [shiftHariIni.data.pengajuan_shift]) }}
			</div>
		</div>

		<template v-if="settings.data?.allow_employee_checkin_from_mobile_app">
			<div class="font-medium text-sm text-gray-500 mt-1.5" v-if="lastLog">
				<span>{{ __("Last {0} was at {1}", [__(lastLogType), formatTimestamp(lastLog.time)]) }}</span>
				<span v-if="lastLog.offline" class="text-orange-600"> ({{ __("belum terkirim") }})</span>
				<span v-if="lastLogOtomatis"> ({{ __("otomatis, lupa check-out") }})</span>
				<span class="whitespace-pre"> &middot; </span>
				<router-link :to="{ name: 'EmployeeCheckinListView' }" v-slot="{ navigate }">
					<span @click="navigate" class="underline">{{ __("View List") }}</span>
				</router-link>
			</div>
			<Button
				class="mt-4 mb-1 drop-shadow-sm py-5 text-base"
				id="open-checkin-modal"
				@click="handleEmployeeCheckin"
			>
				<template #prefix>
					<FeatherIcon
						:name="nextAction.action === 'IN' ? 'arrow-right-circle' : 'arrow-left-circle'"
						class="w-4"
					/>
				</template>
				{{ nextAction.label }}
			</Button>
		</template>

		<div v-else class="font-medium text-sm text-gray-500 mt-1.5">
			{{ dayjs().format("ddd, D MMMM, YYYY") }}
		</div>
	</div>

	<ion-modal
		v-if="settings.data?.allow_employee_checkin_from_mobile_app"
		ref="modal"
		trigger="open-checkin-modal"
		:initial-breakpoint="1"
		:breakpoints="[0, 1]"
		@didDismiss="stopCamera"
	>
		<div class="h-120 w-full flex flex-col items-center justify-center gap-5 p-4 mb-5">
			<div class="flex flex-col gap-1.5 mt-2 items-center justify-center">
				<div class="font-bold text-xl">
					{{ dayjs(checkinTimestamp).format("hh:mm:ss a") }}
				</div>
				<div class="font-medium text-gray-500 text-sm">
					{{ dayjs().format("D MMM, YYYY") }}
				</div>
			</div>

			<template v-if="geolocationRequired">
				<div class="flex flex-col items-center gap-1 text-center">
					<span v-if="locationStatus" class="font-medium text-gray-500 text-sm">
						{{ locationStatus }}
					</span>
					<span v-if="locationHelp" class="text-xs text-gray-500">{{ locationHelp }}</span>
					<button
						v-if="locationState === 'error'"
						@click="fetchLocation"
						class="mt-1 px-4 py-1.5 rounded-lg bg-gray-100 text-gray-700 text-sm font-medium"
					>
						🔄 {{ __("Coba Lagi") }}
					</button>
				</div>
				<div
					v-if="locationState === 'ready'"
					class="rounded border-4 translate-z-0 block overflow-hidden w-full h-170"
				>
					<iframe
						width="100%"
						height="170"
						frameborder="0"
						scrolling="no"
						marginheight="0"
						marginwidth="0"
						style="border: 0"
						:src="`https://maps.google.com/maps?q=${latitude},${longitude}&hl=en&z=15&amp;output=embed`"
					>
					</iframe>
				</div>
			</template>

			<!-- SELFIE -->
			<div class="w-full flex flex-col items-center gap-2">
				<img
					v-if="photoPreview"
					:src="photoPreview"
					class="w-full max-w-xs rounded-lg border"
					style="max-height: 200px; object-fit: cover"
				/>
				<!-- X-Sha: default kamera di aplikasi; kamera bawaan HP hanya opsi bila bermasalah -->
				<video
					v-show="cameraActive && !photoPreview"
					ref="videoRef"
					autoplay
					playsinline
					muted
					class="w-full max-w-xs rounded-lg border"
					style="max-height: 200px; object-fit: cover; transform: scaleX(-1)"
				></video>
				<input
					ref="inputFotoRef"
					type="file"
					accept="image/*"
					capture="user"
					style="display: none"
					@change="onFotoDipilih"
				/>
				<div class="flex gap-2 w-full">
					<button
						v-if="!cameraActive && !photoPreview"
						@click="openCamera"
						:disabled="membukaKamera || memprosesFoto"
						class="w-full py-2 rounded-lg bg-gray-100 text-gray-700 text-sm font-medium disabled:opacity-60"
					>
						{{ memprosesFoto ? __("Memproses foto…") : membukaKamera ? __("Membuka kamera…") : __("Buka Kamera") }}
					</button>
					<button
						v-if="cameraActive && !photoPreview"
						@click="capturePhoto"
						class="w-full py-2 rounded-lg bg-blue-500 text-white text-sm font-medium"
					>
						{{ __("Ambil Foto") }}
					</button>
					<button
						v-if="photoPreview"
						@click="retakePhoto"
						:disabled="membukaKamera || memprosesFoto"
						class="w-full py-2 rounded-lg bg-gray-100 text-gray-700 text-sm font-medium disabled:opacity-60"
					>
						{{ __("Ambil Ulang") }}
					</button>
				</div>
				<button
					v-if="!photoData"
					@click="pakaiKameraHP"
					:disabled="memprosesFoto"
					class="text-xs text-blue-600 underline"
				>
					{{ __("Gunakan aplikasi kamera HP") }}
				</button>

				<span v-if="photoStatus" class="text-xs text-gray-500 text-center">{{ photoStatus }}</span>
			</div>

			<Button
				:loading="mengirim"
				:disabled="!canConfirm"
				variant="solid"
				class="w-full py-5 text-sm disabled:bg-gray-700"
				@click="submitLog(nextAction.action)"
			>
				{{ __("Confirm {0}", [nextAction.label]) }}
			</Button>
			<span v-if="confirmHint" class="text-xs text-gray-500 -mt-3">{{ confirmHint }}</span>
		</div>
	</ion-modal>
</template>

<script setup>
import { createResource, createListResource, toast, FeatherIcon, call } from "frappe-ui"
import { antrean, itemMenunggu, kirimAtauSimpan, saatTerkirim } from "@/offline/antrean"
import { computed, inject, ref, onMounted, onBeforeUnmount } from "vue"
import { IonModal, modalController, alertController } from "@ionic/vue"
import { formatTimestamp } from "@/utils/formatters"
import { buatSelfie } from "@/composables/kameraHP"

const DOCTYPE = "Employee Checkin"

const socket = inject("$socket")
const employee = inject("$employee")
const dayjs = inject("$dayjs")
const __ = inject("$translate")

// X-Sha: selfie lewat kamera di aplikasi; kamera bawaan HP sebagai opsi (composables/kameraHP.js).
// A07/A09: foto tidak di-upload saat diambil. Foto disimpan di memori dan dikirim
// bersama check-in saat Confirm, lalu server menyimpannya sebagai file private.
// A08: foto gelap / kamera tertutup ditolak.
const {
	videoRef,
	inputFotoRef,
	cameraActive,
	membukaKamera,
	memprosesFoto,
	photoPreview,
	photoData,
	photoStatus,
	openCamera,
	capturePhoto,
	retakePhoto,
	stopCamera,
	pakaiKameraHP,
	onFotoDipilih,
	resetFoto,
} = buatSelfie(__)
const checkinTimestamp = ref(null)
const latitude = ref(0)
const longitude = ref(0)
const locationStatus = ref("")
const locationHelp = ref("")
const locationState = ref("idle") // idle | locating | ready | error


const settings = createResource({
	url: "hrms.api.get_hr_settings",
	auto: true,
	cache: "hrms:hr_settings", // mode offline: panel check-in tetap tampil saat server down
})

const geolocationRequired = computed(() => Boolean(settings.data?.allow_geolocation_tracking))

// X-Sha: jadwal shift hari ini (hrms.xsha.checkin.shift_hari_ini)
const shiftHariIni = createResource({
	url: "hrms.xsha.checkin.shift_hari_ini",
	auto: true,
	cache: ["hrms:shift_hari_ini", employee.data.name],
})

const infoShift = computed(() => {
	const d = shiftHariIni.data
	// cache dari hari sebelumnya (mode offline) tidak ditampilkan
	if (!d?.tanggal || d.tanggal !== dayjs().format("YYYY-MM-DD")) return null
	if (d.cuti) return { teks: __("Hari ini cuti ({0})", [d.cuti]), warna: "text-gray-600" }
	// Teks mengikuti absen otomatis: di tanggal libur holiday list (hari_libur) tidak check-in
	// TIDAK ditandai Absent; kalau check-in & check-out lengkap tetap tercatat hadir.
	if (!d.shifts?.length) {
		if (d.hari_libur) return { teks: __("Hari ini LIBUR ({0})", [d.hari_libur]), warna: "text-gray-600" }
		return { teks: __("Belum ada jadwal shift hari ini, hubungi leader"), warna: "text-red-600" }
	}
	const kerja = d.shifts.filter((s) => !s.libur)
	if (!kerja.length) {
		const ket = d.shifts.find((s) => s.hari_libur)?.hari_libur || d.hari_libur
		return { teks: ket ? __("Hari ini LIBUR ({0})", [ket]) : __("Hari ini LIBUR"), warna: "text-gray-600" }
	}
	const wajib = kerja.filter((s) => !s.hari_libur)
	if (!wajib.length) {
		const teks = kerja.map((s) => `${s.label} ${s.jam}`).join("; ")
		return { teks: __("Hari ini LIBUR ({0}) · terjadwal {1}", [kerja[0].hari_libur, teks]), warna: "text-orange-600" }
	}
	const teks = wajib
		.map((s) => `${s.label} ${s.jam}`)
		.join("; ")
	return { teks: __("Shift hari ini: {0}", [teks]), warna: "text-gray-700" }
})

const checkins = createListResource({
	doctype: DOCTYPE,
	fields: ["name", "employee", "employee_name", "log_type", "time", "device_id", "shift_end", "shift_actual_end"],
	filters: { employee: employee.data.name },
	orderBy: "time desc",
	cache: ["hrms:checkins", employee.data.name],
})
checkins.reload()

// check-in yang masih di antrean offline (belum sampai server)
const lastOfflineLog = computed(() => {
	const items = antrean.items.filter((i) => i.jenis === "checkin" && i.status === "menunggu")
	const item = items[items.length - 1]
	if (!item) return null
	return {
		log_type: item.params.log_type,
		time: dayjs(item.waktu_ms).format("YYYY-MM-DD HH:mm:ss"),
		offline: true,
	}
})

const lastLog = computed(() => {
	const server = checkins.list.loading && !checkins.data ? null : checkins.data?.[0]
	const offline = lastOfflineLog.value
	if (offline && (!server || dayjs(offline.time).isAfter(dayjs(server.time)))) return offline
	return server || {}
})

const lastLogType = computed(() => {
	return lastLog?.value?.log_type === "IN" ? "check-in" : "check-out"
})

// A15: check-in yang tidak ditutup (lupa check-out) tidak boleh membuat tombol esok hari
// tetap "Check Out". Check-in ber-shift ditutup oleh check-out otomatis server
// (hrms.xsha.auto_checkout) begitu jendela shift habis, jadi selama log terakhir masih IN
// tombol tetap "Check Out". shift_actual_end di log bisa basi (disimpan saat check-in;
// jendela Shift Type bisa diubah sesudahnya), maka dipakai batas aman BATAS_AMAN_JAM
// setelahnya, kalau-kalau check-out otomatis belum/gagal jalan.
// Log tanpa shift: hanya jika dari hari ini.
const BATAS_AMAN_JAM = 3
const AUTO_CHECKOUT = "AUTO CHECKOUT"
// Karyawan "Exclude from Auto Checkout": tidak ada jendela check-out, tombol tetap Check Out
// sampai sekian jam setelah jam pulang jadwal (sama dengan BATAS_TANPA_AUTO di
// hrms/xsha/auto_checkout.py, yang memasangkan check-out telat ke shift-nya).
const BATAS_TANPA_AUTO_JAM = 10

function isOpenCheckin(log) {
	if (log?.log_type !== "IN") return false
	if (log.offline) return dayjs(log.time).isAfter(dayjs().subtract(16, "hour"))
	if (employee.data?.tanpa_auto_checkout && log.shift_end) {
		return dayjs().isBefore(dayjs(log.shift_end).add(BATAS_TANPA_AUTO_JAM, "hour"))
	}
	if (log.shift_actual_end) return dayjs().isBefore(dayjs(log.shift_actual_end).add(BATAS_AMAN_JAM, "hour"))
	return dayjs(log.time).isSame(dayjs(), "day")
}

const lastLogOtomatis = computed(() => lastLog.value?.device_id === AUTO_CHECKOUT)

const nextAction = computed(() => {
	return isOpenCheckin(lastLog.value)
		? { action: "OUT", label: __("Check Out") }
		: { action: "IN", label: __("Check In") }
})

const canConfirm = computed(() => {
	if (!photoData.value) return false
	if (geolocationRequired.value && locationState.value !== "ready") return false
	return true
})

const confirmHint = computed(() => {
	if (!photoData.value) return __("Ambil selfie terlebih dahulu")
	if (geolocationRequired.value && locationState.value !== "ready") return __("Menunggu lokasi terbaca")
	return ""
})

// A18: lokasi dengan akurasi tinggi, timeout, tombol Coba Lagi, dan panduan izin.
function handleLocationSuccess(position) {
	latitude.value = position.coords.latitude
	longitude.value = position.coords.longitude
	locationState.value = "ready"
	locationHelp.value = ""
	locationStatus.value = [
		__("Latitude: {0}°", [Number(latitude.value).toFixed(5)]),
		__("Longitude: {0}°", [Number(longitude.value).toFixed(5)]),
		__("Akurasi ±{0} m", [Math.round(position.coords.accuracy || 0)]),
	].join(", ")
}

function handleLocationError(error) {
	locationState.value = "error"
	const messages = {
		1: [
			__("Izin lokasi ditolak."),
			__("Buka pengaturan browser/HP, izinkan Lokasi untuk situs ini, lalu tekan Coba Lagi."),
		],
		2: [__("Lokasi tidak tersedia."), __("Pastikan GPS menyala dan coba di area terbuka.")],
		3: [__("Lokasi terlalu lama dibaca."), __("Pastikan GPS menyala, lalu tekan Coba Lagi.")],
	}
	const [status, help] = messages[error?.code] || [__("Lokasi gagal dibaca."), ""]
	locationStatus.value = status
	locationHelp.value = help
}

const fetchLocation = () => {
	if (!navigator.geolocation) {
		locationState.value = "error"
		locationStatus.value = __("Geolocation is not supported by your current browser")
		locationHelp.value = ""
		return
	}
	locationState.value = "locating"
	locationStatus.value = __("Locating...")
	locationHelp.value = ""
	navigator.geolocation.getCurrentPosition(handleLocationSuccess, handleLocationError, {
		enableHighAccuracy: true,
		timeout: 20000,
		maximumAge: 0,
	})
}

const handleEmployeeCheckin = () => {
	checkinTimestamp.value = dayjs().format("YYYY-MM-DD HH:mm:ss")
	resetFoto()
	locationState.value = "idle"
	if (geolocationRequired.value) fetchLocation()
}

const mengirim = ref(false)

function toastSukses(actionLabel, data, pjkDisetujui = 0) {
	// A10: log di luar shift tidak akan menjadi Attendance, beri tahu karyawan
	if (data?.offshift) {
		toast({
			title: __("Tercatat di luar shift"),
			text: __(
				"{0} tersimpan, tetapi tidak ada shift yang cocok dengan jam ini sehingga tidak dihitung sebagai kehadiran. Hubungi HR jika ini keliru.",
				[actionLabel]
			),
			icon: "alert-triangle",
			position: "bottom-center",
			iconClasses: "text-yellow-500",
			timeout: 8,
		})
		return
	}
	if (pjkDisetujui && !data?.pjk_jam) {
		toast({
			title: __("Success"),
			text: __(
				"{0} berhasil, tapi PJK tidak dipakai karena waktunya sudah berubah. Hubungi atasan/HRD bila perlu.",
				[actionLabel]
			),
			icon: "alert-triangle",
			position: "bottom-center",
			iconClasses: "text-yellow-500",
			timeout: 8,
		})
		return
	}
	toast({
		title: __("Success"),
		text: data?.perdin_jam
			? data.pjk_jam > data.perdin_jam
				? __("{0} berhasil. Saldo Perdin terpakai {1} jam dan PJK {2} jam.", [actionLabel, jamPjk(data.perdin_jam), jamPjk(data.pjk_jam - data.perdin_jam)])
				: __("{0} berhasil. Saldo Perdin terpakai {1} jam.", [actionLabel, jamPjk(data.perdin_jam)])
			: data?.pjk_jam
			? __("{0} berhasil. Saldo PJK terpakai {1} jam.", [actionLabel, jamPjk(data.pjk_jam)])
			: __("{0} successful!", [actionLabel]),
		icon: "check-circle",
		position: "bottom-center",
		iconClasses: "text-green-500",
	})
}

// X-Sha PJK: tawaran pakai saldo PJK saat datang terlambat / pulang lebih awal.
// Hanya saat online; gagal/lambat dicek = absen biasa tanpa pop-up.
async function tawaranPjk(logType) {
	if (!navigator.onLine || itemMenunggu().length) return null
	try {
		const tawaran = await Promise.race([
			call("hrms.xsha.pjk.cek_pjk", { log_type: logType }),
			new Promise((resolve) => setTimeout(() => resolve(null), 5000)),
		])
		return tawaran?.jam ? tawaran : null
	} catch (e) {
		return null
	}
}

const jamPjk = (v) => String(Math.round(Number(v || 0) * 10) / 10).replace(".", ",")

async function tanyaPjk(t) {
	const telat = t.log_type === "IN"
	const baris = [
		telat
			? __("Kamu terlambat {0}.", [t.label_menit])
			: __("Kamu pulang {0} lebih awal.", [t.label_menit]),
	]
	// X-Sha perdin: saldo perdin (bisa hangus) dihabiskan dulu, sisanya dari PJK
	const jamPerdin = Number(t.perdin_jam || 0)
	if (jamPerdin > 0) {
		const sumber =
			jamPerdin >= t.jam
				? __("saldo Perdin {0} jam", [jamPjk(t.jam)])
				: __("saldo Perdin {0} jam + PJK {1} jam", [jamPjk(jamPerdin), jamPjk(t.pjk_jam_saldo)])
		baris.push(
			telat
				? __("Apakah kamu akan menggunakan {0} untuk keterlambatan ini?", [sumber])
				: __("Apakah kamu akan menggunakan {0} untuk pulang lebih awal?", [sumber]),
			__("Saldo Perdin: {0} jam, Saldo PJK: {1} jam", [jamPjk(t.saldo_perdin), jamPjk(t.saldo)])
		)
	} else {
		baris.push(
			telat
				? __("Apakah kamu akan menggunakan saldo PJK {0} jam untuk keterlambatan ini?", [t.jam])
				: __("Apakah kamu akan menggunakan saldo PJK {0} jam untuk pulang lebih awal?", [t.jam]),
			__("Saldo PJK: {0} jam", [jamPjk(t.saldo)])
		)
	}
	if (t.tetap_menit) {
		baris.push(
			telat
				? __("Kamu tetap tercatat terlambat {0}.", [t.label_tetap])
				: __("Kamu tetap tercatat pulang lebih awal {0}.", [t.label_tetap])
		)
	}
	const alert = await alertController.create({
		header: __("Konfirmasi PJK"),
		message: baris.join("\n"),
		cssClass: "xsha-alert-pjk",
		backdropDismiss: false,
		buttons: [
			{ text: __("Tidak"), role: "tidak" },
			{ text: jamPerdin > 0 ? __("Ya, pakai saldo") : __("Ya, pakai PJK"), role: "ya" },
		],
	})
	await alert.present()
	const { role } = await alert.onDidDismiss()
	return role === "ya"
}

const submitLog = async (logType) => {
	const actionLabel = logType === "IN" ? __("Check-in") : __("Check-out")
	mengirim.value = true
	let hasil
	let pjkDisetujui = 0
	try {
		const tawaran = await tawaranPjk(logType)
		const ambilPjk = tawaran ? await tanyaPjk(tawaran) : false
		pjkDisetujui = ambilPjk ? tawaran.jam : 0
		hasil = await kirimAtauSimpan("checkin", "hrms.xsha.checkin.create_checkin", {
			log_type: logType,
			latitude: latitude.value,
			longitude: longitude.value,
			photo: photoData.value,
			// jumlah jam yang disetujui; server hanya memotong saldo bila hitungannya sama
			...(ambilPjk ? { ambil_pjk: tawaran.jam } : {}),
		})
	} catch (error) {
		hasil = { pesan: error?.message }
	} finally {
		mengirim.value = false
	}

	if (hasil.ok || hasil.tersimpan) {
		stopCamera()
		modalController.dismiss()
	}
	if (hasil.ok) {
		checkins.reload()
		toastSukses(actionLabel, hasil.data, pjkDisetujui)
		return
	}
	if (hasil.tersimpan) {
		// mode offline: tersimpan di HP, dikirim otomatis saat server hidup lagi
		toast({
			title: __("Tersimpan di HP"),
			text: __(
				"Server sedang tidak bisa dihubungi. {0} jam {1} sudah tersimpan dan akan dikirim otomatis saat server kembali normal. Buka aplikasi lagi nanti supaya terkirim.",
				[actionLabel, dayjs(hasil.waktu_ms).format("HH:mm")]
			),
			icon: "clock",
			position: "bottom-center",
			iconClasses: "text-orange-500",
			timeout: 10,
		})
		return
	}
	toast({
		title: __("Error"),
		text: __("{0} failed!", [actionLabel]) + (hasil.pesan ? `: ${hasil.pesan}` : ""),
		icon: "alert-circle",
		position: "bottom-center",
		iconClasses: "text-red-500",
		timeout: 8,
	})
}

const hentikanPendengarAntrean = saatTerkirim((item) => {
	if (item.jenis === "checkin") checkins.reload()
})

onMounted(() => {
	socket.emit("doctype_subscribe", DOCTYPE)
	socket.on("list_update", (data) => {
		if (data.doctype == DOCTYPE) checkins.reload()
	})
})

onBeforeUnmount(() => {
	stopCamera()
	hentikanPendengarAntrean()
	socket.emit("doctype_unsubscribe", DOCTYPE)
	socket.off("list_update")
})
</script>

<style>
/* X-Sha PJK: pesan konfirmasi PJK per baris */
.xsha-alert-pjk .alert-message {
	white-space: pre-line;
}
</style>
