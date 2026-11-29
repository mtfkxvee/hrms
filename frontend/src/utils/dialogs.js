export const showErrorAlert = async (message) => {
	const alert = await alertController.create({
		header: __("Error"),
		message,
		buttons: [__("OK")],
	})

	await alert.present()
}

import { alertController } from "@ionic/vue"
import { translate as __ } from "@/plugins/translationsPlugin.js"
