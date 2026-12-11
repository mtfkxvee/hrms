// X-Sha: data Perjalanan Dinas untuk aplikasi HRMS (server: hrms/xsha/perdin.py)
import { createResource } from "frappe-ui"

import dayjs from "@/utils/dayjs"

export const PERDIN_DOCTYPE = "Perjalanan Dinas"
const API = "hrms.xsha.perdin."

export const STATUS_WARNA = {
	"Pending HR": "orange",
	Approved: "blue",
	"In Progress": "blue",
	Completed: "green",
	Rejected: "red",
	Cancelled: "gray",
}

export const formatWaktu = (v) => (v ? dayjs(v).format("D MMM, HH.mm") : "")

export const labelRentang = (row) => `${formatWaktu(row.rencana_berangkat)} - ${formatWaktu(row.perkiraan_pulang)}`

const transform = (data) =>
	(data || []).map((row) => {
		row.doctype = PERDIN_DOCTYPE
		return row
	})

export const myPerdin = createResource({
	url: API + "get_perdin_list",
	params: { limit: 10 },
	auto: true,
	cache: "hrms:my_perdin",
	transform,
})

export const teamPerdin = createResource({
	url: API + "get_perdin_list",
	params: { for_approval: 1, limit: 10 },
	auto: true,
	cache: "hrms:team_perdin",
	transform,
})

export const perdinAktif = createResource({
	url: API + "get_perdin_aktif",
	auto: true,
	cache: "hrms:perdin_aktif",
})

export const reloadPerdin = () => {
	myPerdin.reload()
	teamPerdin.reload()
	perdinAktif.reload()
}
