<template>
	<!-- X-Sha: muncul bila ada perdin disetujui yang bisa dimulai, atau perdin yang sedang berjalan -->
	<div v-if="perdin" class="flex flex-col bg-white rounded w-full py-5 px-4 gap-3">
		<div class="flex flex-row items-center gap-2">
			<PerdinIcon class="h-5 w-5 text-gray-700" />
			<h3 class="text-base font-bold text-gray-900">{{ __("Perjalanan Dinas") }}</h3>
		</div>
		<div class="text-sm text-gray-600">
			{{ perdin.tujuan }} &middot; {{ perdin.name }}
			<div class="mt-1 text-gray-500">{{ labelRentang(perdin) }}</div>
			<div v-if="sedang" class="mt-1 text-blue-700">
				{{ __("Dimulai {0}", [formatWaktu(perdin.mulai_perdin)]) }}
			</div>
			<div v-if="sedang" class="mt-1 text-xs text-gray-500">
				{{ __("Selama perdin, check-in harian tidak dipakai. Tekan Selesai Perdin saat sudah kembali.") }}
			</div>
			<div v-else class="mt-1 text-xs text-gray-500">
				{{ __("Pastikan sudah check-out kerja hari ini sebelum Mulai Perdin.") }}
			</div>
		</div>
		<Button variant="solid" class="py-5 text-base" @click="bukaModal">
			<template #prefix>
				<FeatherIcon :name="sedang ? 'stop-circle' : 'play-circle'" class="w-4" />
			</template>
			{{ sedang ? __("Selesai Perdin") : __("Mulai Perdin") }}
		</Button>
	</div>

	<ion-modal :is-open="modalTerbuka" :initial-breakpoint="1" :breakpoints="[0, 1]" @didDismiss="tutupModal">
		<div class="w-full flex flex-col items-center justify-center gap-5 p-4 mb-5">
			<div class="flex flex-col gap-1.5 mt-2 items-center">
				<div class="font-bold text-xl">{{ sedang ? __("Selesai Perdin") : __("Mulai Perdin") }}</div>
				<div class="font-medium text-gray-500 text-sm">{{ dayjs().format("D MMM, YYYY hh:mm a") }}</div>
			</div>

			<div class="flex flex-col items-center gap-1 text-center">
				<span v-if="s.locationStatus.value" class="font-medium text-gray-500 text-sm">{{ s.locationStatus.value }}</span>
				<span v-if="s.locationHelp.value" class="text-xs text-gray-500">{{ s.locationHelp.value }}</span>
				<button
					v-if="s.locationState.value === 'error'"
					@click="s.fetchLocation"
					class="mt-1 px-4 py-1.5 rounded-lg bg-gray-100 text-gray-700 text-sm font-medium"
				>
					🔄 {{ __("Coba Lagi") }}
				</button>
			</div>

			<div class="w-full flex flex-col items-center gap-2">
				<img
					v-if="s.photoPreview.value"
					:src="s.photoPreview.value"
					class="w-full max-w-xs rounded-lg border"
					style="max-height: 200px; object-fit: cover"
				/>
				<!-- X-Sha: default kamera di aplikasi; kamera bawaan HP hanya opsi bila bermasalah -->
				<video
					v-show="s.cameraActive.value && !s.photoPreview.value"
					:ref="(el) => (s.videoRef.value = el)"
					autoplay
					playsinline
					muted
					class="w-full max-w-xs rounded-lg border"
					style="max-height: 200px; object-fit: cover; transform: scaleX(-1)"
				></video>
				<input
					:ref="(el) => (s.inputFotoRef.value = el)"
					type="file"
					accept="image/*"
					capture="user"
					style="display: none"
					@change="s.onFotoDipilih"
				/>
				<div class="flex gap-2 w-full">
					<button
						v-if="!s.cameraActive.value && !s.photoPreview.value"
						@click="s.openCamera"
						:disabled="s.membukaKamera.value || s.memprosesFoto.value"
						class="w-full py-2 rounded-lg bg-gray-100 text-gray-700 text-sm font-medium disabled:opacity-60"
					>
						{{ s.memprosesFoto.value ? __("Memproses foto…") : s.membukaKamera.value ? __("Membuka kamera…") : __("Buka Kamera") }}
					</button>
					<button
						v-if="s.cameraActive.value && !s.photoPreview.value"
						@click="s.capturePhoto"
						class="w-full py-2 rounded-lg bg-blue-500 text-white text-sm font-medium"
					>
						{{ __("Ambil Foto") }}
					</button>
					<button
						v-if="s.photoPreview.value"
						@click="s.retakePhoto"
						:disabled="s.membukaKamera.value || s.memprosesFoto.value"
						class="w-full py-2 rounded-lg bg-gray-100 text-gray-700 text-sm font-medium disabled:opacity-60"
					>
						{{ __("Ambil Ulang") }}
					</button>
				</div>
				<button
					v-if="!s.photoData.value"
					@click="s.pakaiKameraHP"
					:disabled="s.memprosesFoto.value"
					class="text-xs text-blue-600 underline"
				>
					{{ __("Gunakan aplikasi kamera HP") }}
				</button>
				<span v-if="s.photoStatus.value" class="text-xs text-gray-500 text-center">{{ s.photoStatus.value }}</span>
			</div>

			<Button
				:loading="mengirim"
				:disabled="!s.siap.value"
				variant="solid"
				class="w-full py-5 text-sm disabled:bg-gray-700"
				@click="kirim"
			>
				{{ sedang ? __("Konfirmasi Selesai Perdin") : __("Konfirmasi Mulai Perdin") }}
			</Button>
			<span v-if="s.petunjuk.value" class="text-xs text-gray-500 -mt-3">{{ s.petunjuk.value }}</span>
		</div>
	</ion-modal>
