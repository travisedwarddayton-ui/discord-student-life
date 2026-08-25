import { t as e } from "./output-COx2HhYd.js";
//#region src/main.js
var t = (e) => document.getElementById(e), n = location.hostname.endsWith("discordsays.com"), r = (e) => n ? `/.proxy${e}` : e, i = null, a = () => ({ Authorization: `Bearer ${i}` });
async function o() {
	let n = await (await fetch(r("/acc/api/config"))).json(), a = n.client_id;
	if (n.redirect_uri, !a) throw Error("DISCORD_CLIENT_ID is not set on the server");
	let o = new e(a);
	await o.ready();
	let { code: s } = await o.commands.authorize({
		client_id: a,
		response_type: "code",
		state: "",
		prompt: "none",
		scope: ["identify"]
	}), { access_token: c } = await (await fetch(r("/acc/api/token"), {
		method: "POST",
		headers: { "Content-Type": "application/json" },
		body: JSON.stringify({ code: s })
	})).json();
	i = c;
	let l = await o.commands.authenticate({ access_token: c });
	t("who").textContent = l.user.username;
}
async function s() {
	let { documents: e } = await (await fetch(r("/acc/api/documents"), { headers: a() })).json();
	t("docs").innerHTML = e.length ? e.map(c).join("") : "<li class=\"empty\">No material yet</li>", t("ask").disabled = !e.some((e) => e.status === "ready");
}
function c(e) {
	let t = e.verify_score < 0 ? "unverified" : `${Math.round(e.verify_score * 100)}% retrievable`, n = e.status === "ready" ? `${e.chunks} passages · ${e.pages} pages · ${t}` : e.detail || e.status;
	return `<li class="doc ${e.status}">
    <span class="name">${l(e.filename)}</span>
    <span class="meta">${l(n)}</span>
    <button class="del" data-id="${e.doc_id}" title="Remove">×</button>
  </li>`;
}
var l = (e) => String(e).replace(/[&<>"']/g, (e) => ({
	"&": "&amp;",
	"<": "&lt;",
	">": "&gt;",
	"\"": "&quot;",
	"'": "&#39;"
})[e]);
async function u(e) {
	for (let n of e) {
		let e = document.createElement("li");
		e.className = "doc pending", e.innerHTML = `<span class="name">${l(n.name)}</span>
                     <span class="meta">reading, chunking, indexing, verifying…</span>`, t("docs").prepend(e);
		let i = new FormData();
		i.append("file", n);
		try {
			let e = await fetch(r("/acc/api/upload"), {
				method: "POST",
				headers: a(),
				body: i
			}), t = await e.json();
			if (!e.ok) throw Error(t.detail || "upload failed");
		} catch (t) {
			e.className = "doc failed", e.querySelector(".meta").textContent = t.message;
			continue;
		}
		await s();
	}
}
async function d(e) {
	let n = t("log");
	n.insertAdjacentHTML("beforeend", `<div class="turn q">${l(e)}</div>`);
	let i = document.createElement("div");
	i.className = "turn a thinking", i.textContent = "reading your material…", n.appendChild(i), n.scrollTop = n.scrollHeight;
	let o = await (await fetch(r("/acc/api/ask"), {
		method: "POST",
		headers: {
			...a(),
			"Content-Type": "application/json"
		},
		body: JSON.stringify({ question: e })
	})).json();
	i.classList.remove("thinking"), i.classList.toggle("declined", !!o.declined), i.innerHTML = l(o.answer).replace(/\n/g, "<br>"), o.citations?.length && i.insertAdjacentHTML("beforeend", `<div class="cites">${o.citations.map((e) => `<span class="cite" title="${l(e.excerpt)}">[${e.marker}] ${l(e.filename)} p.${e.page}</span>`).join("")}</div>`), n.scrollTop = n.scrollHeight;
}
function f() {
	let e = t("drop");
	["dragenter", "dragover"].forEach((t) => e.addEventListener(t, (t) => {
		t.preventDefault(), e.classList.add("over");
	})), ["dragleave", "drop"].forEach((t) => e.addEventListener(t, (t) => {
		t.preventDefault(), e.classList.remove("over");
	})), e.addEventListener("drop", (e) => u(e.dataTransfer.files)), e.addEventListener("click", () => t("picker").click()), t("picker").addEventListener("change", (e) => u(e.target.files)), t("docs").addEventListener("click", async (e) => {
		let t = e.target.closest(".del");
		t && (await fetch(r(`/acc/api/documents/${t.dataset.id}`), {
			method: "DELETE",
			headers: a()
		}), s());
	}), t("form").addEventListener("submit", (e) => {
		e.preventDefault();
		let n = t("ask").value.trim();
		n && (t("ask").value = "", d(n));
	});
}
try {
	await o(), f(), await s(), t("app").classList.remove("loading");
} catch (e) {
	t("boot").textContent = e?.message ?? String(e), console.error(e);
}
//#endregion
