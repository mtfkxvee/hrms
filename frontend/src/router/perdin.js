// X-Sha: Perjalanan Dinas. Nama route mengikuti pola `${doctype tanpa spasi}DetailView`
// yang dipakai FormView setelah dokumen tersimpan.
const routes = [
	{
		name: "PerjalananDinasListView",
		path: "/perjalanan-dinas",
		component: () => import("@/views/perdin/List.vue"),
	},
	{
		name: "PerjalananDinasFormView",
		path: "/perjalanan-dinas/new",
		component: () => import("@/views/perdin/Form.vue"),
	},
	{
		name: "PerjalananDinasDetailView",
		path: "/perjalanan-dinas/:id",
		props: true,
		component: () => import("@/views/perdin/Detail.vue"),
	},
]

export default routes
