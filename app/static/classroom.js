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
	sessionDocs: /* @__PURE__ */ new Set(),
	pagesWithText: [],
	loadedDoc: null,
	doc: null,
	shownPageCache: 0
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
	a.token = o, await r.commands.authenticate({ access_token: o }), a.classroomId = `${r.guildId || "dm"}:${r.channelId}`;
}
function l() {
	let e = location.protocol === "https:" ? "wss" : "ws", t = new WebSocket(`${e}://${location.host}${n("/acc/ws/" + a.classroomId)}`);
	a.ws = t, t.onopen = () => {
		t.send(JSON.stringify({
			token: a.token,
			course_id: a.courseId
		})), E("connected");
	}, t.onclose = () => {
		E("reconnecting"), setTimeout(l, 2e3);
	}, t.onmessage = (e) => d(JSON.parse(e.data));
}
var u = (e) => a.ws?.readyState === 1 && a.ws.send(JSON.stringify(e));
function d(e) {
	switch (e.seq && e.seq > a.seq + 1 && e.event !== "snapshot" && u({ intent: "resync" }), e.seq && (a.seq = e.seq), e.event) {
		case "snapshot":
			a.me = e.you, a.leader = e.leader, a.mode = e.mode, a.stage = e.stage, a.roster = e.roster, a.courseId = e.course_id, a.sessionDocs = new Set(e.session_docs || []), O(), m();
			break;
		case "document":
			a.sessionDocs = new Set(e.session_docs || []), E(`${e.document.filename} added`), w();
			break;
		case "explaining":
			highlight(e.selection), pendingExplain(e);
			break;
		case "explained":
			resolveExplain(e);
			break;
		case "graph_progress":
			E(e.state === "reading" ? `reading ${e.filename} into the graph` : e.state === "failed" ? `could not read ${e.filename || "that"}: ${e.detail || ""}` : `${e.filename}: ${e.nodes} things, ${e.edges} connections`), a.stage.kind === "graph" && e.state === "done" && m();
			break;
		case "roster":
			a.roster = e.roster, a.leader = e.leader, f(), D();
			break;
		case "stage":
			a.stage = e.stage, a.mode = e.mode, a.localPage = null, D(), e.stage.doc_id === a.loadedDoc && e.stage.kind === "reading" ? (e.stage.page !== a.shownPageCache && g(e.stage.page), _(e.stage.page)) : m();
			break;
		case "mode":
			a.mode = e.mode, a.stage = e.stage, D();
			break;
		case "post":
			C(e.post);
			break;
		case "posts": x(e.posts);
	}
}
function f() {
	let e = r("faces");
	e.innerHTML = a.roster.map((e) => `
    <figure class="tile ${e.id === a.leader ? "leader" : ""}" data-id="${i(e.id)}">
      ${e.avatar ? `<img class="avatar" src="${i(e.avatar)}" alt="">` : `<div class="avatar initials">${i((e.name || "?")[0].toUpperCase())}</div>`}
      <figcaption>
        ${e.hand ? "<span class=\"hand\">✋</span>" : ""}
        <span class="nm">${i(e.name)}</span>
        ${e.id === a.leader ? "<span class=\"tag\">presenting</span>" : ""}
      </figcaption>
    </figure>`).join(""), r("count").textContent = `${a.roster.length} in the room`;
}
async function p(e, t) {
	a.loadedDoc = null;
	let r = 1;
	try {
		r = ((await (await fetch(n(`/acc/api/page?doc_id=${encodeURIComponent(e)}&page=1&classroom_id=${encodeURIComponent(a.classroomId)}`), { headers: { Authorization: `Bearer ${a.token}` } })).json()).pages_with_text || [])[0] || 1;
	} catch {}
	o() ? u({
		intent: "stage",
		kind: "reading",
		doc_id: e,
		filename: t,
		page: r
	}) : (a.localPage = r, a.stage = {
		...a.stage,
		kind: "reading",
		doc_id: e,
		filename: t,
		page: r
	}, m());
}
async function m() {
	let e = a.stage, t = r("stage");
	if (e.kind === "graph") return loadGraph();
	if (e.kind === "idle" || !e.doc_id) {
		t.innerHTML = `<div class="empty">
      <p>Nothing on the board yet.</p>
      <p class="dim">${o() ? "Pick something from the shelf to present." : "Waiting for the presenter."}</p></div>`, r("stageTitle").textContent = "No material", r("pageNo").textContent = "";
		return;
	}
	if (a.loadedDoc !== e.doc_id) {
		let r = await (await fetch(n(`/acc/api/document?doc_id=${encodeURIComponent(e.doc_id)}&classroom_id=${encodeURIComponent(a.classroomId)}`), { headers: { Authorization: `Bearer ${a.token}` } })).json();
		a.loadedDoc = e.doc_id, a.doc = r, a.pagesWithText = r.pages_with_text || [], t.innerHTML = r.sections.length ? h(r) : "<div class=\"empty\"><p>Nothing in this file could be indexed.</p>\n           <p class=\"dim\">Nothing in it can be cited, which is worth knowing\n           before the seminar.</p></div>", t.onscroll = y;
	}
	g(s()), _(s());
}
function h(e) {
	let t = (e) => i(e).split(/\n\n+/).map((e) => `<p>${e}</p>`).join("");
	return `<article class="page">${e.sections.map((e) => `
    <section class="pg" data-page="${e.page}">
      <span class="pgno" aria-hidden="true">${e.page}</span>
      ${t(e.text)}
    </section>`).join("")}${e.truncated_after ? `<p class="dim tail">Showing up to page ${e.truncated_after} of ${e.pages}.
         The rest is indexed and searchable, just not laid out here.</p>` : ""}</article>`;
}
function g(e) {
	let t = r("stage").querySelector(`.pg[data-page="${e}"]`);
	t && t.scrollIntoView({
		block: "start",
		behavior: "smooth"
	});
}
function _(e) {
	let t = a.doc;
	r("stageTitle").textContent = t ? `${t.filename || a.stage.filename} · ${t.pages} pages` : "", r("pageNo").textContent = e ? `p. ${e}` : "";
}
var v = null;
function y() {
	let e = r("stage"), t = s();
	for (let n of e.querySelectorAll(".pg")) n.offsetTop - e.scrollTop <= 80 && (t = Number(n.dataset.page));
	if (t !== a.shownPageCache) {
		if (a.shownPageCache = t, _(t), a.mode === "free" && !o()) {
			a.localPage = t;
			return;
		}
		o() && (clearTimeout(v), v = setTimeout(() => {
			u({
				intent: "stage",
				...a.stage,
				page: t
			});
		}, 400));
	}
}
function b(e) {
	let t = a.pagesWithText, n = s(), r;
	if (t.length) {
		let i = t.indexOf(n), a = i === -1 ? t.findIndex((t) => e > 0 ? t > n : t < n) : i + e;
		r = t[Math.max(0, Math.min(t.length - 1, a === -1 ? 0 : a))];
	} else r = Math.max(1, n + e);
	if (r !== n) {
		if (a.mode === "free" && !o()) {
			a.localPage = r, m();
			return;
		}
		o() && u({
			intent: "stage",
			...a.stage,
			page: r
		});
	}
}
function x(e) {
	r("posts").innerHTML = e.length ? e.map(S).join("") : "<li class=\"empty dim\">No one has said anything about this yet.</li>", r("posts").scrollTop = r("posts").scrollHeight;
}
var S = (e) => `<li class="post">
    <span class="who">${i(e.member_name)}</span>
    ${e.page ? `<span class="at">p.${e.page}</span>` : ""}
    <span class="what">${i(e.text)}</span></li>`;
