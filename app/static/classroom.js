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
	sessionDocs: /* @__PURE__ */ new Set(),
	loadedDoc: null,
	doc: null,
	pagesWithText: [],
	shownPageCache: 0,
	session: "",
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
	o.token = a, await n.commands.authenticate({ access_token: a }), o.classroomId = `${n.guildId || "dm"}:${n.channelId}`, o.session = new URLSearchParams(location.search).get("instance_id") || "dev";
}
function u() {
	let e = location.protocol === "https:" ? "wss" : "ws", t = new WebSocket(`${e}://${location.host}${r("/acc/ws/" + o.classroomId)}`);
	o.ws = t, t.onopen = () => {
		t.send(JSON.stringify({
			token: o.token,
			course_id: o.courseId
		})), B("connected");
	}, t.onclose = () => {
		B("reconnecting"), setTimeout(u, 2e3);
	}, t.onmessage = (e) => f(JSON.parse(e.data));
}
var d = (e) => o.ws?.readyState === 1 && o.ws.send(JSON.stringify(e));
function f(e) {
	switch (e.seq && e.seq > o.seq + 1 && e.event !== "snapshot" && d({ intent: "resync" }), e.seq && (o.seq = e.seq), e.event) {
		case "snapshot":
			o.me = e.you, o.leader = e.leader, o.mode = e.mode, o.stage = e.stage, o.roster = e.roster, o.courseId = e.course_id, o.sessionDocs = new Set(e.session_docs || []), H(), h();
			break;
		case "document":
			o.sessionDocs = new Set(e.session_docs || []), B(`${e.document.filename} added`), R();
			break;
		case "explaining":
			M(e.selection), N(e);
			break;
		case "explained":
			P(e);
			break;
		case "graph_progress":
			B(e.state === "reading" ? `reading ${e.filename} into the graph` : e.state === "failed" ? `could not read ${e.filename || "that"}: ${e.detail || ""}` : `${e.filename}: ${e.nodes} things, ${e.edges} connections`), o.stage.kind === "graph" && e.state === "done" && h();
			break;
		case "roster":
			o.roster = e.roster, o.leader = e.leader, p(), V();
			break;
		case "stage":
			o.stage = e.stage, o.mode = e.mode, o.localPage = null, V(), e.stage.doc_id === o.loadedDoc && e.stage.kind === "reading" ? (e.stage.page !== o.shownPageCache && _(e.stage.page), v(e.stage.page)) : h();
			break;
		case "mode":
			o.mode = e.mode, o.stage = e.stage, V();
			break;
		case "post":
			L(e.post);
			break;
		case "posts": F(e.posts);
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
async function m(e, t) {
	o.loadedDoc = null;
	let n = 1;
	try {
		n = ((await (await fetch(r(`/acc/api/page?doc_id=${encodeURIComponent(e)}&page=1&classroom_id=${encodeURIComponent(o.classroomId)}`), { headers: { Authorization: `Bearer ${o.token}` } })).json()).pages_with_text || [])[0] || 1;
	} catch {}
	s() ? d({
		intent: "stage",
		kind: "reading",
		doc_id: e,
		filename: t,
		page: n
	}) : (o.localPage = n, o.stage = {
		...o.stage,
		kind: "reading",
		doc_id: e,
		filename: t,
		page: n
	}, h());
}
async function h() {
	let e = o.stage, t = i("stage");
	if (e.kind === "graph") return E();
	if (e.kind === "idle" || !e.doc_id) {
		t.innerHTML = `<div class="empty">
      <p>Nothing on the board yet.</p>
      <p class="dim">${s() ? "Pick something from the shelf to present." : "Waiting for the presenter."}</p></div>`, i("stageTitle").textContent = "No material", i("pageNo").textContent = "";
		return;
	}
	if (o.loadedDoc !== e.doc_id) {
		let n = await (await fetch(r(`/acc/api/document?doc_id=${encodeURIComponent(e.doc_id)}&classroom_id=${encodeURIComponent(o.classroomId)}`), { headers: { Authorization: `Bearer ${o.token}` } })).json();
		o.loadedDoc = e.doc_id, o.doc = n, o.pagesWithText = n.pages_with_text || [], t.innerHTML = (n.sections || []).length ? g(n) : "<div class=\"empty\"><p>Nothing in this file could be indexed.</p>\n           <p class=\"dim\">Nothing in it can be cited, which is worth knowing\n           before the seminar.</p></div>", t.onscroll = b, C();
	}
	_(c(), !1), v(c()), d({
		intent: "posts",
		anchor_kind: "reading",
		anchor_id: e.doc_id
	});
}
function g(e) {
	let t = (e) => a(e).split(/\n\n+/).map((e) => `<p>${e}</p>`).join(""), n = null;
	return `<article class="page">${e.sections.map((e) => {
		let r = e.page === n ? "" : e.page;
		return n = e.page, `
    <section class="pg" data-page="${e.page}" data-chunk="${a(e.chunk_id)}">
      ${r ? `<span class="pgno" aria-hidden="true">${r}</span>` : ""}
      ${t(e.text)}
    </section>`;
	}).join("")}${e.truncated_after ? `<p class="dim tail">Showing up to page ${e.truncated_after} of ${e.pages}.
         The rest is indexed and searchable, just not laid out here.</p>` : ""}</article>`;
}
function _(e, t = !0) {
	let n = i("stage"), r = n.querySelector(`.pg[data-page="${e}"]`);
	if (!r) return;
	let a = r.getBoundingClientRect().top - n.getBoundingClientRect().top + n.scrollTop;
	n.scrollTo({
		top: Math.max(0, a - 8),
		behavior: t ? "smooth" : "auto"
	});
}
function v(e) {
	let t = o.doc;
	i("stageTitle").textContent = t ? `${t.filename || o.stage.filename} · ${t.pages} pages` : "", i("pageNo").textContent = e ? `p. ${e}` : "";
}
var y = null;
function b() {
	let e = i("stage"), t = e.getBoundingClientRect().top, n = c();
	for (let r of e.querySelectorAll(".pg")) r.getBoundingClientRect().top - t <= 80 && (n = Number(r.dataset.page));
	if (n !== o.shownPageCache) {
		if (o.shownPageCache = n, v(n), o.mode === "free" && !s()) {
			o.localPage = n;
			return;
		}
		s() && (clearTimeout(y), y = setTimeout(() => d({
			intent: "stage",
			...o.stage,
			page: n
		}), 400));
	}
}
var x = 2e4, S = {
	visible: /* @__PURE__ */ new Map(),
	pending: /* @__PURE__ */ new Map(),
	timer: null,
	observer: null
};
function C() {
	S.observer?.disconnect(), S.visible.clear(), S.observer = new IntersectionObserver((e) => {
		let t = performance.now();
		for (let n of e) {
			let e = n.target.dataset.chunk;
			e && (n.isIntersecting ? S.visible.set(e, t) : w(e, t));
		}
	}, {
		root: i("stage"),
		threshold: .5
	});
	for (let e of i("stage").querySelectorAll(".pg[data-chunk]")) S.observer.observe(e);
	S.timer ||= setInterval(T, x);
}
function w(e, t) {
	let n = S.visible.get(e);
	n !== void 0 && (S.visible.delete(e), S.pending.set(e, (S.pending.get(e) || 0) + (t - n) / 1e3));
}
function T() {
	let e = performance.now();
	for (let t of [...S.visible.keys()]) w(t, e), S.visible.set(t, e);
	let t = [...S.pending.entries()].map(([e, t]) => ({
		chunk_id: e,
		seconds: t,
		doc_id: o.loadedDoc
	}));
	S.pending.clear(), t.length && d({
		intent: "attention",
		session: o.session,
		seen: t
	});
}
document.addEventListener("visibilitychange", () => {
	document.hidden && (T(), S.visible.clear());
}), window.addEventListener("pagehide", T);
async function E() {
	i("stageTitle").textContent = "What the material is about", i("pageNo").textContent = "";
	let e = await (await fetch(r(`/acc/api/graph?classroom_id=${encodeURIComponent(o.classroomId)}`), { headers: { Authorization: `Bearer ${o.token}` } })).json();
	i("stage").innerHTML = e.nodes.length ? t(e) : "<div class=\"empty\"><p>No graph yet.</p>\n         <p class=\"dim\">Upload something and the room reads it into one.</p></div>";
}
var D = () => {
	let e = window.getSelection();
	return e ? e.toString().trim() : "";
}, O = () => {
	let e = window.getSelection();
	return !e || !e.rangeCount ? !1 : i("stage").contains(e.getRangeAt(0).commonAncestorContainer);
};
function k(e, t) {
	let n = i("selPill");
	n.style.left = `${Math.max(8, e)}px`, n.style.top = `${t}px`, n.hidden = !1;
}
var A = () => {
	i("selPill").hidden = !0;
};
function j(e) {
	let t = D();
	if (t) {
		d({
			intent: "explain",
			text: t,
			doc_id: o.stage.doc_id || "",
			page: c() || 0,
			private: e
		}), A();
		try {
			window.getSelection().removeAllRanges();
		} catch {}
	}
}
function M(e) {
	let t = i("stage");
	t.querySelectorAll("mark.sel").forEach((e) => e.replaceWith(...e.childNodes));
	let n = (e || "").trim().slice(0, 120).toLowerCase();
	if (n.length < 4) return;
	let r = document.createTreeWalker(t, NodeFilter.SHOW_TEXT), a;
	for (; a = r.nextNode();) {
		let e = a.textContent.toLowerCase().indexOf(n);
		if (e === -1) continue;
		let t = document.createRange();
		t.setStart(a, e), t.setEnd(a, e + n.length);
		let r = document.createElement("mark");
		r.className = "sel";
		try {
			t.surroundContents(r);
		} catch {
			return;
		}
		r.scrollIntoView({
			block: "center",
			behavior: "smooth"
		});
		return;
	}
}
function N(e) {
	let t = i("posts");
	t.querySelector(".empty") && (t.innerHTML = ""), t.insertAdjacentHTML("beforeend", `<li class="post explain pending" id="pending">
      <span class="who">${a(e.by)} asked about a passage</span>
      <span class="quoted">${a(e.selection)}</span>
      <span class="what dim">thinking…</span></li>`), t.scrollTop = t.scrollHeight;
}
function P(e) {
	let t = i("pending"), n = e.failed ? `<span class="what dim">could not explain that: ${a(e.detail || "")}</span>` : `<span class="what">${a(e.answer)}</span>` + (e.citations || []).map((e) => `<span class="at">${a(e.filename)} p.${e.page}</span>`).join(""), r = `<li class="post explain">
      <span class="who">${a(e.by)} asked about a passage</span>
      <span class="quoted">${a(e.selection)}</span>${n}</li>`;
	t ? t.outerHTML = r : i("posts").insertAdjacentHTML("beforeend", r), i("posts").scrollTop = i("posts").scrollHeight;
}
function F(e) {
	i("posts").innerHTML = e.length ? e.map(I).join("") : "<li class=\"empty dim\">No one has said anything about this yet.</li>", i("posts").scrollTop = i("posts").scrollHeight;
}
var I = (e) => `<li class="post">
    <span class="who">${a(e.member_name)}</span>
    ${e.page ? `<span class="at">p.${e.page}</span>` : ""}
    <span class="what">${a(e.text)}</span></li>`;
function L(e) {
	let t = i("posts");
	t.querySelector(".empty") && (t.innerHTML = ""), t.insertAdjacentHTML("beforeend", I(e)), t.scrollTop = t.scrollHeight;
}
async function R() {
	let { documents: e } = await (await fetch(r(`/acc/api/documents?classroom_id=${encodeURIComponent(o.classroomId)}`), { headers: { Authorization: `Bearer ${o.token}` } })).json();
	i("shelf").innerHTML = e.length ? e.map((e) => `<li><button class="doc" data-doc="${a(e.doc_id)}"
        data-name="${a(e.filename)}" ${e.status === "ready" ? "" : "disabled"}>
        <span class="nm">${a(e.filename)}${o.sessionDocs.has(e.doc_id) ? "<span class=\"new\">new</span>" : ""}</span>
        <span class="meta dim">${e.status === "ready" ? `${e.pages} pages` : a(e.detail || e.status)}</span>
      </button></li>`).join("") : "<li class=\"empty dim\">No material yet. Drop a reading, or photograph one.</li>";
}
async function z(e) {
	let t = new FormData();
	t.append("file", e), t.append("classroom_id", o.classroomId), B(`ingesting ${e.name}`);
	let n = await (await fetch(r("/acc/api/upload"), {
		method: "POST",
		headers: { Authorization: `Bearer ${o.token}` },
		body: t
	})).json();
	B(n.detail || `${n.status}: ${n.chunks ?? 0} passages`), await R();
}
var B = (e) => {
	i("status").textContent = e;
};
function V() {
	i("modeBtn").textContent = o.mode === "follow" ? "Following presenter" : "Reading freely", i("modeBtn").hidden = !s(), i("graphBtn").textContent = o.stage.kind === "graph" ? "← Text" : "Graph", document.body.classList.toggle("is-leader", s());
}
function H() {
	p(), V(), R();
}
function U() {
	i("stage").addEventListener("contextmenu", (e) => {
		if (!D() || !O()) return A();
		e.preventDefault(), k(e.clientX, e.clientY + 8);
	});
	let e = null;
	document.addEventListener("selectionchange", () => {
		clearTimeout(e), e = setTimeout(() => {
			if (!D() || !O()) return A();
			let e = window.getSelection().getRangeAt(0).getBoundingClientRect();
			!e.width && !e.height || k(e.left, e.bottom + 8);
		}, 350);
	}), document.addEventListener("pointerdown", (e) => {
		e.target.closest("#selPill") || A();
	}), i("explainBtn").onclick = () => j(!1), i("explainMeBtn").onclick = () => j(!0), i("graphBtn").onclick = () => {
		let e = o.stage.kind === "graph" ? {
			...o.stage,
			kind: o.stage.doc_id ? "reading" : "idle"
		} : {
			...o.stage,
			kind: "graph"
		};
		s() ? d({
			intent: "stage",
			...e
		}) : (o.stage = e, h());
	}, i("modeBtn").onclick = () => d({
		intent: "mode",
		mode: o.mode === "follow" ? "free" : "follow"
	}), i("handBtn").onclick = (e) => {
		d({
			intent: "hand",
			raised: !!e.currentTarget.classList.toggle("on")
		});
	}, i("shelf").onclick = (e) => {
		let n = e.target.closest(".doc");
		n && (t(!1), m(n.dataset.doc, n.dataset.name));
	};
	let t = (e) => document.body.classList.toggle("shelf-open", e);
	i("materialBtn").onclick = () => t(!document.body.classList.contains("shelf-open")), i("shelfClose").onclick = () => t(!1);
	let n = i("drop");
	n.onclick = () => i("file").click(), i("file").onchange = (e) => {
		e.target.files[0] && (z(e.target.files[0]), t(!1));
	}, n.ondragover = (e) => {
		e.preventDefault(), n.classList.add("over");
	}, n.ondragleave = () => n.classList.remove("over"), n.ondrop = (e) => {
		e.preventDefault(), n.classList.remove("over"), e.dataTransfer.files[0] && z(e.dataTransfer.files[0]);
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
async function W() {
	try {
		U(), await l(), u(), document.body.classList.remove("booting");
	} catch (e) {
		i("boot").innerHTML = `<div style="max-width:34rem;text-align:center">
         <p>Could not join the room.</p>
         <p style="color:#b5bac1;font-size:.82rem">${a(e && (e.stack || e.message) || e)}</p>
       </div>`;
	}
}
window.addEventListener("unhandledrejection", (e) => {
	document.body.classList.contains("booting") && (i("boot").textContent = `Could not join the room: ${e.reason?.message || e.reason}`);
}), W();
//#endregion
