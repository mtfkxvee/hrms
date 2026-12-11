<template>
	<ion-page>
		<ion-content :fullscreen="true">
			<FormView
				v-if="formFields.data"
				doctype="Perjalanan Dinas"
				v-model="pengajuan"
				:fields="formFields.data"
				@validateForm="validateForm"
			/>
		</ion-content>
	</ion-page>
</template>

<script setup>
import { IonPage, IonContent } from "@ionic/vue"
import { createResource } from "frappe-ui"
import { ref, inject, watch } from "vue"

import FormView from "@/components/FormView.vue"
import { reloadPerdin } from "@/data/perdin"

const employee = inject("$employee")
const __ = inject("$translate")
const dayjs = inject("$dayjs")

// Karyawan hanya mengisi rencana. Status, persetujuan, realisasi dan saldo diisi sistem.
const FIELD_PENGAJUAN = ["tujuan", "keperluan", "rencana_berangkat", "perkiraan_pulang", "catatan"]

const pengajuan = ref({})

const formFields = createResource({
	url: "hrms.api.get_doctype_fields",
	params: { doctype: "Perjalanan Dinas" },
	auto: true,
	transform(data) {
		const fields = data.filter((field) => FIELD_PENGAJUAN.includes(field.fieldname))
		const pulang = fields.find((f) => f.fieldname === "perkiraan_pulang")
		if (pulang) {
			pulang.xsha_info = __(
				"Perkiraan saja. Saldo perdin dihitung dari jam nyata Mulai dan Selesai Perdin (dikurangi 9 jam kerja tiap 24 jam)."
			)
		}
		const catatan = fields.find((f) => f.fieldname === "catatan")
		if (catatan) catatan.xsha_info = __("Misal: perkiraan pulang bisa mundur, berangkat bersama siapa, dll.")
		return fields
	},
})

watch(
	() => [pengajuan.value.rencana_berangkat, pengajuan.value.perkiraan_pulang],
	([berangkat, pulang]) => {
		const fBerangkat = formFields.data?.find((f) => f.fieldname === "rencana_berangkat")
		const fPulang = formFields.data?.find((f) => f.fieldname === "perkiraan_pulang")
		if (fBerangkat) {
			fBerangkat.error_message =
				berangkat && dayjs(berangkat).isBefore(dayjs(), "day") ? __("Tanggal berangkat sudah lewat") : ""
		}
		if (fPulang) {
			fPulang.error_message =
				berangkat && pulang && !dayjs(pulang).isAfter(dayjs(berangkat))
					? __("Perkiraan pulang harus setelah rencana berangkat")
					: ""
		}
	}
)

function validateForm() {
	pengajuan.value.employee = employee.data.name
	setTimeout(reloadPerdin, 1500)
}
</script>
