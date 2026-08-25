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
		})), A("connected");
	}, t.onclose = () => {
		A("reconnecting"), setTimeout(u, 2e3);
	}, t.onmessage = (e) => f(JSON.parse(e.data));
}
var d = (e) => o.ws?.readyState === 1 && o.ws.send(JSON.stringify(e));
function f(e) {
	switch (e.seq && e.seq > o.seq + 1 && e.event !== "snapshot" && d({ intent: "resync" }), e.seq && (o.seq = e.seq), e.event) {
		case "snapshot":
			o.me = e.you, o.leader = e.leader, o.mode = e.mode, o.stage = e.stage, o.roster = e.roster, o.courseId = e.course_id, o.sessionDocs = new Set(e.session_docs || []), M(), m();
			break;
		case "document":
			o.sessionDocs = new Set(e.session_docs || []), A(`${e.document.filename} added`), O();
			break;
		case "explaining":
			x(e.selection), S(e);
			break;
		case "explained":
			C(e);
			break;
		case "graph_progress":
			A(e.state === "reading" ? `reading ${e.filename} into the graph` : e.state === "failed" ? `could not read ${e.filename || "that"}: ${e.detail || ""}` : `${e.filename}: ${e.nodes} things, ${e.edges} connections`), o.stage.kind === "graph" && e.state === "done" && m();
			break;
		case "roster":
			o.roster = e.roster, o.leader = e.leader, p(), j();
			break;
		case "stage":
			o.stage = e.stage, o.mode = e.mode, o.localPage = null, j(), m();
			break;
		case "mode":
			o.mode = e.mode, o.stage = e.stage, j();
			break;
		case "post":
			D(e.post);
			break;
		case "posts": T(e.posts);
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
var g = () => {
	let e = window.getSelection();
	return e ? e.toString().trim() : "";
}, _ = () => {
	let e = window.getSelection();
	return !e || !e.rangeCount ? !1 : i("stage").contains(e.getRangeAt(0).commonAncestorContainer);
};
function v(e, t) {
	let n = i("selPill");
	n.style.left = `${Math.max(8, e)}px`, n.style.top = `${t}px`, n.hidden = !1;
}
var y = () => {
	i("selPill").hidden = !0;
};
function b(e) {
	let t = g();
	if (t) {
		d({
			intent: "explain",
			text: t,
			doc_id: o.stage.doc_id || "",
			page: c() || 0,
			private: e
		}), y();
		try {
			window.getSelection().removeAllRanges();
		} catch {}
	}
}
function x(e) {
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
function S(e) {
	let t = i("posts");
	t.querySelector(".empty") && (t.innerHTML = ""), t.insertAdjacentHTML("beforeend", `<li class="post explain pending" id="pending">
      <span class="who">${a(e.by)} asked about a passage</span>
      <span class="quoted">${a(e.selection)}</span>
      <span class="what dim">thinking…</span></li>`), t.scrollTop = t.scrollHeight;
}
function C(e) {
	let t = i("pending"), n = e.failed ? `<span class="what dim">could not explain that: ${a(e.detail || "")}</span>` : `<span class="what">${a(e.answer)}</span>` + (e.citations || []).map((e) => `<span class="at">${a(e.filename)} p.${e.page}</span>`).join(""), r = `<li class="post explain">
      <span class="who">${a(e.by)} asked about a passage</span>
      <span class="quoted">${a(e.selection)}</span>${n}</li>`;
	t ? t.outerHTML = r : i("posts").insertAdjacentHTML("beforeend", r), i("posts").scrollTop = i("posts").scrollHeight;
}
function w(e) {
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
function T(e) {
	i("posts").innerHTML = e.length ? e.map(E).join("") : "<li class=\"empty dim\">No one has said anything about this yet.</li>", i("posts").scrollTop = i("posts").scrollHeight;
}
var E = (e) => `<li class="post">
    <span class="who">${a(e.member_name)}</span>
    ${e.page ? `<span class="at">p.${e.page}</span>` : ""}
    <span class="what">${a(e.text)}</span></li>`;
function D(e) {
	let t = i("posts");
	t.querySelector(".empty") && (t.innerHTML = ""), t.insertAdjacentHTML("beforeend", E(e)), t.scrollTop = t.scrollHeight;
}
async function O() {
	let { documents: e } = await (await fetch(r(`/acc/api/documents?classroom_id=${encodeURIComponent(o.classroomId)}`), { headers: { Authorization: `Bearer ${o.token}` } })).json();
	i("shelf").innerHTML = e.length ? e.map((e) => `<li><button class="doc" data-doc="${a(e.doc_id)}"
        data-name="${a(e.filename)}" ${e.status === "ready" ? "" : "disabled"}>
        <span class="nm">${a(e.filename)}${o.sessionDocs.has(e.doc_id) ? "<span class=\"new\">new</span>" : ""}</span>
        <span class="meta dim">${e.status === "ready" ? `${e.pages} pages` : a(e.detail || e.status)}</span>
      </button></li>`).join("") : "<li class=\"empty dim\">No material yet. Drop a reading, or photograph one.</li>";
}
async function k(e) {
	let t = new FormData();
	t.append("file", e), t.append("classroom_id", o.classroomId), A(`ingesting ${e.name}`);
	let n = await (await fetch(r("/acc/api/upload"), {
		method: "POST",
		headers: { Authorization: `Bearer ${o.token}` },
		body: t
	})).json();
	A(n.detail || `${n.status}: ${n.chunks ?? 0} passages`), await O();
}
var A = (e) => {
	i("status").textContent = e;
};
function j() {
	i("modeBtn").textContent = o.mode === "follow" ? "Following presenter" : "Reading freely", i("modeBtn").hidden = !s(), i("prev").disabled = i("next").disabled = o.stage.kind === "idle", document.body.classList.toggle("is-leader", s());
}
function M() {
	p(), j(), O();
}
function N() {
	i("prev").onclick = () => w(-1), i("next").onclick = () => w(1), i("stage").addEventListener("contextmenu", (e) => {
		if (!g() || !_()) return y();
		e.preventDefault(), v(e.clientX, e.clientY + 8);
	});
	let e = null;
	document.addEventListener("selectionchange", () => {
		clearTimeout(e), e = setTimeout(() => {
			if (!g() || !_()) return y();
			let e = window.getSelection().getRangeAt(0).getBoundingClientRect();
			!e.width && !e.height || v(e.left, e.bottom + 8);
		}, 350);
	}), document.addEventListener("pointerdown", (e) => {
		e.target.closest("#selPill") || y();
	}), i("explainBtn").onclick = () => b(!1), i("explainMeBtn").onclick = () => b(!0), i("graphBtn").onclick = () => {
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
	let t = i("drop");
	t.onclick = () => i("file").click(), i("file").onchange = (e) => e.target.files[0] && k(e.target.files[0]), t.ondragover = (e) => {
		e.preventDefault(), t.classList.add("over");
	}, t.ondragleave = () => t.classList.remove("over"), t.ondrop = (e) => {
		e.preventDefault(), t.classList.remove("over"), e.dataTransfer.files[0] && k(e.dataTransfer.files[0]);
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
async function P() {
	try {
		N(), await l(), u(), document.body.classList.remove("booting");
	} catch (e) {
		i("boot").innerHTML = `<div style="max-width:34rem;text-align:center">
         <p>Could not join the room.</p>
         <p style="color:#b5bac1;font-size:.82rem">${a(e && (e.stack || e.message) || e)}</p>
       </div>`;
	}
}
window.addEventListener("unhandledrejection", (e) => {
	document.body.classList.contains("booting") && (i("boot").textContent = `Could not join the room: ${e.reason?.message || e.reason}`);
}), P();
//#endregion
