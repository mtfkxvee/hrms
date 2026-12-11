<template>
	<ion-page>
		<ion-content :fullscreen="true">
			<FormView
				v-if="formFields.data"
				doctype="Leave Application"
				v-model="leaveApplication"
				:isSubmittable="true"
				:fields="formFields.data"
				:id="props.id"
				:showAttachmentView="true"
				@validateForm="validateForm"
			/>
		</ion-content>
	</ion-page>
</template>

<script setup>
import { IonPage, IonContent } from "@ionic/vue"
import { createResource } from "frappe-ui"
import { ref, watch, inject } from "vue"

import FormView from "@/components/FormView.vue"
import { isUnlimitedLeaveType } from "@/data/leaves"

const dayjs = inject("$dayjs")
const __ = inject("$translate")
const today = dayjs().format("YYYY-MM-DD")

const props = defineProps({
	id: {
		type: String,
		required: false,
	},
})

const sessionEmployee = inject("$employee")
const currEmployee = ref(sessionEmployee.data.name)

// reactive object to store form data
const leaveApplication = ref({})

// get form fields
const formFields = createResource({
	url: "hrms.api.get_doctype_fields",
	params: { doctype: "Leave Application" },
	transform(data) {
		let fields = getFilteredFields(data)

		return fields.map((field) => {
			if (field.fieldname === "half_day_date") field.hidden = true
			// X-SHA perdin: sumber saldo hanya untuk Pending Off (diatur cekPendingOff)
			if (PENDING_OFF_FIELDS.includes(field.fieldname)) field.hidden = true

			if (field.fieldname === "posting_date") field.default = today

			return field
		})
	},
	onSuccess(_data) {
		leaveApprovalDetails.reload()
		leaveTypes.reload()
	},
})
formFields.reload()

const leaveApprovalDetails = createResource({
	url: "hrms.api.get_leave_approval_details",
	params: { employee: currEmployee.value },
	onSuccess(data) {
		setLeaveApprovers(data)
	},
})

const leaveTypes = createResource({
	url: "hrms.api.get_leave_types",
	params: {
		employee: currEmployee.value,
		date: today,
	},
	onSuccess(data) {
		setLeaveTypes(data)
	},
})

// form scripts
watch(
	() => leaveApplication.value.employee,
	(employee_id) => {
		if (props.id && employee_id !== currEmployee.value) {
			// if employee is not the current user, set form as read only
			setFormReadOnly()
		}
		currEmployee.value = employee_id
		leaveTypes.fetch({ employee: currEmployee.value, date: today })
		leaveApprovalDetails.fetch({ employee: currEmployee.value })		
	}
)
watch(
	() => leaveApplication.value.leave_type,
	(leave_type) => {
		setLeaveBalance(leave_type)
		// X-SHA: saldo hanya ditampilkan untuk cuti berjatah (Cuti Tahunan),
		// bukan untuk SAKIT / CUTI ISTIMEWA yang jatahnya 365 (tanpa batas)
		const balanceField = formFields.data?.find((field) => field.fieldname === "leave_balance")
		if (balanceField) balanceField.hidden = isUnlimitedLeaveType(leave_type)
	}
)

watch(
	() => leaveApplication.value.half_day,
	(half_day) => setHalfDayDate(half_day)
)

// X-SHA: Pending Off = libur yang memotong saldo PJK 9 jam per hari (bukan jatah cuti).
// Saat jenis ini dipilih, tampilkan sisa PJK dan apakah cukup. Server tetap menolak simpan
// kalau saldo kurang (hrms/xsha/pending_off.py).
watch(
	() => [
		leaveApplication.value.leave_type,
		leaveApplication.value.from_date,
		leaveApplication.value.to_date,
		leaveApplication.value.half_day,
		leaveApplication.value.half_day_date,
		leaveApplication.value.docstatus,
		leaveApplication.value.pending_off_sumber,
	],
	() => cekPendingOff()
)

watch(
	() => leaveApplication.value.half_day && leaveApplication.value.half_day_date,
	() => setTotalLeaveDays()
)

watch(
	() => leaveApplication.value.from_date,
	(from_date) => {
		if (!leaveApplication.value.to_date) {
			leaveApplication.value.to_date = from_date
		}

		// fetch leave types for the selected date
		leaveTypes.fetch({
			employee: currEmployee.value,
			date: from_date,
		})
	}
)

watch(
	() => [leaveApplication.value.from_date, leaveApplication.value.to_date],
	([from_date, to_date]) => {
		validateDates(from_date, to_date)
		setHalfDayDateRange()
		setTotalLeaveDays()
	}
)

