<template>
	<div class="bg-white w-full flex flex-col" :class="props.inModal ? 'max-h-[calc(100vh-5rem)]' : ''">
		<div
			v-if="props.inModal"
			class="w-full flex flex-row gap-2 pt-8 pb-5 border-b justify-center items-center sticky top-0 z-[100] bg-white"
		>
			<span class="text-gray-900 font-bold text-lg text-center">{{ __("Perjalanan Dinas") }}</span>
			<FeatherIcon name="external-link" class="h-4 w-4 text-gray-500 cursor-pointer" @click="bukaHalaman" />
		</div>

		<div v-if="!doc.data" class="p-6 text-center text-sm text-gray-500">{{ __("Loading...") }}</div>

		<div v-else class="w-full p-4 overflow-auto flex flex-col gap-4">
			<div class="flex flex-row items-center justify-between">
				<div class="text-gray-600 text-base">{{ __("Status") }}</div>
				<Badge variant="outline" :theme="STATUS_WARNA[d.status] || 'gray'" :label="__(d.status)" size="md" />
			</div>
			<div v-for="row in rows" :key="row.label" :class="row.panjang ? 'flex flex-col gap-1' : 'flex flex-row justify-between gap-3'">
				<div class="text-gray-600 text-base">{{ row.label }}</div>
				<div class="text-gray-900 text-base" :class="row.panjang ? '' : 'text-right'">{{ row.value }}</div>
			</div>

			<div v-if="d.status === 'Rejected' && d.alasan_penolakan" class="rounded bg-red-50 text-red-800 text-sm p-3">
				{{ __("Rejected: {0}", [d.alasan_penolakan]) }}
			</div>
			<div v-if="d.status === 'Completed' && d.jam_saldo" class="rounded bg-green-50 text-green-800 text-sm p-3">
				{{ __("Saldo perdin +{0} jam, berlaku sampai {1}. Bisa dipakai untuk telat/pulang cepat atau Pending Off.", [d.jam_saldo, formatTgl(d.berlaku_sampai)]) }}
			</div>

			<!-- HRD: karyawan lupa menekan Mulai/Selesai Perdin -->
			<div v-if="info.data?.bisa_selesai_manual && !modeTolak" class="flex flex-col gap-2 border-t pt-4">
				<label class="text-sm text-gray-600">
					{{ d.status === "Approved"
						? __("Karyawan tidak mencatat perdin di aplikasi. Isi jam mulai dan selesai yang sebenarnya:")
						: __("Karyawan belum menekan Selesai Perdin. Isi jam selesai yang sebenarnya:") }}
				</label>
				<div v-if="d.status === 'Approved'" class="flex flex-col gap-1">
					<span class="text-xs text-gray-500">{{ __("Start") }}</span>
					<input type="datetime-local" v-model="mulaiManual" class="w-full rounded border-gray-300 text-base" />
				</div>
				<div class="flex flex-col gap-1">
					<span class="text-xs text-gray-500">{{ __("End") }}</span>
					<input type="datetime-local" v-model="selesaiManual" class="w-full rounded border-gray-300 text-base" />
				</div>
			</div>

			<div v-if="modeTolak" class="flex flex-col gap-2 border-t pt-4">
				<label class="text-sm text-gray-600">{{ __("Rejection Reason") }}</label>
				<textarea v-model="alasanTolak" rows="3" class="w-full rounded border-gray-300 text-base"></textarea>
			</div>
		</div>

		<div v-if="doc.data && adaAksi" class="flex flex-col w-full gap-3 sticky bottom-0 border-t z-[100] p-4 bg-white">
			<template v-if="modeTolak">
				<div class="flex flex-row gap-3">
					<Button class="w-full py-5" variant="subtle" @click="modeTolak = false">{{ __("Back") }}</Button>
					<Button class="w-full py-5" variant="solid" theme="red" :loading="aksiLoading" @click="kirim('tolak', { alasan: alasanTolak })">
						{{ __("Reject") }}
					</Button>
				</div>
			</template>
			<template v-else>
				<div v-if="info.data?.bisa_tolak || info.data?.bisa_setujui" class="flex flex-row gap-3">
					<Button v-if="info.data?.bisa_tolak" class="w-full py-5" variant="subtle" theme="red" @click="modeTolak = true">
						<template #prefix><FeatherIcon name="x" class="w-4" /></template>
						{{ __("Reject") }}
					</Button>
					<Button v-if="info.data?.bisa_setujui" class="w-full py-5" variant="solid" theme="green" :loading="aksiLoading" @click="kirim('setujui', {})">
						<template #prefix><FeatherIcon name="check" class="w-4" /></template>
						{{ __("Approve") }}
					</Button>
				</div>
				<Button v-if="info.data?.bisa_selesai_manual" class="w-full py-5" variant="solid" :loading="aksiLoading" @click="selesaikanManual">
					{{ __("Simpan Jam Perdin") }}
				</Button>
				<Button v-if="info.data?.bisa_batalkan" class="w-full py-5" variant="subtle" theme="red" :loading="aksiLoading" @click="batalkan">
					{{ yakinBatal ? __("Tap again to cancel") : __("Cancel Request") }}
				</Button>
			</template>
		</div>
	</div>