function C(e) {
	let t = r("posts");
	t.querySelector(".empty") && (t.innerHTML = ""), t.insertAdjacentHTML("beforeend", S(e)), t.scrollTop = t.scrollHeight;
}
async function w() {
	let { documents: e } = await (await fetch(n(`/acc/api/documents?classroom_id=${encodeURIComponent(a.classroomId)}`), { headers: { Authorization: `Bearer ${a.token}` } })).json();
	r("shelf").innerHTML = e.length ? e.map((e) => `<li><button class="doc" data-doc="${i(e.doc_id)}"
        data-name="${i(e.filename)}" ${e.status === "ready" ? "" : "disabled"}>
        <span class="nm">${i(e.filename)}${a.sessionDocs.has(e.doc_id) ? "<span class=\"new\">new</span>" : ""}</span>
        <span class="meta dim">${e.status === "ready" ? `${e.pages} pages` : i(e.detail || e.status)}</span>
      </button></li>`).join("") : "<li class=\"empty dim\">No material yet. Drop a reading, or photograph one.</li>";
}
async function T(e) {
	let t = new FormData();
	t.append("file", e), t.append("classroom_id", a.classroomId), E(`ingesting ${e.name}`);
	let r = await (await fetch(n("/acc/api/upload"), {
		method: "POST",
		headers: { Authorization: `Bearer ${a.token}` },
		body: t
	})).json();
	E(r.detail || `${r.status}: ${r.chunks ?? 0} passages`), await w();
}
var E = (e) => {
	r("status").textContent = e;
};
function D() {
	r("modeBtn").textContent = a.mode === "follow" ? "Following presenter" : "Reading freely", r("modeBtn").hidden = !o();
	let e = a.stage.kind === "graph";
	r("graphBtn").textContent = e ? "← Text" : "Graph", r("prev").disabled = r("next").disabled = a.stage.kind === "idle" || e, document.body.classList.toggle("is-leader", o());
}
function O() {
	f(), D(), w();
}
function k() {
	r("prev").onclick = () => b(-1), r("next").onclick = () => b(1), r("stage").addEventListener("contextmenu", (e) => {
		if (!selectedText() || !selectionInStage()) return hidePill();
		e.preventDefault(), showPill(e.clientX, e.clientY + 8);
	});
	let e = null;
	document.addEventListener("selectionchange", () => {
		clearTimeout(e), e = setTimeout(() => {
			if (!selectedText() || !selectionInStage()) return hidePill();
			let e = window.getSelection().getRangeAt(0).getBoundingClientRect();
			!e.width && !e.height || showPill(e.left, e.bottom + 8);
		}, 350);
	}), document.addEventListener("pointerdown", (e) => {
		e.target.closest("#selPill") || hidePill();
	}), r("explainBtn").onclick = () => askExplain(!1), r("explainMeBtn").onclick = () => askExplain(!0), r("graphBtn").onclick = () => {
		let e = a.stage.kind === "graph" ? {
			...a.stage,
			kind: a.stage.doc_id ? "reading" : "idle"
		} : {
			...a.stage,
			kind: "graph"
		};
		o() ? u({
			intent: "stage",
			...e
		}) : (a.stage = e, m());
	}, r("modeBtn").onclick = () => u({
		intent: "mode",
		mode: a.mode === "follow" ? "free" : "follow"
	}), r("handBtn").onclick = (e) => {
		u({
			intent: "hand",
			raised: !!e.currentTarget.classList.toggle("on")
		});
	}, r("shelf").onclick = (e) => {
		let t = e.target.closest(".doc");
		t && p(t.dataset.doc, t.dataset.name);
	};
	let t = r("drop");
	t.onclick = () => r("file").click(), r("file").onchange = (e) => e.target.files[0] && T(e.target.files[0]), t.ondragover = (e) => {
		e.preventDefault(), t.classList.add("over");
	}, t.ondragleave = () => t.classList.remove("over"), t.ondrop = (e) => {
		e.preventDefault(), t.classList.remove("over"), e.dataTransfer.files[0] && T(e.dataTransfer.files[0]);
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
async function A() {
	try {
		k(), await c(), l(), document.body.classList.remove("booting");
	} catch (e) {
		r("boot").innerHTML = `<div style="max-width:34rem;text-align:center">
         <p>Could not join the room.</p>
         <p style="color:#b5bac1;font-size:.82rem">${i(e && (e.stack || e.message) || e)}</p>
       </div>`;
	}
}
window.addEventListener("unhandledrejection", (e) => {
	document.body.classList.contains("booting") && (r("boot").textContent = `Could not join the room: ${e.reason?.message || e.reason}`);
}), A();
//#endregion
