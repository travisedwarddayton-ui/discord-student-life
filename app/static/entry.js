import { t as e } from "./output-COx2HhYd.js";
//#region src/entry.js
var t = "acc.session";
async function n() {
	if (sessionStorage.getItem(t)) return;
	let n = await (await fetch("/.proxy/acc/api/config")).json();
	if (!n.client_id) return;
	let r = new e(n.client_id);
	await r.ready();
	let { code: i } = await r.commands.authorize({
		client_id: n.client_id,
		response_type: "code",
		state: "",
		prompt: "none",
		scope: ["identify"]
	}), { access_token: a } = await (await fetch("/.proxy/acc/api/token", {
		method: "POST",
		headers: { "Content-Type": "application/json" },
		body: JSON.stringify({ code: i })
	})).json();
	await r.commands.authenticate({ access_token: a }), sessionStorage.setItem(t, JSON.stringify({
		token: a,
		classroomId: `${r.guildId || "dm"}:${r.channelId}`
	}));
}
n().catch((e) => console.warn("[accelerator] discord handshake failed", e));
//#endregion