</template>

<script setup>
import { computed, inject, ref, onBeforeUnmount } from "vue"
import { IonModal } from "@ionic/vue"
import { Button, FeatherIcon, createResource, toast } from "frappe-ui"

import PerdinIcon from "@/components/icons/PerdinIcon.vue"
import { formatWaktu, labelRentang, perdinAktif, reloadPerdin } from "@/data/perdin"
import { useSelfieLokasi } from "@/composables/selfieLokasi"

const __ = inject("$translate")
const dayjs = inject("$dayjs")

const s = useSelfieLokasi()
const modalTerbuka = ref(false)
const mengirim = ref(false)

// Perdin yang sedang berjalan diutamakan, lalu yang paling dekat jadwal berangkatnya.
const perdin = computed(() => {
	const rows = perdinAktif.data || []
	return rows.find((r) => r.status === "In Progress") || rows[0] || null
})
const sedang = computed(() => perdin.value?.status === "In Progress")

function bukaModal() {
	perdinAktif.reload()
	s.reset()
	modalTerbuka.value = true
	s.fetchLocation()
}

function tutupModal() {
	s.stopCamera()
	modalTerbuka.value = false
}

// Tanpa antrean offline: Mulai Perdin perlu cek check-out terakhir di server.
function kirim() {
	const selesai = sedang.value
	const label = selesai ? __("Selesai Perdin") : __("Mulai Perdin")
	mengirim.value = true
	createResource({ url: selesai ? "hrms.xsha.perdin.selesai_perdin" : "hrms.xsha.perdin.mulai_perdin" }).submit(
		{
			name: perdin.value.name,
			latitude: s.latitude.value,
			longitude: s.longitude.value,
			photo: s.photoData.value,
		},
		{
			onSuccess(data) {
				mengirim.value = false
				tutupModal()
				reloadPerdin()
				const teks =
					selesai && data?.status === "Completed"
						? __("{0} berhasil! {1} jam perdin, saldo perdin +{2} jam.", [label, data.jam_perdin || 0, data.jam_saldo || 0])
						: __("{0} berhasil!", [label])
				toast({ title: __("Success"), text: teks, icon: "check-circle", position: "bottom-center", iconClasses: "text-green-500", timeout: 8 })
			},
			onError(error) {
				mengirim.value = false
				const pesan = error?.messages?.length ? error.messages.join(" ") : error?.message
				toast({ title: __("Error"), text: pesan || __("{0} gagal!", [label]), icon: "alert-circle", position: "bottom-center", iconClasses: "text-red-500", timeout: 8 })
			},
		}
	)
}

onBeforeUnmount(() => s.stopCamera())
</script>
