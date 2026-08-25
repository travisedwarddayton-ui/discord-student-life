import { t as e } from "./output-COx2HhYd.js";
//#region src/classroom.js
var t = location.hostname.endsWith("discordsays.com"), n = (e) => t ? `/.proxy${e}` : e, r = (e) => document.getElementById(e), i = (e) => String(e ?? "").replace(/[&<>"']/g, (e) => ({
	"&": "&amp;",
	"<": "&lt;",
	">": "&gt;",
	"\"": "&quot;",
	"'": "&#39;"
})[e]), a = {
	token: null,
	me: null,
	classroomId: null,
	courseId: "",
	leader: "",
	mode: "follow",
	stage: { kind: "idle" },
	roster: [],
	seq: 0,
	ws: null,
	localPage: null,
	frames: /* @__PURE__ */ new Map()
}, o = () => a.me && a.me === a.leader, s = () => a.mode === "free" && a.localPage ? a.localPage : a.stage.page;
async function c() {
	let t = await (await fetch(n("/acc/api/config"))).json();
	if (!t.client_id) throw Error("DISCORD_CLIENT_ID is not set on the server");
	let r = new e(t.client_id);
	await r.ready();
	let { code: i } = await r.commands.authorize({
		client_id: t.client_id,
		response_type: "code",
		state: "",
		prompt: "none",
		scope: ["identify"]
	}), { access_token: o } = await (await fetch(n("/acc/api/token"), {
		method: "POST",
		headers: { "Content-Type": "application/json" },
		body: JSON.stringify({ code: i })
	})).json();
	return a.token = o, await r.commands.authenticate({ access_token: o }), a.classroomId = `${r.guildId || "dm"}:${r.channelId}`, window.__sdk = r, r;
}
function l() {
	let e = location.protocol === "https:" ? "wss" : "ws", t = new WebSocket(`${e}://${location.host}${n("/acc/ws/" + a.classroomId)}`);
	a.ws = t, t.onopen = () => {
		t.send(JSON.stringify({
			token: a.token,
			course_id: a.courseId
		})), S("connected");
	}, t.onclose = () => {
		S("reconnecting"), setTimeout(l, 2e3);
	}, t.onmessage = (e) => d(JSON.parse(e.data));
}
var u = (e) => a.ws?.readyState === 1 && a.ws.send(JSON.stringify(e));
function d(e) {
	switch (e.seq && e.seq > a.seq + 1 && e.event !== "snapshot" && u({ intent: "resync" }), e.seq && (a.seq = e.seq), e.event) {
		case "snapshot":
			a.me = e.you, a.leader = e.leader, a.mode = e.mode, a.stage = e.stage, a.roster = e.roster, a.courseId = e.course_id, w(), m();
			break;
		case "roster":
			a.roster = e.roster, a.leader = e.leader, f(), C();
			break;
		case "stage":
			a.stage = e.stage, a.mode = e.mode, a.localPage = null, C(), m();
			break;
		case "mode":
			a.mode = e.mode, a.stage = e.stage, C();
			break;
		case "frame":
			a.frames.set(e.member_id, e.data), p(e.member_id, e.data);
			break;
		case "post":
			v(e.post);
			break;
		case "posts":
			g(e.posts);
			break;
		case "pair": x(e.url, e.token);
	}
}
function f() {
	let e = r("faces");
	e.innerHTML = a.roster.map((e) => `
    <figure class="tile ${e.camera ? "live" : ""} ${e.id === a.leader ? "leader" : ""}" data-id="${i(e.id)}">
      <img class="cam" alt="">
      ${e.avatar ? `<img class="avatar" src="${i(e.avatar)}" alt="">` : `<div class="avatar initials">${i((e.name || "?")[0].toUpperCase())}</div>`}
      <figcaption>
        ${e.hand ? "<span class=\"hand\">✋</span>" : ""}
        <span class="nm">${i(e.name)}</span>
        ${e.id === a.leader ? "<span class=\"tag\">presenting</span>" : ""}
      </figcaption>
    </figure>`).join("");
	for (let [e, t] of a.frames) p(e, t);
	r("count").textContent = `${a.roster.length} in the room`;
}
function p(e, t) {
	let n = document.querySelector(`.tile[data-id="${CSS.escape(e)}"] .cam`);
	n && (n.src = t, n.closest(".tile").classList.add("live"));
}
async function m() {
	let e = a.stage, t = r("stage");
	if (e.kind === "idle" || !e.doc_id) {
		t.innerHTML = `<div class="empty">
      <p>Nothing on the board yet.</p>
      <p class="dim">${o() ? "Pick something from the shelf to present." : "Waiting for the presenter."}</p></div>`, r("stageTitle").textContent = "No material";
		return;
	}
	let c = s(), l = n(`/acc/api/page?doc_id=${encodeURIComponent(e.doc_id)}&page=${c}&classroom_id=${encodeURIComponent(a.classroomId)}`), d = await (await fetch(l, { headers: { Authorization: `Bearer ${a.token}` } })).json();
	r("stageTitle").textContent = `${d.filename || e.filename} · page ${d.page} of ${d.pages}`, t.innerHTML = d.text ? `<article class="page">${i(d.text).replace(/\n\n+/g, "</p><p>").replace(/^/, "<p>") + "</p>"}</article>` : "<div class=\"empty\"><p>This page has no indexed text.</p>\n         <p class=\"dim\">Nothing on it can be cited, which is worth knowing before the seminar.</p></div>", r("pageNo").textContent = `${d.page} / ${d.pages}`, u({
		intent: "posts",
		anchor_kind: "reading",
		anchor_id: e.doc_id
	});
}
function h(e) {
	let t = Math.max(1, s() + e);
	if (a.mode === "free" && !o()) {
		a.localPage = t, m();
		return;
	}
	o() && u({
		intent: "stage",
		...a.stage,
		page: t
	});
}
function g(e) {
	r("posts").innerHTML = e.length ? e.map(_).join("") : "<li class=\"empty dim\">No one has said anything about this yet.</li>", r("posts").scrollTop = r("posts").scrollHeight;
}
var _ = (e) => `<li class="post">
    <span class="who">${i(e.member_name)}</span>
    ${e.page ? `<span class="at">p.${e.page}</span>` : ""}
    <span class="what">${i(e.text)}</span></li>`;
