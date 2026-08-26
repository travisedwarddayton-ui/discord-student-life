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
        <div id="verdictSlot"></div>
        ${f()}
      </aside>
    </div>`;
}
function d(e, t, r, i) {
	let a = i?.text || "", o = t.span || [0, 0], s = n(a.slice(Math.max(0, o[0] - 140), o[0])), c = n(a.slice(o[0], o[1])), l = n(a.slice(o[1], o[1] + 140)), u = (t.diagnosis || []).map((e) => `
        <div class="broke">
          <div class="brokestep">${n(e.says)}</div>
          <div class="brokeaxis">${n(e.chose)} &rarr; ${n(e.needed)}
            <span class="dim">on ${n(e.axis)}</span></div>
        </div>`).join("");
	return `<div class="card">
      <div class="verdictline ${t.correct ? "right" : "wrong"}">
        ${t.correct ? "Correct" : "Not this time"}</div>
      ${u}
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
function f() {
	return "<div class=\"askbox\">\n      <label class=\"where\" for=\"askInput\">Ask about the material</label>\n      <textarea id=\"askInput\" rows=\"2\"\n        placeholder=\"What is this actually for?\"></textarea>\n      <div id=\"askOut\" class=\"askout\"></div>\n    </div>";
}
function p(e) {
	if (e.failed) return `<div class="ans dim">Could not answer: ${n(e.detail || "")}</div>`;
	if (e.declined) return `<div class="ans dim">${n(e.answer)}</div>`;
	let t = (e.citations || []).map((e) => `<span class="cite">${n(e.filename)} p.${e.page}</span>`).join("");
	return `<div class="ans">${n(e.answer)}<div class="cites">${t}</div></div>`;
}
//#endregion
//#region src/classroom.js
var m = location.hostname.endsWith("discordsays.com"), h = (e) => m ? `/.proxy${e}` : e, g = (e) => document.getElementById(e), _ = (e) => String(e ?? "").replace(/[&<>"']/g, (e) => ({
	"&": "&amp;",
	"<": "&lt;",
	">": "&gt;",
	"\"": "&quot;",
	"'": "&#39;"
})[e]), v = {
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
	helped: !1,
	sessionDocs: /* @__PURE__ */ new Set()
}, y = () => v.me && v.me === v.leader, b = () => v.mode === "free" && v.localPage ? v.localPage : v.stage.page;
async function ee() {
	let t = await (await fetch(h("/acc/api/config"))).json();
	if (!t.client_id) throw Error("DISCORD_CLIENT_ID is not set on the server");
	let n = new e(t.client_id);
	await n.ready();
	let { code: r } = await n.commands.authorize({
		client_id: t.client_id,
		response_type: "code",
		state: "",
		prompt: "none",
		scope: ["identify"]
	}), { access_token: i } = await (await fetch(h("/acc/api/token"), {
		method: "POST",
		headers: { "Content-Type": "application/json" },
		body: JSON.stringify({ code: r })
	})).json();
	v.token = i, await n.commands.authenticate({ access_token: i }), v.classroomId = `${n.guildId || "dm"}:${n.channelId}`, v.session = new URLSearchParams(location.search).get("instance_id") || "dev";
}
function x() {
	let e = location.protocol === "https:" ? "wss" : "ws", t = new WebSocket(`${e}://${location.host}${h("/acc/ws/" + v.classroomId)}`);
	v.ws = t, t.onopen = () => {
		t.send(JSON.stringify({
			token: v.token,
			course_id: v.courseId
		})), Q("connected");
	}, t.onclose = () => {
		Q("reconnecting"), setTimeout(x, 2e3);
	}, t.onmessage = (e) => te(JSON.parse(e.data));
}
var S = (e) => v.ws?.readyState === 1 && v.ws.send(JSON.stringify(e));
function te(e) {
	switch (e.seq && e.seq > v.seq + 1 && e.event !== "snapshot" && S({ intent: "resync" }), e.seq && (v.seq = e.seq), e.event) {
		case "snapshot":
			v.me = e.you, v.leader = e.leader, v.mode = e.mode, v.stage = e.stage, v.roster = e.roster, v.courseId = e.course_id, v.sessionDocs = new Set(e.session_docs || []), le(), T();
			break;
		case "document":
			v.sessionDocs = new Set(e.session_docs || []), Q(`${e.document.filename} added`), X();
			break;
		case "explaining":
			J(e.selection), ae(e);
			break;
		case "explained":
			oe(e);
			break;
		case "asking":
			{
				let e = g("askOut");
				e && (e.innerHTML = "<div class=\"ans dim\">thinking…</div>");
			}
			break;
		case "answered":
			{
				let t = g("askOut");
				t && (t.innerHTML = p(e));
			}
			break;
		case "quest_marked":
			B(e);
			break;
		case "quest_progress":
			Q(`${e.by} ${e.correct ? "cleared one" : "missed one"}`);
			break;
		case "graph_progress":
			Q(e.state === "reading" ? `reading ${e.filename} into the graph` : e.state === "failed" ? `could not read ${e.filename || "that"}: ${e.detail || ""}` : `${e.filename}: ${e.nodes} things, ${e.edges} connections`), v.stage.kind === "graph" && e.state === "done" && T();
			break;
		case "roster":
			v.roster = e.roster, v.leader = e.leader, C(), $();
			break;
		case "stage":
			v.stage = e.stage, v.mode = e.mode, v.localPage = null, $(), e.stage.doc_id === v.loadedDoc && e.stage.kind === "reading" ? (e.stage.page !== v.shownPageCache && D(e.stage.page), O(e.stage.page)) : T();
			break;
		case "mode":
			v.mode = e.mode, v.stage = e.stage, $();
			break;
		case "post":
			ce(e.post);
			break;
		case "posts": se(e.posts);
	}
}
function C() {
	let e = g("faces");
	e.innerHTML = v.roster.map((e) => `
    <figure class="tile ${e.id === v.leader ? "leader" : ""}" data-id="${_(e.id)}">
      ${e.avatar ? `<img class="avatar" src="${_(e.avatar)}" alt="">` : `<div class="avatar initials">${_((e.name || "?")[0].toUpperCase())}</div>`}
      <figcaption>
        ${e.hand ? "<span class=\"hand\">✋</span>" : ""}
        <span class="nm">${_(e.name)}</span>
        ${e.id === v.leader ? "<span class=\"tag\">presenting</span>" : ""}
      </figcaption>
    </figure>`).join(""), g("count").textContent = `${v.roster.length} in the room`;
}
async function w(e, t) {
	v.loadedDoc = null;
	let n = 1;
	try {
		n = ((await (await fetch(h(`/acc/api/page?doc_id=${encodeURIComponent(e)}&page=1&classroom_id=${encodeURIComponent(v.classroomId)}`), { headers: { Authorization: `Bearer ${v.token}` } })).json()).pages_with_text || [])[0] || 1;
	} catch {}
	y() ? S({
		intent: "stage",
		kind: "reading",
		doc_id: e,
		filename: t,
		page: n
	}) : (v.localPage = n, v.stage = {
		...v.stage,
		kind: "reading",
		doc_id: e,
		filename: t,
		page: n
	}, T());
}
async function T() {
	let e = v.stage, t = g("stage");
	if (e.kind === "graph") return H();
	if (e.kind === "board") return I();
	if (e.kind === "idle" || !e.doc_id) {
		t.innerHTML = `<div class="empty">
      <p>Nothing on the board yet.</p>
      <p class="dim">${y() ? "Pick something from the shelf to present." : "Waiting for the presenter."}</p></div>`, g("stageTitle").textContent = "No material", g("pageNo").textContent = "";
		return;
	}
	if (v.loadedDoc !== e.doc_id) {
		let n = await (await fetch(h(`/acc/api/document?doc_id=${encodeURIComponent(e.doc_id)}&classroom_id=${encodeURIComponent(v.classroomId)}`), { headers: { Authorization: `Bearer ${v.token}` } })).json();
		v.loadedDoc = e.doc_id, v.doc = n, v.pagesWithText = n.pages_with_text || [], t.innerHTML = (n.sections || []).length ? E(n) : "<div class=\"empty\"><p>Nothing in this file could be indexed.</p>\n           <p class=\"dim\">Nothing in it can be cited, which is worth knowing\n           before the seminar.</p></div>", t.onscroll = A, ne();
	}
	D(b(), !1), O(b()), S({
		intent: "posts",
		anchor_kind: "reading",
		anchor_id: e.doc_id
	});
}
function E(e) {
	let t = (e) => _(e).split(/\n\n+/).map((e) => `<p>${e}</p>`).join(""), n = null;
	return `<article class="page">${e.sections.map((e) => {
		let r = e.page === n ? "" : e.page;
		return n = e.page, `
    <section class="pg" data-page="${e.page}" data-chunk="${_(e.chunk_id)}">
      ${r ? `<span class="pgno" aria-hidden="true">${r}</span>` : ""}
      ${t(e.text)}
    </section>`;
	}).join("")}${e.truncated_after ? `<p class="dim tail">Showing up to page ${e.truncated_after} of ${e.pages}.
         The rest is indexed and searchable, just not laid out here.</p>` : ""}</article>`;
}
function D(e, t = !0) {
	let n = g("stage"), r = n.querySelector(`.pg[data-page="${e}"]`);
	if (!r) return;
	let i = r.getBoundingClientRect().top - n.getBoundingClientRect().top + n.scrollTop;
	n.scrollTo({
		top: Math.max(0, i - 8),
		behavior: t ? "smooth" : "auto"
	});
}
function O(e) {
	let t = v.doc;
	g("stageTitle").textContent = t ? `${t.filename || v.stage.filename} · ${t.pages} pages` : "", g("pageNo").textContent = e ? `p. ${e}` : "";
}
var k = null;
function A() {
	let e = g("stage"), t = e.getBoundingClientRect().top, n = b();
	for (let r of e.querySelectorAll(".pg")) r.getBoundingClientRect().top - t <= 80 && (n = Number(r.dataset.page));
	if (n !== v.shownPageCache) {
		if (v.shownPageCache = n, O(n), v.mode === "free" && !y()) {
			v.localPage = n;
			return;
		}
		y() && (clearTimeout(k), k = setTimeout(() => S({
			intent: "stage",
			...v.stage,
			page: n
		}), 400));
	}
}
var j = 2e4, M = {
	visible: /* @__PURE__ */ new Map(),
	pending: /* @__PURE__ */ new Map(),
	timer: null,
	observer: null
};
function ne() {
	M.observer?.disconnect(), M.visible.clear(), M.observer = new IntersectionObserver((e) => {
		let t = performance.now();
		for (let n of e) {
			let e = n.target.dataset.chunk;
			e && (n.isIntersecting ? M.visible.set(e, t) : N(e, t));
		}
	}, {
		root: g("stage"),
		threshold: .5
	});
	for (let e of g("stage").querySelectorAll(".pg[data-chunk]")) M.observer.observe(e);
	M.timer ||= setInterval(P, j);
}
function N(e, t) {
	let n = M.visible.get(e);
	n !== void 0 && (M.visible.delete(e), M.pending.set(e, (M.pending.get(e) || 0) + (t - n) / 1e3));
}
function P() {
	let e = performance.now();
	for (let t of [...M.visible.keys()]) N(t, e), M.visible.set(t, e);
	let t = [...M.pending.entries()].map(([e, t]) => ({
		chunk_id: e,
		seconds: t,
		doc_id: v.loadedDoc
	}));
	M.pending.clear(), t.length && S({
		intent: "attention",
		session: v.session,
		seen: t
	});
}
document.addEventListener("visibilitychange", () => {
	document.hidden && (P(), M.visible.clear());
}), window.addEventListener("pagehide", P);
var F = 25;
async function I() {
	g("stageTitle").textContent = "Adventure", g("pageNo").textContent = "";
	let e = await V(`/acc/api/board?classroom_id=${encodeURIComponent(v.classroomId)}`);
	if (v.board = e, !e.domains.length) {
		g("stage").innerHTML = "<div class=\"empty\"><p>No adventure yet.</p>\n      <p class=\"dim\">Drop an exam guide on the shelf and the map builds itself from it.</p></div>";
		return;
	}
	v.episodes = r(e), v.episode = Math.min(v.episode || 0, v.episodes.length - 1), L();
}
async function L() {
	let e = v.episodes[v.episode], t = await V(`/acc/api/stops?classroom_id=${encodeURIComponent(v.classroomId)}&domain=${encodeURIComponent(e.name)}`);
	v.stops = t.stops, v.done = new Set(t.cleared);
	let n = (v.board.version_mismatch || []).length ? `<p class="warn">${_(v.board.version_mismatch.join(", "))} describes a
        different exam version to this map.</p>` : "";
	g("stage").innerHTML = `<div class="adv">
      <div class="scenery" style="background-image:url('${h("/acc/api/scenery/" + encodeURIComponent(e.name))}')"></div>
      ${n}
      ${s(e, v.stops, v.done)}
      ${c(v.episodes, v.episode)}
    </div>`;
	let r = g("stage").querySelector(".map");
	r && (r.scrollTop = Number(r.dataset.focus || 0)), g("stage").querySelectorAll(".node").forEach((e) => {
		e.onclick = () => {
			if (e.dataset.locked === "1") return Q("finish the one you are on first");
			re(e.dataset.objective);
		};
	});
	let i = g("epPrev"), a = g("epNext");
	i && (i.onclick = () => {
		v.episode--, L();
	}), a && (a.onclick = () => {
		v.episode++, L();
	});
}
async function re(e) {
	if (v.queue = (await V(`/acc/api/quests?classroom_id=${encodeURIComponent(v.classroomId)}&objective=${encodeURIComponent(e)}&limit=12`)).quests, v.sceneTotal = v.queue.length, v.sceneStep = -1, !v.queue.length) return Q("nothing left at that stop"), L();
	R();
}
function R() {
	let e = v.queue.shift();
	if (!e) return I();
	v.current = e, v.sceneStep += 1, v.tiles = l(e), v.helped = !1, v.picked = Array(v.tiles.slots).fill(""), v.asked = performance.now(), z();
}
function z() {
	g("stage").innerHTML = `<div class="adv">
      <div class="scenery" style="background-image:url('${h("/acc/api/scenery/" + encodeURIComponent(v.current.domain))}')"></div>
      <button class="exit" id="exitScene">✕</button>
      ${u(v.current, v.sceneStep, v.sceneTotal, v.tiles, v.picked)}
    </div>`, g("exitScene").onclick = () => I(), g("stage").querySelectorAll(".tile").forEach((e) => {
		e.onclick = () => {
			let t = v.picked.findIndex((e) => !e);
			t !== -1 && (v.picked[t] = e.dataset.word, z());
		};
	}), g("stage").querySelectorAll(".slot").forEach((e) => {
		e.onclick = () => {
			v.picked[Number(e.dataset.slot)] = "", z();
		};
	});
	let e = g("checkBtn");
	e && (e.onclick = ie);
	let t = g("askInput");
	t && (t.onkeydown = (e) => {
		if (e.key !== "Enter" || e.shiftKey) return;
		e.preventDefault();
		let t = e.target.value.trim();
		t && (v.helped = !0, S({
			intent: "ask",
			text: t
		}), e.target.value = "");
	});
}
function ie() {
	let e = v.picked.join(" ");
	v.lastChosen = e, v.pendingSeconds = (performance.now() - v.asked) / 1e3, g("checkBtn").disabled = !0, S({
		intent: "quest_answer",
		quest_id: v.current.quest_id,
		chosen: e,
		seconds: v.pendingSeconds,
		helped: !!v.helped
	});
}
async function B(e) {
	let t = v.pendingSeconds || 0;
	v.streak = e.correct ? (v.streak || 0) + 1 : 0;
	let n = e.correct ? 1 + +!e.helped + +(t < F) : 0, r = g("checkBtn");
	r && (r.classList.add(e.correct ? "right" : "wrong"), r.textContent = e.correct ? "Correct" : "Not this time"), e.correct && v.done?.add(v.current.objective_id);
	let i = await V(`/acc/api/source?classroom_id=${encodeURIComponent(v.classroomId)}&chunk_id=${encodeURIComponent(e.chunk_id || "")}`), a = g("verdictSlot") || g("teach");
	a && a.insertAdjacentHTML("beforeend", d(v.current, e, n, i) + (e.helped ? "<div class=\"helped\">You asked about this one, so it keeps two stars.</div>" : ""));
	let o = g("nextScene");
	o && (o.onclick = R);
}
var V = async (e) => (await fetch(h(e), { headers: { Authorization: `Bearer ${v.token}` } })).json();
async function H() {
	g("stageTitle").textContent = "What the material is about", g("pageNo").textContent = "";
	let e = await (await fetch(h(`/acc/api/graph?classroom_id=${encodeURIComponent(v.classroomId)}`), { headers: { Authorization: `Bearer ${v.token}` } })).json();
	g("stage").innerHTML = e.nodes.length ? t(e) : "<div class=\"empty\"><p>No graph yet.</p>\n         <p class=\"dim\">Upload something and the room reads it into one.</p></div>";
}
var U = () => {
	let e = window.getSelection();
	return e ? e.toString().trim() : "";
}, W = () => {
	let e = window.getSelection();
	return !e || !e.rangeCount ? !1 : g("stage").contains(e.getRangeAt(0).commonAncestorContainer);
};
function G(e, t) {
	let n = g("selPill");
	n.style.left = `${Math.max(8, e)}px`, n.style.top = `${t}px`, n.hidden = !1;
}
var K = () => {
	g("selPill").hidden = !0;
};
function q(e) {
	let t = U();
	if (t) {
		S({
			intent: "explain",
			text: t,
			doc_id: v.stage.doc_id || "",
			page: b() || 0,
			private: e
		}), K();
		try {
			window.getSelection().removeAllRanges();
		} catch {}
	}
}
function J(e) {
	let t = g("stage");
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
function ae(e) {
	let t = g("posts");
	t.querySelector(".empty") && (t.innerHTML = ""), t.insertAdjacentHTML("beforeend", `<li class="post explain pending" id="pending">
      <span class="who">${_(e.by)} asked about a passage</span>
      <span class="quoted">${_(e.selection)}</span>
      <span class="what dim">thinking…</span></li>`), t.scrollTop = t.scrollHeight;
}
function oe(e) {
	let t = g("pending"), n = e.failed ? `<span class="what dim">could not explain that: ${_(e.detail || "")}</span>` : `<span class="what">${_(e.answer)}</span>` + (e.citations || []).map((e) => `<span class="at">${_(e.filename)} p.${e.page}</span>`).join(""), r = `<li class="post explain">
      <span class="who">${_(e.by)} asked about a passage</span>
      <span class="quoted">${_(e.selection)}</span>${n}</li>`;
	t ? t.outerHTML = r : g("posts").insertAdjacentHTML("beforeend", r), g("posts").scrollTop = g("posts").scrollHeight;
}
function se(e) {
	g("posts").innerHTML = e.length ? e.map(Y).join("") : "<li class=\"empty dim\">No one has said anything about this yet.</li>", g("posts").scrollTop = g("posts").scrollHeight;
}
var Y = (e) => `<li class="post">
    <span class="who">${_(e.member_name)}</span>
    ${e.page ? `<span class="at">p.${e.page}</span>` : ""}
    <span class="what">${_(e.text)}</span></li>`;
function ce(e) {
	let t = g("posts");
	t.querySelector(".empty") && (t.innerHTML = ""), t.insertAdjacentHTML("beforeend", Y(e)), t.scrollTop = t.scrollHeight;
}
async function X() {
	let { documents: e } = await (await fetch(h(`/acc/api/documents?classroom_id=${encodeURIComponent(v.classroomId)}`), { headers: { Authorization: `Bearer ${v.token}` } })).json();
	g("shelf").innerHTML = e.length ? e.map((e) => `<li><button class="doc" data-doc="${_(e.doc_id)}"
        data-name="${_(e.filename)}" ${e.status === "ready" ? "" : "disabled"}>
        <span class="nm">${_(e.filename)}${v.sessionDocs.has(e.doc_id) ? "<span class=\"new\">new</span>" : ""}</span>
        <span class="meta dim">${e.status === "ready" ? `${e.pages} pages` : _(e.detail || e.status)}</span>
      </button></li>`).join("") : "<li class=\"empty dim\">No material yet. Drop a reading, or photograph one.</li>";
}
async function Z(e) {
	let t = new FormData();
	t.append("file", e), t.append("classroom_id", v.classroomId), Q(`ingesting ${e.name}`);
	let n = await (await fetch(h("/acc/api/upload"), {
		method: "POST",
		headers: { Authorization: `Bearer ${v.token}` },
		body: t
	})).json();
	Q(n.detail || `${n.status}: ${n.chunks ?? 0} passages`), await X();
}
var Q = (e) => {
	g("status").textContent = e;
};
function $() {
	g("modeBtn").textContent = v.mode === "follow" ? "Following presenter" : "Reading freely", g("modeBtn").hidden = !y(), g("graphBtn").textContent = v.stage.kind === "graph" ? "← Text" : "Graph", g("boardBtn").textContent = v.stage.kind === "board" ? "← Text" : "Pathway", document.body.classList.toggle("is-leader", y());
}
function le() {
	C(), $(), X();
}
function ue() {
	g("stage").addEventListener("contextmenu", (e) => {
		if (!U() || !W()) return K();
		e.preventDefault(), G(e.clientX, e.clientY + 8);
	});
	let e = null;
	document.addEventListener("selectionchange", () => {
		clearTimeout(e), e = setTimeout(() => {
			if (!U() || !W()) return K();
			let e = window.getSelection().getRangeAt(0).getBoundingClientRect();
			!e.width && !e.height || G(e.left, e.bottom + 8);
		}, 350);
	}), document.addEventListener("pointerdown", (e) => {
		e.target.closest("#selPill") || K();
	}), g("explainBtn").onclick = () => q(!1), g("explainMeBtn").onclick = () => q(!0), g("boardBtn").onclick = () => {
		let e = v.stage.kind === "board" ? {
			...v.stage,
			kind: v.stage.doc_id ? "reading" : "idle"
		} : {
			...v.stage,
			kind: "board"
		};
		y() ? S({
			intent: "stage",
			...e
		}) : (v.stage = e, T());
	}, g("graphBtn").onclick = () => {
		let e = v.stage.kind === "graph" ? {
			...v.stage,
			kind: v.stage.doc_id ? "reading" : "idle"
		} : {
			...v.stage,
			kind: "graph"
		};
		y() ? S({
			intent: "stage",
			...e
		}) : (v.stage = e, T());
	}, g("modeBtn").onclick = () => S({
		intent: "mode",
		mode: v.mode === "follow" ? "free" : "follow"
	}), g("handBtn").onclick = (e) => {
		S({
			intent: "hand",
			raised: !!e.currentTarget.classList.toggle("on")
		});
	}, g("shelf").onclick = (e) => {
		let n = e.target.closest(".doc");
		n && (t(!1), w(n.dataset.doc, n.dataset.name));
	};
	let t = (e) => document.body.classList.toggle("shelf-open", e);
	g("materialBtn").onclick = () => t(!document.body.classList.contains("shelf-open")), g("shelfClose").onclick = () => t(!1);
	let n = g("drop");
	n.onclick = () => g("file").click(), g("file").onchange = (e) => {
		e.target.files[0] && (Z(e.target.files[0]), t(!1));
	}, n.ondragover = (e) => {
		e.preventDefault(), n.classList.add("over");
	}, n.ondragleave = () => n.classList.remove("over"), n.ondrop = (e) => {
		e.preventDefault(), n.classList.remove("over"), e.dataTransfer.files[0] && Z(e.dataTransfer.files[0]);
	}, g("say").onkeydown = (e) => {
		if (e.key !== "Enter" || e.shiftKey) return;
		e.preventDefault();
		let t = e.target.value.trim();
		t && (S({
			intent: "post",
			anchor_kind: "reading",
			anchor_id: v.stage.doc_id || "",
			page: b() || 0,
			text: t
		}), e.target.value = "");
	};
}
async function de() {
	try {
		ue(), await ee(), x(), document.body.classList.remove("booting");
	} catch (e) {
		g("boot").innerHTML = `<div style="max-width:34rem;text-align:center">
         <p>Could not join the room.</p>
         <p style="color:#b5bac1;font-size:.82rem">${_(e && (e.stack || e.message) || e)}</p>
       </div>`;
	}
}
window.addEventListener("unhandledrejection", (e) => {
	document.body.classList.contains("booting") && (g("boot").textContent = `Could not join the room: ${e.reason?.message || e.reason}`);
}), de();
//#endregion
