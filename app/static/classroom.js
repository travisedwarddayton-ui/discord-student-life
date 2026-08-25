import { t as e } from "./output-COx2HhYd.js";
import { n as t } from "./graphview-BxoM8MQp.js";
//#region src/classroom.js
var n = location.hostname.endsWith("discordsays.com"), r = (e) => n ? `/.proxy${e}` : e, i = (e) => document.getElementById(e), a = (e) => String(e ?? "").replace(/[&<>"']/g, (e) => ({
	"&": "&amp;",
	"<": "&lt;",
	">": "&gt;",
	"\"": "&quot;",
	"'": "&#39;"
})[e]), o = {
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
	sessionDocs: /* @__PURE__ */ new Set()
}, s = () => o.me && o.me === o.leader, c = () => o.mode === "free" && o.localPage ? o.localPage : o.stage.page;
async function l() {
	let t = await (await fetch(r("/acc/api/config"))).json();
	if (!t.client_id) throw Error("DISCORD_CLIENT_ID is not set on the server");
	let n = new e(t.client_id);
	await n.ready();
	let { code: i } = await n.commands.authorize({
		client_id: t.client_id,
		response_type: "code",
		state: "",
		prompt: "none",
		scope: ["identify"]
	}), { access_token: a } = await (await fetch(r("/acc/api/token"), {
		method: "POST",
		headers: { "Content-Type": "application/json" },
		body: JSON.stringify({ code: i })
	})).json();
	o.token = a, await n.commands.authenticate({ access_token: a }), o.classroomId = `${n.guildId || "dm"}:${n.channelId}`;
}
function u() {
	let e = location.protocol === "https:" ? "wss" : "ws", t = new WebSocket(`${e}://${location.host}${r("/acc/ws/" + o.classroomId)}`);
	o.ws = t, t.onopen = () => {
		t.send(JSON.stringify({
			token: o.token,
			course_id: o.courseId
		})), S("connected");
	}, t.onclose = () => {
		S("reconnecting"), setTimeout(u, 2e3);
	}, t.onmessage = (e) => f(JSON.parse(e.data));
}
var d = (e) => o.ws?.readyState === 1 && o.ws.send(JSON.stringify(e));
function f(e) {
	switch (e.seq && e.seq > o.seq + 1 && e.event !== "snapshot" && d({ intent: "resync" }), e.seq && (o.seq = e.seq), e.event) {
		case "snapshot":
			o.me = e.you, o.leader = e.leader, o.mode = e.mode, o.stage = e.stage, o.roster = e.roster, o.courseId = e.course_id, o.sessionDocs = new Set(e.session_docs || []), w(), m();
			break;
		case "document":
			o.sessionDocs = new Set(e.session_docs || []), S(`${e.document.filename} added`), b();
			break;
		case "graph_progress":
			S(e.state === "reading" ? `reading ${e.filename} into the graph` : e.state === "failed" ? `could not read ${e.filename || "that"}: ${e.detail || ""}` : `${e.filename}: ${e.nodes} things, ${e.edges} connections`), o.stage.kind === "graph" && e.state === "done" && m();
			break;
		case "roster":
			o.roster = e.roster, o.leader = e.leader, p(), C();
			break;
		case "stage":
			o.stage = e.stage, o.mode = e.mode, o.localPage = null, C(), m();
			break;
		case "mode":
			o.mode = e.mode, o.stage = e.stage, C();
			break;
		case "post":
			y(e.post);
			break;
		case "posts": _(e.posts);
	}
}
function p() {
	let e = i("faces");
	e.innerHTML = o.roster.map((e) => `
    <figure class="tile ${e.id === o.leader ? "leader" : ""}" data-id="${a(e.id)}">
      ${e.avatar ? `<img class="avatar" src="${a(e.avatar)}" alt="">` : `<div class="avatar initials">${a((e.name || "?")[0].toUpperCase())}</div>`}
      <figcaption>
        ${e.hand ? "<span class=\"hand\">✋</span>" : ""}
        <span class="nm">${a(e.name)}</span>
        ${e.id === o.leader ? "<span class=\"tag\">presenting</span>" : ""}
      </figcaption>
    </figure>`).join(""), i("count").textContent = `${o.roster.length} in the room`;
}
async function m() {
	let e = o.stage, t = i("stage");
	if (e.kind === "graph") return h();
	if (e.kind === "idle" || !e.doc_id) {
		t.innerHTML = `<div class="empty">
      <p>Nothing on the board yet.</p>
      <p class="dim">${s() ? "Pick something from the shelf to present." : "Waiting for the presenter."}</p></div>`, i("stageTitle").textContent = "No material";
		return;
	}
	let n = c(), l = r(`/acc/api/page?doc_id=${encodeURIComponent(e.doc_id)}&page=${n}&classroom_id=${encodeURIComponent(o.classroomId)}`), u = await (await fetch(l, { headers: { Authorization: `Bearer ${o.token}` } })).json();
	i("stageTitle").textContent = `${u.filename || e.filename} · page ${u.page} of ${u.pages}`, t.innerHTML = u.text ? `<article class="page">${a(u.text).replace(/\n\n+/g, "</p><p>").replace(/^/, "<p>") + "</p>"}</article>` : "<div class=\"empty\"><p>This page has no indexed text.</p>\n         <p class=\"dim\">Nothing on it can be cited, which is worth knowing before the seminar.</p></div>", i("pageNo").textContent = `${u.page} / ${u.pages}`, d({
		intent: "posts",
		anchor_kind: "reading",
		anchor_id: e.doc_id
	});
}
async function h() {
	i("stageTitle").textContent = "What the material is about", i("pageNo").textContent = "";
	let e = await (await fetch(r(`/acc/api/graph?classroom_id=${encodeURIComponent(o.classroomId)}`), { headers: { Authorization: `Bearer ${o.token}` } })).json();
	i("stage").innerHTML = e.nodes.length ? t(e) : "<div class=\"empty\"><p>No graph yet.</p>\n         <p class=\"dim\">Upload something and the room reads it into one.</p></div>";
}
function g(e) {
	let t = Math.max(1, c() + e);
	if (o.mode === "free" && !s()) {
		o.localPage = t, m();
		return;
	}
	s() && d({
		intent: "stage",
		...o.stage,
		page: t
	});
}
function _(e) {
	i("posts").innerHTML = e.length ? e.map(v).join("") : "<li class=\"empty dim\">No one has said anything about this yet.</li>", i("posts").scrollTop = i("posts").scrollHeight;
}
var v = (e) => `<li class="post">
    <span class="who">${a(e.member_name)}</span>
    ${e.page ? `<span class="at">p.${e.page}</span>` : ""}
    <span class="what">${a(e.text)}</span></li>`;