function v(e) {
	let t = r("posts");
	t.querySelector(".empty") && (t.innerHTML = ""), t.insertAdjacentHTML("beforeend", _(e)), t.scrollTop = t.scrollHeight;
}
async function y() {
	let { documents: e } = await (await fetch(n(`/acc/api/documents?classroom_id=${encodeURIComponent(a.classroomId)}`), { headers: { Authorization: `Bearer ${a.token}` } })).json();
	r("shelf").innerHTML = e.length ? e.map((e) => `<li><button class="doc" data-doc="${i(e.doc_id)}"
        data-name="${i(e.filename)}" ${e.status === "ready" ? "" : "disabled"}>
        <span class="nm">${i(e.filename)}</span>
        <span class="meta dim">${e.status === "ready" ? `${e.pages} pages` : i(e.detail || e.status)}</span>
      </button></li>`).join("") : "<li class=\"empty dim\">No material yet. Drop a reading, or photograph one.</li>";
}
async function b(e) {
	let t = new FormData();
	t.append("file", e), t.append("classroom_id", a.classroomId), S(`ingesting ${e.name}`);
	let r = await (await fetch(n("/acc/api/upload"), {
		method: "POST",
		headers: { Authorization: `Bearer ${a.token}` },
		body: t
	})).json();
	S(r.detail || `${r.status}: ${r.chunks ?? 0} passages`), await y();
}
function x(e, t) {
	r("camUrl").textContent = e, r("camQr").src = n(`/acc/api/qr/${t}`), r("camPanel").hidden = !1, r("camOpen").onclick = () => {
		window.__sdk ? window.__sdk.commands.openExternalLink({ url: e }) : window.open(e, "_blank");
	};
}
var S = (e) => {
	r("status").textContent = e;
};
function C() {
	r("modeBtn").textContent = a.mode === "follow" ? "Following presenter" : "Reading freely", r("modeBtn").hidden = !o(), r("prev").disabled = r("next").disabled = a.stage.kind === "idle", document.body.classList.toggle("is-leader", o());
}
function w() {
	f(), C(), y();
}
function T() {
	r("prev").onclick = () => h(-1), r("next").onclick = () => h(1), r("modeBtn").onclick = () => u({
		intent: "mode",
		mode: a.mode === "follow" ? "free" : "follow"
	}), r("handBtn").onclick = (e) => {
		u({
			intent: "hand",
			raised: !!e.currentTarget.classList.toggle("on")
		});
	}, r("camBtn").onclick = () => u({ intent: "pair" }), r("camClose").onclick = () => {
		r("camPanel").hidden = !0;
	}, r("shelf").onclick = (e) => {
		let t = e.target.closest(".doc");
		if (t) {
			if (!o()) {
				a.localPage = 1, a.stage = {
					...a.stage,
					kind: "reading",
					doc_id: t.dataset.doc,
					filename: t.dataset.name,
					page: 1
				}, m();
				return;
			}
			u({
				intent: "stage",
				kind: "reading",
				doc_id: t.dataset.doc,
				filename: t.dataset.name,
				page: 1
			});
		}
	};
	let e = r("drop");
	e.onclick = () => r("file").click(), r("file").onchange = (e) => e.target.files[0] && b(e.target.files[0]), e.ondragover = (t) => {
		t.preventDefault(), e.classList.add("over");
	}, e.ondragleave = () => e.classList.remove("over"), e.ondrop = (t) => {
		t.preventDefault(), e.classList.remove("over"), t.dataTransfer.files[0] && b(t.dataTransfer.files[0]);
	}, r("say").onkeydown = (e) => {
		if (e.key !== "Enter" || e.shiftKey) return;
		e.preventDefault();
		let t = e.target.value.trim();
		t && (u({
			intent: "post",
			anchor_kind: "reading",
			anchor_id: a.stage.doc_id || "",
			page: s() || 0,
			text: t
		}), e.target.value = "");
	};
}
async function E() {
	try {
		T(), await c(), l(), document.body.classList.remove("booting");
	} catch (e) {
		r("boot").innerHTML = `<div style="max-width:34rem;text-align:center">
         <p>Could not join the room.</p>
         <p style="color:#b5bac1;font-size:.82rem">${i(e && (e.stack || e.message) || e)}</p>
       </div>`;
	}
}
window.addEventListener("unhandledrejection", (e) => {
	document.body.classList.contains("booting") && (r("boot").textContent = `Could not join the room: ${e.reason?.message || e.reason}`);
}), E();
//#endregion
