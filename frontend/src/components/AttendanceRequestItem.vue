<template>
	<ListItem
		:isTeamRequest="props.isTeamRequest"
		:employee="props.doc.employee"
		:employeeName="props.doc.employee_name"
		>
		<template #left>
			<AttendanceIcon class="h-5 w-5 text-gray-500" />
			<div class="flex flex-col items-start gap-1.5">
				<div class="text-base font-normal text-gray-800">
					{{ props.doc.reason }}
				</div>
				<div class="text-xs font-normal text-gray-500">
					<span>{{ props.doc.attendance_dates || getDates(props.doc) }}</span>
					<span v-if="props.doc.to_date">
						<span class="whitespace-pre"> &middot; </span>
						<span class="whitespace-nowrap">{{ __("{0}d", [props.doc.total_attendance_days]) }}</span>
					</span>
				</div>
			</div>
		</template>
		<template #right>
			<Badge variant="outline" :theme="colorMap[status]" :label="__(status)" size="md" />
			<FeatherIcon name="chevron-right" class="h-5 w-5 text-gray-500" />
		</template>
	</ListItem>
</template>

<script setup>
import { computed } from "vue"
import { Badge, FeatherIcon } from "frappe-ui"

import ListItem from "@/components/ListItem.vue"
import AttendanceIcon from "@/components/icons/AttendanceIcon.vue"
import { getDates, getTotalDays } from "@/data/attendance"
import { labelMenunggu, tahapPersetujuan } from "@/data/approvalStage"

const props = defineProps({
	doc: {
		type: Object,
	},
	workflowStateField: {
		type: String,
		required: false,
	},
})

const status = computed(() => {
	if (props.workflowStateField) return props.doc[props.workflowStateField]
	// X-SHA: 2-level approval (Supervisor -> HR), see hrms/xsha/approval.py
	if (props.doc.docstatus === 1) return "Approved"
	if (props.doc.docstatus === 2) return "Cancelled"
	const approval = props.doc.custom_approval_status
	if (approval === "Rejected") return "Rejected"
	// label jelas menunggu atasan atau HRD
	const tahap = tahapPersetujuan("Attendance Request", props.doc, approval || "")
	return labelMenunggu(tahap, approval === "Approved" ? "Pending HR" : "Pending Supervisor")
})

const colorMap = {
	Draft: "gray",
	Open: "orange",
	"Pending Supervisor": "orange",
	"Pending HR": "orange",
	Approved: "green",
	Rejected: "red",
	Cancelled: "gray",
}
</script>