</template>

<script setup>
import { computed, inject, ref, watch } from "vue"
import { useRouter } from "vue-router"
import { modalController } from "@ionic/vue"
import { Badge, Button, FeatherIcon, createResource, toast } from "frappe-ui"

import { PERDIN_DOCTYPE, STATUS_WARNA, formatWaktu, reloadPerdin } from "@/data/perdin"

const __ = inject("$translate")
const dayjs = inject("$dayjs")
const router = useRouter()

const props = defineProps({
	name: { type: String, required: true },
	inModal: { type: Boolean, default: false },
})

const API = "hrms.xsha.perdin."
const modeTolak = ref(false)
const alasanTolak = ref("")
const yakinBatal = ref(false)
const mulaiManual = ref("")
const selesaiManual = ref("")
const aksiLoading = ref(false)

const doc = createResource({
	url: "frappe.client.get",
	params: { doctype: PERDIN_DOCTYPE, name: props.name },
	auto: true,
})
const info = createResource({
	url: API + "get_info_aksi",
	params: { name: props.name },
	auto: true,
})

const d = computed(() => doc.data || {})
const formatTgl = (v) => (v ? dayjs(v).format("D MMM YYYY") : "")
const keInput = (v) => (v ? dayjs(v).format("YYYY-MM-DDTHH:mm") : "")

// Isi awal jam manual: jam nyata yang sudah ada, atau jam rencana.
watch(
	() => doc.data,
	(v) => {
		if (!v) return
		if (!mulaiManual.value) mulaiManual.value = keInput(v.mulai_perdin || v.rencana_berangkat)
		if (!selesaiManual.value) selesaiManual.value = keInput(v.perkiraan_pulang)
	}
)

const rows = computed(() => {
	const r = []
	const add = (label, value, panjang = false) => value && r.push({ label, value, panjang })
	add(__("Employee"), d.value.employee_name)
	add(__("Tujuan"), d.value.tujuan)
	add(__("Keperluan"), d.value.keperluan, true)
	add(__("Rencana Berangkat"), formatWaktu(d.value.rencana_berangkat))
	add(__("Perkiraan Pulang"), formatWaktu(d.value.perkiraan_pulang))
	add(__("Catatan"), d.value.catatan, true)
	add(__("Disetujui HRD"), d.value.disetujui_hrd_oleh && `${d.value.disetujui_hrd_oleh} (${formatWaktu(d.value.disetujui_hrd_pada)})`)
	add(__("Mulai Perdin"), formatWaktu(d.value.mulai_perdin))
	add(__("Selesai Perdin"), formatWaktu(d.value.selesai_perdin) + (d.value.selesai_diisi_manual ? ` (${__("diisi HRD")})` : ""))
	if (d.value.status === "Completed") {
		add(__("Jam Perdin"), __("{0} jam ({1} menit nyata)", [d.value.jam_perdin || 0, d.value.menit_realisasi || 0]))
		add(__("Potongan Jam Kerja"), __("{0} jam", [d.value.jam_potongan || 0]))
		add(__("Saldo Perdin"), __("{0} jam", [d.value.jam_saldo || 0]))
		add(__("Tanggal Absensi Perdin"), d.value.tanggal_absensi, true)
	}
	return r
})

const adaAksi = computed(
	() => info.data && (info.data.bisa_setujui || info.data.bisa_tolak || info.data.bisa_batalkan || info.data.bisa_selesai_manual)
)

const keServer = (v) => (v ? dayjs(v).format("YYYY-MM-DD HH:mm:ss") : "")

function kirim(method, args) {
	if (method === "tolak" && !alasanTolak.value.trim()) {
		toast({ title: __("Error"), text: __("Please enter a rejection reason."), icon: "alert-circle", position: "bottom-center", iconClasses: "text-red-500" })
		return
	}
	aksiLoading.value = true
	createResource({ url: API + method }).submit(
		{ name: props.name, ...args },
		{
			onSuccess() {
				aksiLoading.value = false
				toast({ title: __("Success"), text: __("Perjalanan Dinas berhasil diperbarui!"), icon: "check-circle", position: "bottom-center", iconClasses: "text-green-500" })
				modeTolak.value = false
				yakinBatal.value = false
				doc.reload()
				info.reload()
				reloadPerdin()
			},
			onError(error) {
				aksiLoading.value = false
				const pesan = error?.messages?.length ? error.messages.join(" ") : error?.message
				toast({ title: __("Error"), text: pesan || __("Action failed!"), icon: "alert-circle", position: "bottom-center", iconClasses: "text-red-500", timeout: 8 })
			},
		}
	)
}

function selesaikanManual() {
	const args = { selesai: keServer(selesaiManual.value) }
	if (d.value.status === "Approved") args.mulai = keServer(mulaiManual.value)
	kirim("selesaikan_manual", args)
}

function batalkan() {
	if (!yakinBatal.value) {
		yakinBatal.value = true
		return
	}
	kirim("batalkan", {})
}

function bukaHalaman() {
	modalController.dismiss()
	router.push({ name: "PerjalananDinasDetailView", params: { id: props.name } })
}
</script>