function y(e) {
	let t = i("posts");
	t.querySelector(".empty") && (t.innerHTML = ""), t.insertAdjacentHTML("beforeend", v(e)), t.scrollTop = t.scrollHeight;
}
async function b() {
	let { documents: e } = await (await fetch(r(`/acc/api/documents?classroom_id=${encodeURIComponent(o.classroomId)}`), { headers: { Authorization: `Bearer ${o.token}` } })).json();
	i("shelf").innerHTML = e.length ? e.map((e) => `<li><button class="doc" data-doc="${a(e.doc_id)}"
        data-name="${a(e.filename)}" ${e.status === "ready" ? "" : "disabled"}>
        <span class="nm">${a(e.filename)}${o.sessionDocs.has(e.doc_id) ? "<span class=\"new\">new</span>" : ""}</span>
        <span class="meta dim">${e.status === "ready" ? `${e.pages} pages` : a(e.detail || e.status)}</span>
      </button></li>`).join("") : "<li class=\"empty dim\">No material yet. Drop a reading, or photograph one.</li>";
}
async function x(e) {
	let t = new FormData();
	t.append("file", e), t.append("classroom_id", o.classroomId), S(`ingesting ${e.name}`);
	let n = await (await fetch(r("/acc/api/upload"), {
		method: "POST",
		headers: { Authorization: `Bearer ${o.token}` },
		body: t
	})).json();
	S(n.detail || `${n.status}: ${n.chunks ?? 0} passages`), await b();
}
var S = (e) => {
	i("status").textContent = e;
};
function C() {
	i("modeBtn").textContent = o.mode === "follow" ? "Following presenter" : "Reading freely", i("modeBtn").hidden = !s(), i("prev").disabled = i("next").disabled = o.stage.kind === "idle", document.body.classList.toggle("is-leader", s());
}
function w() {
	p(), C(), b();
}
function T() {
	i("prev").onclick = () => g(-1), i("next").onclick = () => g(1), i("graphBtn").onclick = () => {
		s() ? d({
			intent: "stage",
			kind: "graph"
		}) : (o.stage = {
			...o.stage,
			kind: "graph"
		}, m());
	}, i("modeBtn").onclick = () => d({
		intent: "mode",
		mode: o.mode === "follow" ? "free" : "follow"
	}), i("handBtn").onclick = (e) => {
		d({
			intent: "hand",
			raised: !!e.currentTarget.classList.toggle("on")
		});
	}, i("shelf").onclick = (e) => {
		let t = e.target.closest(".doc");
		if (t) {
			if (!s()) {
				o.localPage = 1, o.stage = {
					...o.stage,
					kind: "reading",
					doc_id: t.dataset.doc,
					filename: t.dataset.name,
					page: 1
				}, m();
				return;
			}
			d({
				intent: "stage",
				kind: "reading",
				doc_id: t.dataset.doc,
				filename: t.dataset.name,
				page: 1
			});
		}
	};
	let e = i("drop");
	e.onclick = () => i("file").click(), i("file").onchange = (e) => e.target.files[0] && x(e.target.files[0]), e.ondragover = (t) => {
		t.preventDefault(), e.classList.add("over");
	}, e.ondragleave = () => e.classList.remove("over"), e.ondrop = (t) => {
		t.preventDefault(), e.classList.remove("over"), t.dataTransfer.files[0] && x(t.dataTransfer.files[0]);
	}, i("say").onkeydown = (e) => {
		if (e.key !== "Enter" || e.shiftKey) return;
		e.preventDefault();
		let t = e.target.value.trim();
		t && (d({
			intent: "post",
			anchor_kind: "reading",
			anchor_id: o.stage.doc_id || "",
			page: c() || 0,
			text: t
		}), e.target.value = "");
	};
}
async function E() {
	try {
		T(), await l(), u(), document.body.classList.remove("booting");
	} catch (e) {
		i("boot").innerHTML = `<div style="max-width:34rem;text-align:center">
         <p>Could not join the room.</p>
         <p style="color:#b5bac1;font-size:.82rem">${a(e && (e.stack || e.message) || e)}</p>
       </div>`;
	}
}
window.addEventListener("unhandledrejection", (e) => {
	document.body.classList.contains("booting") && (i("boot").textContent = `Could not join the room: ${e.reason?.message || e.reason}`);
}), E();
//#endregion