watch(
	() => leaveApplication.value.leave_approver,
  	(newApprover) => {
			const approverField = formFields.data.find(f => f.fieldname === "leave_approver")
			const selected = approverField?.documentList?.find(opt => opt.value === newApprover)
			leaveApplication.value.leave_approver_name = selected?.label?.split(" : ")[1] || ""
  }
)

// helper functions
function getFilteredFields(fields) {
	// reduce noise from the form view by excluding unnecessary fields
	// ex: employee and other details can be fetched from the session user
	const excludeFields = [
		"naming_series",
		"sb_other_details",
		"salary_slip",
		"letter_head",
	]

	const employeeFields = [
		"employee",
		"employee_name",
		"department",
		"company",
		"follow_via_email",
		"status",
		"posting_date",
	]

	if (!props.id) excludeFields.push(...employeeFields)

	return fields.filter((field) => !excludeFields.includes(field.fieldname))
}

function setFormReadOnly() {
	// X-SHA: persetujuan 2 lapis lewat tombol Approve/Reject (XshaApprovalActions),
	// jadi approver juga tidak mengubah status/isi pengajuan karyawan lain di form
	formFields.data.map((field) => (field.read_only = true))
}

function validateDates(from_date, to_date) {
	if (!(from_date && to_date)) return

	const error_message =
		from_date > to_date ? __("To Date cannot be before From Date") : ""

	const from_date_field = formFields.data.find(
		(field) => field.fieldname === "from_date"
	)
	from_date_field.error_message = error_message
}

function setTotalLeaveDays() {
	if (!areValuesSet()) return

	const leaveDays = createResource({
		url: "hrms.hr.doctype.leave_application.leave_application.get_number_of_leave_days",
		params: {
			employee: currEmployee.value,
			leave_type: leaveApplication.value.leave_type,
			from_date: leaveApplication.value.from_date,
			to_date: leaveApplication.value.to_date,
			half_day: leaveApplication.value.half_day,
			half_day_date: leaveApplication.value.half_day_date,
		},
		onSuccess(data) {
			leaveApplication.value.total_leave_days = data
		},
	})
	leaveDays.reload()
	setLeaveBalance()
}

function setLeaveBalance() {
	if (!areValuesSet()) return

	const leaveBalance = createResource({
		url: "hrms.hr.doctype.leave_application.leave_application.get_leave_balance_on",
		params: {
			employee: currEmployee.value,
			date: leaveApplication.value.from_date,
			to_date: leaveApplication.value.to_date,
			leave_type: leaveApplication.value.leave_type,
			consider_all_leaves_in_the_allocation_period: 1,
		},
		onSuccess(data) {
			leaveApplication.value.leave_balance = data
		},
	})
	leaveBalance.reload()
}

function setHalfDayDate(half_day) {
	const half_day_date = formFields.data.find(
		(field) => field.fieldname === "half_day_date"
	)
	half_day_date.hidden = !half_day
	half_day_date.reqd = half_day

	if (!half_day) return

	if (leaveApplication.value.from_date === leaveApplication.value.to_date) {
		leaveApplication.value.half_day_date = leaveApplication.value.from_date
	} else {
		setHalfDayDateRange()
	}
}

function setHalfDayDateRange() {
	const half_day_date = formFields.data.find(
		(field) => field.fieldname === "half_day_date"
	)
	half_day_date.minDate = leaveApplication.value.from_date
	half_day_date.maxDate = leaveApplication.value.to_date
}

function setLeaveApprovers(data) {
	const leave_approver = formFields.data?.find(
		(field) => field.fieldname === "leave_approver"
	)
	leave_approver.reqd = data?.is_mandatory
	leave_approver.documentList = data?.department_approvers.map((approver) => ({
		label: approver.full_name
			? `${approver.name} : ${approver.full_name}`
			: approver.name,
		value: approver.name,
	}))
	if (!leaveApplication.value.leave_approver){
		leaveApplication.value.leave_approver = data?.leave_approver
		leaveApplication.value.leave_approver_name = data?.leave_approver_name
	}
	
}

function setLeaveTypes(data) {
	const leave_type = formFields.data.find(
		(field) => field.fieldname === "leave_type"
	)
	leave_type.documentList = data?.map((leave_type) => ({
		label: leave_type,
		value: leave_type,
	}))
}

const PENDING_OFF_FIELDS = ["pending_off_sumber", "pending_off_jam_perdin", "pending_off_jam_pjk"]

