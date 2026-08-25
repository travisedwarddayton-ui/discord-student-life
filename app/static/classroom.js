import { t as e } from "./output-COx2HhYd.js";
import { n as t } from "./graphview-BxoM8MQp.js";
//#region src/adventure.js
var n = (e) => String(e ?? "").replace(/[&<>"']/g, (e) => ({
	"&": "&amp;",
	"<": "&lt;",
	">": "&gt;",
	"\"": "&quot;",
	"'": "&#39;"
})[e]);
function r(e) {
	return e.domains.map((e, t) => ({
		index: t,
		name: e.domain,
		weight: e.weight,
		cleared: e.cleared,
		quests: e.quests,
		objectives: e.objectives,
		progress: e.progress
	}));
}
var i = 132, a = .34;
function o(e, t, n) {
	let r = e.map((r, o) => (o / Math.max(1, e.length - 1), {
		x: t / 2 + Math.sin(o * 1.15) * t * a,
		y: n - 90 - o * i
	})), o = "";
	return r.forEach((e, t) => {
		if (t === 0) {
			o += `M ${e.x} ${e.y}`;
			return;
		}
		let n = r[t - 1], i = (n.y + e.y) / 2;
		o += ` C ${n.x} ${i}, ${e.x} ${i}, ${e.x} ${e.y}`;
	}), {
		d: o,
		pts: r
	};
}
function s(e, t, r) {
	let a = Math.max(520, t.length * i + 220), { d: s, pts: c } = o(t, 620, a), l = t.findIndex((e) => !r.has(e.objective_id)), u = t.map((e, t) => {
		let i = c[t], a = r.has(e.objective_id) ? "done" : t === l ? "here" : t < l ? "" : "locked", o = e.title.length > 34 ? e.title.slice(0, 33) + "…" : e.title;
		return `<g class="node ${a}" data-objective="${n(e.objective_id)}"
                data-locked="${+(a === "locked")}"
                transform="translate(${i.x},${i.y})">
        <circle class="disc" r="27"></circle>
        ${a === "locked" ? "<text class=\"num\" y=\"7\">🔒</text>" : `<text class="num" y="7">${t + 1}</text>`}
        <rect class="tipbg" x="${-o.length * 3.4 - 8}" y="38"
              width="${o.length * 6.8 + 16}" height="20" rx="10"></rect>
        <text class="tip" y="52">${n(o)}</text>
      </g>`;
	}).join(""), d = c[Math.max(0, l)]?.y ?? a;
	return `<div class="map" data-focus="${Math.max(0, d - 320)}">
      <div class="banner">
        <div class="ep">Episode ${e.index + 1} · ${e.weight}% of the exam</div>
        <div class="nm display">${n(e.name)}</div>
      </div>
      <svg viewBox="0 0 620 ${a}" style="height:${a}px">
        <path class="trail" d="${s}"></path>
        ${u}
      </svg>
    </div>`;
}
function c(e, t) {
	let r = e.map((e, n) => `<i class="${n <= t ? "on" : ""}"></i>`).join(""), i = e[t];
	return `<div class="seasonbar">
      <div class="season">
        <button id="epPrev" ${t === 0 ? "disabled" : ""}>‹</button>
        <span>Season 1 · ${n(i.name)}</span>
        <button id="epNext" ${t >= e.length - 1 ? "disabled" : ""}>›</button>
      </div>
      <div class="episode display">Episode ${t + 1}/${e.length}</div>
      <div class="pips">${r}</div>
    </div>`;
}
function l(e) {
	return {
		slots: e.slots || 1,
		bank: e.bank || []
	};
}
function u(e, t, r, i, a) {
	let o = Array.from({ length: i.slots }, (e, t) => `<div class="slot ${a[t] ? "filled" : ""}" data-slot="${t}">${n(a[t] || "")}</div>`).join(""), s = new Set(a.filter(Boolean)), c = i.bank.map((e, t) => `<button class="tile ${s.has(e) && a.includes(e) ? "used" : ""}"
             data-tile="${t}" data-word="${n(e)}">${n(e)}</button>`).join(""), l = a.filter(Boolean).length === i.slots;
	return `<div class="scene">
      <div class="play">
        <div class="steps">${Array.from({ length: r }, (e, n) => `<i class="${n <= t ? "on" : ""}"></i>`).join("")}</div>
        <div class="prompt-card">
          <div class="task display">Build the answer</div>
          <p class="ask">${n(e.prompt)}</p>
        </div>
        <div class="slots">${o}</div>
        <div class="bank">${c}</div>
        <button class="check display" id="checkBtn" ${l ? "" : "disabled"}>Check</button>
      </div>
      <aside class="teach" id="teach">
        <h3 class="display">Get it right</h3>
        <div class="card">
          <div class="obj">${n(e.domain)} · ${e.weight}% of the exam</div>
          <div class="term">${n(e.objective)}</div>
          <div class="where">This is what the objective asks you to know.</div>
        </div>
      </aside>
    </div>`;
}
function d(e, t, r, i) {
	let a = i?.text || "", o = t.span || [0, 0], s = n(a.slice(Math.max(0, o[0] - 140), o[0])), c = n(a.slice(o[0], o[1])), l = n(a.slice(o[1], o[1] + 140));
	return `<div class="card">
      <div class="verdictline ${t.correct ? "right" : "wrong"}">
        ${t.correct ? "Correct" : "Not this time"}</div>
      ${t.correct ? `<div class="stars">${"★".repeat(r)}${"☆".repeat(3 - r)}</div>` : ""}
      <div class="term">${n(t.answer)}</div>
      <div class="quote">${t.why ? n(t.why) : ""}</div>
    </div>
    <div class="card">
      <div class="where">${n(i?.filename || "the source")}${i?.page ? ` · p.${i.page}` : ""}</div>
      <div class="quote">${s}<mark>${c}</mark>${l}</div>
    </div>
    <button class="nextbtn" id="nextScene">Next</button>`;
}
//#endregion
//#region src/classroom.js
var f = location.hostname.endsWith("discordsays.com"), p = (e) => f ? `/.proxy${e}` : e, m = (e) => document.getElementById(e), h = (e) => String(e ?? "").replace(/[&<>"']/g, (e) => ({
	"&": "&amp;",
	"<": "&lt;",
	">": "&gt;",
	"\"": "&quot;",
	"'": "&#39;"
})[e]), g = {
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
	board: null,
	queue: [],
	current: null,
	asked: 0,
	streak: 0,
	lastChosen: "",
	episodes: [],
	episode: 0,
	stops: [],
	done: /* @__PURE__ */ new Set(),
	tiles: null,
	picked: [],
	sceneStep: 0,
	sceneTotal: 0,
	sessionDocs: /* @__PURE__ */ new Set()
}, _ = () => g.me && g.me === g.leader, v = () => g.mode === "free" && g.localPage ? g.localPage : g.stage.page;
async function y() {
	let t = await (await fetch(p("/acc/api/config"))).json();
	if (!t.client_id) throw Error("DISCORD_CLIENT_ID is not set on the server");
	let n = new e(t.client_id);
	await n.ready();
	let { code: r } = await n.commands.authorize({
		client_id: t.client_id,
		response_type: "code",
		state: "",
		prompt: "none",
		scope: ["identify"]
	}), { access_token: i } = await (await fetch(p("/acc/api/token"), {
		method: "POST",
		headers: { "Content-Type": "application/json" },
		body: JSON.stringify({ code: r })
	})).json();
	g.token = i, await n.commands.authenticate({ access_token: i }), g.classroomId = `${n.guildId || "dm"}:${n.channelId}`, g.session = new URLSearchParams(location.search).get("instance_id") || "dev";
}
function b() {
	let e = location.protocol === "https:" ? "wss" : "ws", t = new WebSocket(`${e}://${location.host}${p("/acc/ws/" + g.classroomId)}`);
	g.ws = t, t.onopen = () => {
		t.send(JSON.stringify({
			token: g.token,
			course_id: g.courseId
		})), Z("connected");
	}, t.onclose = () => {
		Z("reconnecting"), setTimeout(b, 2e3);
	}, t.onmessage = (e) => S(JSON.parse(e.data));
}
var x = (e) => g.ws?.readyState === 1 && g.ws.send(JSON.stringify(e));
function S(e) {
	switch (e.seq && e.seq > g.seq + 1 && e.event !== "snapshot" && x({ intent: "resync" }), e.seq && (g.seq = e.seq), e.event) {
		case "snapshot":
			g.me = e.you, g.leader = e.leader, g.mode = e.mode, g.stage = e.stage, g.roster = e.roster, g.courseId = e.course_id, g.sessionDocs = new Set(e.session_docs || []), ce(), w();
			break;
		case "document":
			g.sessionDocs = new Set(e.session_docs || []), Z(`${e.document.filename} added`), Y();
			break;
		case "explaining":
			G(e.selection), K(e);
			break;
		case "explained":
			q(e);
			break;
		case "quest_marked":
			ae(e);
			break;
		case "quest_progress":
			Z(`${e.by} ${e.correct ? "cleared one" : "missed one"}`);
			break;
		case "graph_progress":
			Z(e.state === "reading" ? `reading ${e.filename} into the graph` : e.state === "failed" ? `could not read ${e.filename || "that"}: ${e.detail || ""}` : `${e.filename}: ${e.nodes} things, ${e.edges} connections`), g.stage.kind === "graph" && e.state === "done" && w();
			break;
		case "roster":
			g.roster = e.roster, g.leader = e.leader, C(), Q();
			break;
		case "stage":
			g.stage = e.stage, g.mode = e.mode, g.localPage = null, Q(), e.stage.doc_id === g.loadedDoc && e.stage.kind === "reading" ? (e.stage.page !== g.shownPageCache && E(e.stage.page), D(e.stage.page)) : w();
			break;
		case "mode":
			g.mode = e.mode, g.stage = e.stage, Q();
			break;
		case "post":
			se(e.post);
			break;
		case "posts": oe(e.posts);
	}
}
function C() {
	let e = m("faces");
	e.innerHTML = g.roster.map((e) => `
    <figure class="tile ${e.id === g.leader ? "leader" : ""}" data-id="${h(e.id)}">
      ${e.avatar ? `<img class="avatar" src="${h(e.avatar)}" alt="">` : `<div class="avatar initials">${h((e.name || "?")[0].toUpperCase())}</div>`}
      <figcaption>
        ${e.hand ? "<span class=\"hand\">✋</span>" : ""}
        <span class="nm">${h(e.name)}</span>
        ${e.id === g.leader ? "<span class=\"tag\">presenting</span>" : ""}
      </figcaption>
    </figure>`).join(""), m("count").textContent = `${g.roster.length} in the room`;
}
async function ee(e, t) {
	g.loadedDoc = null;
	let n = 1;
	try {
		n = ((await (await fetch(p(`/acc/api/page?doc_id=${encodeURIComponent(e)}&page=1&classroom_id=${encodeURIComponent(g.classroomId)}`), { headers: { Authorization: `Bearer ${g.token}` } })).json()).pages_with_text || [])[0] || 1;
	} catch {}
	_() ? x({
		intent: "stage",
		kind: "reading",
		doc_id: e,
		filename: t,
		page: n
	}) : (g.localPage = n, g.stage = {
		...g.stage,
		kind: "reading",
		doc_id: e,
		filename: t,
		page: n
	}, w());
}
async function w() {
	let e = g.stage, t = m("stage");
	if (e.kind === "graph") return z();
	if (e.kind === "board") return P();
	if (e.kind === "idle" || !e.doc_id) {
		t.innerHTML = `<div class="empty">
      <p>Nothing on the board yet.</p>
      <p class="dim">${_() ? "Pick something from the shelf to present." : "Waiting for the presenter."}</p></div>`, m("stageTitle").textContent = "No material", m("pageNo").textContent = "";
		return;
	}
	if (g.loadedDoc !== e.doc_id) {
		let n = await (await fetch(p(`/acc/api/document?doc_id=${encodeURIComponent(e.doc_id)}&classroom_id=${encodeURIComponent(g.classroomId)}`), { headers: { Authorization: `Bearer ${g.token}` } })).json();
		g.loadedDoc = e.doc_id, g.doc = n, g.pagesWithText = n.pages_with_text || [], t.innerHTML = (n.sections || []).length ? T(n) : "<div class=\"empty\"><p>Nothing in this file could be indexed.</p>\n           <p class=\"dim\">Nothing in it can be cited, which is worth knowing\n           before the seminar.</p></div>", t.onscroll = te, A();
	}
	E(v(), !1), D(v()), x({
		intent: "posts",
		anchor_kind: "reading",
		anchor_id: e.doc_id
	});
}
function T(e) {
	let t = (e) => h(e).split(/\n\n+/).map((e) => `<p>${e}</p>`).join(""), n = null;
	return `<article class="page">${e.sections.map((e) => {
		let r = e.page === n ? "" : e.page;
		return n = e.page, `
    <section class="pg" data-page="${e.page}" data-chunk="${h(e.chunk_id)}">
      ${r ? `<span class="pgno" aria-hidden="true">${r}</span>` : ""}
      ${t(e.text)}
    </section>`;
	}).join("")}${e.truncated_after ? `<p class="dim tail">Showing up to page ${e.truncated_after} of ${e.pages}.
         The rest is indexed and searchable, just not laid out here.</p>` : ""}</article>`;
}
function E(e, t = !0) {
	let n = m("stage"), r = n.querySelector(`.pg[data-page="${e}"]`);
	if (!r) return;
	let i = r.getBoundingClientRect().top - n.getBoundingClientRect().top + n.scrollTop;
	n.scrollTo({
		top: Math.max(0, i - 8),
		behavior: t ? "smooth" : "auto"
	});
}
function D(e) {
	let t = g.doc;
	m("stageTitle").textContent = t ? `${t.filename || g.stage.filename} · ${t.pages} pages` : "", m("pageNo").textContent = e ? `p. ${e}` : "";
}
var O = null;
function te() {
	let e = m("stage"), t = e.getBoundingClientRect().top, n = v();
	for (let r of e.querySelectorAll(".pg")) r.getBoundingClientRect().top - t <= 80 && (n = Number(r.dataset.page));
	if (n !== g.shownPageCache) {
		if (g.shownPageCache = n, D(n), g.mode === "free" && !_()) {
			g.localPage = n;
			return;
		}
		_() && (clearTimeout(O), O = setTimeout(() => x({
			intent: "stage",
			...g.stage,
			page: n
		}), 400));
	}
}
var ne = 2e4, k = {
	visible: /* @__PURE__ */ new Map(),
	pending: /* @__PURE__ */ new Map(),
	timer: null,
	observer: null
};
function A() {
	k.observer?.disconnect(), k.visible.clear(), k.observer = new IntersectionObserver((e) => {
		let t = performance.now();
		for (let n of e) {
			let e = n.target.dataset.chunk;
			e && (n.isIntersecting ? k.visible.set(e, t) : j(e, t));
		}
	}, {
		root: m("stage"),
		threshold: .5
	});
	for (let e of m("stage").querySelectorAll(".pg[data-chunk]")) k.observer.observe(e);
	k.timer ||= setInterval(M, ne);
}
function j(e, t) {
	let n = k.visible.get(e);
	n !== void 0 && (k.visible.delete(e), k.pending.set(e, (k.pending.get(e) || 0) + (t - n) / 1e3));
}
function M() {
	let e = performance.now();
	for (let t of [...k.visible.keys()]) j(t, e), k.visible.set(t, e);
	let t = [...k.pending.entries()].map(([e, t]) => ({
		chunk_id: e,
		seconds: t,
		doc_id: g.loadedDoc
	}));
	k.pending.clear(), t.length && x({
		intent: "attention",
		session: g.session,
		seen: t
	});
}
document.addEventListener("visibilitychange", () => {
	document.hidden && (M(), k.visible.clear());
}), window.addEventListener("pagehide", M);
var N = 25;
async function P() {
	m("stageTitle").textContent = "Adventure", m("pageNo").textContent = "";
	let e = await R(`/acc/api/board?classroom_id=${encodeURIComponent(g.classroomId)}`);
	if (g.board = e, !e.domains.length) {
		m("stage").innerHTML = "<div class=\"empty\"><p>No adventure yet.</p>\n      <p class=\"dim\">Drop an exam guide on the shelf and the map builds itself from it.</p></div>";
		return;
	}
	g.episodes = r(e), g.episode = Math.min(g.episode || 0, g.episodes.length - 1), F();
}
async function F() {
	let e = g.episodes[g.episode], t = await R(`/acc/api/stops?classroom_id=${encodeURIComponent(g.classroomId)}&domain=${encodeURIComponent(e.name)}`);
	g.stops = t.stops, g.done = new Set(t.cleared);
	let n = (g.board.version_mismatch || []).length ? `<p class="warn">${h(g.board.version_mismatch.join(", "))} describes a
        different exam version to this map.</p>` : "";
	m("stage").innerHTML = `<div class="adv">
      <div class="scenery" style="background-image:url('${p("/acc/api/scenery/" + encodeURIComponent(e.name))}')"></div>
      ${n}
      ${s(e, g.stops, g.done)}
      ${c(g.episodes, g.episode)}
    </div>`;
	let r = m("stage").querySelector(".map");
	r && (r.scrollTop = Number(r.dataset.focus || 0)), m("stage").querySelectorAll(".node").forEach((e) => {
		e.onclick = () => {
			if (e.dataset.locked === "1") return Z("finish the one you are on first");
			re(e.dataset.objective);
		};
	});
	let i = m("epPrev"), a = m("epNext");
	i && (i.onclick = () => {
		g.episode--, F();
	}), a && (a.onclick = () => {
		g.episode++, F();
	});
}
async function re(e) {
	if (g.queue = (await R(`/acc/api/quests?classroom_id=${encodeURIComponent(g.classroomId)}&objective=${encodeURIComponent(e)}&limit=12`)).quests, g.sceneTotal = g.queue.length, g.sceneStep = -1, !g.queue.length) return Z("nothing left at that stop"), F();
	I();
}
function I() {
	let e = g.queue.shift();
	if (!e) return P();
	g.current = e, g.sceneStep += 1, g.tiles = l(e), g.picked = Array(g.tiles.slots).fill(""), g.asked = performance.now(), L();
}
function L() {
	m("stage").innerHTML = `<div class="adv">
      <div class="scenery" style="background-image:url('${p("/acc/api/scenery/" + encodeURIComponent(g.current.domain))}')"></div>
      <button class="exit" id="exitScene">✕</button>
      ${u(g.current, g.sceneStep, g.sceneTotal, g.tiles, g.picked)}
    </div>`, m("exitScene").onclick = () => P(), m("stage").querySelectorAll(".tile").forEach((e) => {
		e.onclick = () => {
			let t = g.picked.findIndex((e) => !e);
			t !== -1 && (g.picked[t] = e.dataset.word, L());
		};
	}), m("stage").querySelectorAll(".slot").forEach((e) => {
		e.onclick = () => {
			g.picked[Number(e.dataset.slot)] = "", L();
		};
	});
	let e = m("checkBtn");
	e && (e.onclick = ie);
}
function ie() {
	let e = g.picked.join(" ");
	g.lastChosen = e, g.pendingSeconds = (performance.now() - g.asked) / 1e3, m("checkBtn").disabled = !0, x({
		intent: "quest_answer",
		quest_id: g.current.quest_id,
		chosen: e,
		seconds: g.pendingSeconds
	});
}
async function ae(e) {
	let t = g.pendingSeconds || 0;
	g.streak = e.correct ? (g.streak || 0) + 1 : 0;
	let n = e.correct ? 2 + +(t < N) : 0, r = m("checkBtn");
	r && (r.classList.add(e.correct ? "right" : "wrong"), r.textContent = e.correct ? "Correct" : "Not this time"), e.correct && g.done?.add(g.current.objective_id);
	let i = await R(`/acc/api/source?classroom_id=${encodeURIComponent(g.classroomId)}&chunk_id=${encodeURIComponent(e.chunk_id || "")}`), a = m("teach");
	a && a.insertAdjacentHTML("beforeend", d(g.current, e, n, i));
	let o = m("nextScene");
	o && (o.onclick = I);
}
var R = async (e) => (await fetch(p(e), { headers: { Authorization: `Bearer ${g.token}` } })).json();
async function z() {
	m("stageTitle").textContent = "What the material is about", m("pageNo").textContent = "";
	let e = await (await fetch(p(`/acc/api/graph?classroom_id=${encodeURIComponent(g.classroomId)}`), { headers: { Authorization: `Bearer ${g.token}` } })).json();
	m("stage").innerHTML = e.nodes.length ? t(e) : "<div class=\"empty\"><p>No graph yet.</p>\n         <p class=\"dim\">Upload something and the room reads it into one.</p></div>";
}
var B = () => {
	let e = window.getSelection();
	return e ? e.toString().trim() : "";
}, V = () => {
	let e = window.getSelection();
	return !e || !e.rangeCount ? !1 : m("stage").contains(e.getRangeAt(0).commonAncestorContainer);
};
function H(e, t) {
	let n = m("selPill");
	n.style.left = `${Math.max(8, e)}px`, n.style.top = `${t}px`, n.hidden = !1;
}
var U = () => {
	m("selPill").hidden = !0;
};
function W(e) {
	let t = B();
	if (t) {
		x({
			intent: "explain",
			text: t,
			doc_id: g.stage.doc_id || "",
			page: v() || 0,
			private: e
		}), U();
		try {
			window.getSelection().removeAllRanges();
		} catch {}
	}
}
function G(e) {
	let t = m("stage");
	t.querySelectorAll("mark.sel").forEach((e) => e.replaceWith(...e.childNodes));
	let n = (e || "").trim().slice(0, 120).toLowerCase();
	if (n.length < 4) return;
	let r = document.createTreeWalker(t, NodeFilter.SHOW_TEXT), i;
	for (; i = r.nextNode();) {
		let e = i.textContent.toLowerCase().indexOf(n);
		if (e === -1) continue;
		let t = document.createRange();
		t.setStart(i, e), t.setEnd(i, e + n.length);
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
function K(e) {
	let t = m("posts");
	t.querySelector(".empty") && (t.innerHTML = ""), t.insertAdjacentHTML("beforeend", `<li class="post explain pending" id="pending">
      <span class="who">${h(e.by)} asked about a passage</span>
      <span class="quoted">${h(e.selection)}</span>
      <span class="what dim">thinking…</span></li>`), t.scrollTop = t.scrollHeight;
}
function q(e) {
	let t = m("pending"), n = e.failed ? `<span class="what dim">could not explain that: ${h(e.detail || "")}</span>` : `<span class="what">${h(e.answer)}</span>` + (e.citations || []).map((e) => `<span class="at">${h(e.filename)} p.${e.page}</span>`).join(""), r = `<li class="post explain">
      <span class="who">${h(e.by)} asked about a passage</span>
      <span class="quoted">${h(e.selection)}</span>${n}</li>`;
	t ? t.outerHTML = r : m("posts").insertAdjacentHTML("beforeend", r), m("posts").scrollTop = m("posts").scrollHeight;
}
function oe(e) {
	m("posts").innerHTML = e.length ? e.map(J).join("") : "<li class=\"empty dim\">No one has said anything about this yet.</li>", m("posts").scrollTop = m("posts").scrollHeight;
}
var J = (e) => `<li class="post">
    <span class="who">${h(e.member_name)}</span>
    ${e.page ? `<span class="at">p.${e.page}</span>` : ""}
    <span class="what">${h(e.text)}</span></li>`;
function se(e) {
	let t = m("posts");
	t.querySelector(".empty") && (t.innerHTML = ""), t.insertAdjacentHTML("beforeend", J(e)), t.scrollTop = t.scrollHeight;
}
async function Y() {
	let { documents: e } = await (await fetch(p(`/acc/api/documents?classroom_id=${encodeURIComponent(g.classroomId)}`), { headers: { Authorization: `Bearer ${g.token}` } })).json();
	m("shelf").innerHTML = e.length ? e.map((e) => `<li><button class="doc" data-doc="${h(e.doc_id)}"
        data-name="${h(e.filename)}" ${e.status === "ready" ? "" : "disabled"}>
        <span class="nm">${h(e.filename)}${g.sessionDocs.has(e.doc_id) ? "<span class=\"new\">new</span>" : ""}</span>
        <span class="meta dim">${e.status === "ready" ? `${e.pages} pages` : h(e.detail || e.status)}</span>
      </button></li>`).join("") : "<li class=\"empty dim\">No material yet. Drop a reading, or photograph one.</li>";
}
async function X(e) {
	let t = new FormData();
	t.append("file", e), t.append("classroom_id", g.classroomId), Z(`ingesting ${e.name}`);
	let n = await (await fetch(p("/acc/api/upload"), {
		method: "POST",
		headers: { Authorization: `Bearer ${g.token}` },
		body: t
	})).json();
	Z(n.detail || `${n.status}: ${n.chunks ?? 0} passages`), await Y();
}
var Z = (e) => {
	m("status").textContent = e;
};
function Q() {
	m("modeBtn").textContent = g.mode === "follow" ? "Following presenter" : "Reading freely", m("modeBtn").hidden = !_(), m("graphBtn").textContent = g.stage.kind === "graph" ? "← Text" : "Graph", m("boardBtn").textContent = g.stage.kind === "board" ? "← Text" : "Pathway", document.body.classList.toggle("is-leader", _());
}
function ce() {
	C(), Q(), Y();
}
function le() {
	m("stage").addEventListener("contextmenu", (e) => {
		if (!B() || !V()) return U();
		e.preventDefault(), H(e.clientX, e.clientY + 8);
	});
	let e = null;
	document.addEventListener("selectionchange", () => {
		clearTimeout(e), e = setTimeout(() => {
			if (!B() || !V()) return U();
			let e = window.getSelection().getRangeAt(0).getBoundingClientRect();
			!e.width && !e.height || H(e.left, e.bottom + 8);
		}, 350);
	}), document.addEventListener("pointerdown", (e) => {
		e.target.closest("#selPill") || U();
	}), m("explainBtn").onclick = () => W(!1), m("explainMeBtn").onclick = () => W(!0), m("boardBtn").onclick = () => {
		let e = g.stage.kind === "board" ? {
			...g.stage,
			kind: g.stage.doc_id ? "reading" : "idle"
		} : {
			...g.stage,
			kind: "board"
		};
		_() ? x({
			intent: "stage",
			...e
		}) : (g.stage = e, w());
	}, m("graphBtn").onclick = () => {
		let e = g.stage.kind === "graph" ? {
			...g.stage,
			kind: g.stage.doc_id ? "reading" : "idle"
		} : {
			...g.stage,
			kind: "graph"
		};
		_() ? x({
			intent: "stage",
			...e
		}) : (g.stage = e, w());
	}, m("modeBtn").onclick = () => x({
		intent: "mode",
		mode: g.mode === "follow" ? "free" : "follow"
	}), m("handBtn").onclick = (e) => {
		x({
			intent: "hand",
			raised: !!e.currentTarget.classList.toggle("on")
		});
	}, m("shelf").onclick = (e) => {
		let n = e.target.closest(".doc");
		n && (t(!1), ee(n.dataset.doc, n.dataset.name));
	};
	let t = (e) => document.body.classList.toggle("shelf-open", e);
	m("materialBtn").onclick = () => t(!document.body.classList.contains("shelf-open")), m("shelfClose").onclick = () => t(!1);
	let n = m("drop");
	n.onclick = () => m("file").click(), m("file").onchange = (e) => {
		e.target.files[0] && (X(e.target.files[0]), t(!1));
	}, n.ondragover = (e) => {
		e.preventDefault(), n.classList.add("over");
	}, n.ondragleave = () => n.classList.remove("over"), n.ondrop = (e) => {
		e.preventDefault(), n.classList.remove("over"), e.dataTransfer.files[0] && X(e.dataTransfer.files[0]);
	}, m("say").onkeydown = (e) => {
		if (e.key !== "Enter" || e.shiftKey) return;
		e.preventDefault();
		let t = e.target.value.trim();
		t && (x({
			intent: "post",
			anchor_kind: "reading",
			anchor_id: g.stage.doc_id || "",
			page: v() || 0,
			text: t
		}), e.target.value = "");
	};
}
async function $() {
	try {
		le(), await y(), b(), document.body.classList.remove("booting");
	} catch (e) {
		m("boot").innerHTML = `<div style="max-width:34rem;text-align:center">
         <p>Could not join the room.</p>
         <p style="color:#b5bac1;font-size:.82rem">${h(e && (e.stack || e.message) || e)}</p>
       </div>`;
	}
}
window.addEventListener("unhandledrejection", (e) => {
	document.body.classList.contains("booting") && (m("boot").textContent = `Could not join the room: ${e.reason?.message || e.reason}`);
}), $();
//#endregion