// tampilkan pilihan sumber hanya untuk Pending Off; jam pembagian hanya di pengajuan yang sudah tersimpan
function tampilkanSumber(tampil) {
	for (const field of formFields.data || []) {
		if (!PENDING_OFF_FIELDS.includes(field.fieldname)) continue
		field.hidden = !tampil || (field.fieldname !== "pending_off_sumber" && !props.id)
	}
}

let pendingOffSeq = 0
function cekPendingOff() {
	const doc = leaveApplication.value
	const leaveTypeField = formFields.data?.find((field) => field.fieldname === "leave_type")
	if (!leaveTypeField) return

	const seq = ++pendingOffSeq
	const reset = () => {
		leaveTypeField.xsha_info = ""
		leaveTypeField.error_message = ""
		const sumberField = formFields.data?.find((field) => field.fieldname === "pending_off_sumber")
		if (sumberField) {
			sumberField.xsha_info = ""
			sumberField.error_message = ""
		}
	}
	// sudah diputuskan: saldo sudah dipotong / tidak berlaku lagi
	if (!doc.leave_type) {
		tampilkanSumber(false)
		return reset()
	}
	if (doc.docstatus && doc.docstatus !== 0) return reset()

	createResource({
		url: "hrms.xsha.pending_off.cek_saldo",
		params: {
			employee: currEmployee.value,
			leave_type: doc.leave_type,
			from_date: doc.from_date,
			to_date: doc.to_date,
			half_day: doc.half_day ? 1 : 0,
			half_day_date: doc.half_day ? doc.half_day_date : null,
			name: props.id || null,
			sumber: doc.pending_off_sumber || "PJK",
		},
		auto: true,
		onSuccess(data) {
			if (seq !== pendingOffSeq) return
			reset()
			tampilkanSumber(!!data?.pending_off)
			if (!data?.pending_off) return

			const balanceField = formFields.data?.find((field) => field.fieldname === "leave_balance")
			if (balanceField) balanceField.hidden = true

			// keterangan saldo mengikuti sumber yang dipilih: PJK / Perdin / Gabungan
			const sumberField = formFields.data?.find((field) => field.fieldname === "pending_off_sumber")
			const sumber = data.sumber || "PJK"
			const dipakaiLain = (jam) =>
				jam ? " " + __("({0} jam sedang dipakai pengajuan Pending Off lain)", [jam]) : ""
			const infoPjk = __("Saldo PJK tersedia: {0} jam", [data.tersedia]) + dipakaiLain(data.dipesan)
			const infoPerdin =
				__("Saldo Perdin berlaku: {0} jam", [data.tersedia_perdin || 0]) + dipakaiLain(data.dipesan_perdin)

			let infoSaldo = infoPjk
			if (sumber === "Perdin") infoSaldo = infoPerdin
			if (sumber === "Gabungan") {
				const total = Math.round((Number(data.tersedia_perdin || 0) + Number(data.tersedia || 0)) * 10) / 10
				infoSaldo = infoPerdin + " + " + infoPjk + " = " + __("{0} jam", [total])
			}
			if (data.hari) {
				infoSaldo += " · " + __("Dibutuhkan {0} jam untuk {1} hari", [data.butuh, data.hari])
				if (sumber === "Gabungan") {
					infoSaldo += " · " + __("Dipotong: Perdin {0} jam, PJK {1} jam", [data.jam_perdin, data.jam_pjk])
				}
			}

			const infoField = sumberField || leaveTypeField
			leaveTypeField.xsha_info = __("Pending Off memotong saldo {0} jam per hari libur", [data.jam_per_hari])
			if (sumberField) sumberField.xsha_info = infoSaldo
			else leaveTypeField.xsha_info += " · " + infoSaldo

			if (data.hari && !data.cukup) {
				infoField.error_message =
					sumber === "Perdin"
						? __("Saldo Perdin tidak cukup. Pilih sumber Gabungan atau PJK.")
						: sumber === "Gabungan"
						? __("Saldo Perdin + PJK tidak cukup, pengajuan Pending Off ini tidak bisa disimpan.")
						: __("Saldo PJK tidak cukup, pengajuan Pending Off ini tidak bisa disimpan.")
			}
		},
		onError() {
			if (seq === pendingOffSeq) reset()
		},
	})
}

function areValuesSet() {
	return (
		leaveApplication.value.from_date &&
		leaveApplication.value.to_date &&
		leaveApplication.value.leave_type
	)
}

function validateForm() {
	setHalfDayDate(leaveApplication.value.half_day)
	leaveApplication.value.employee = currEmployee.value
}
</script>
