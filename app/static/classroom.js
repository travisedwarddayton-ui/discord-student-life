//#region src/classroom.js
var e = location.hostname.endsWith("discordsays.com"), t = (t) => e ? `/.proxy${t}` : t, n = (e) => document.getElementById(e), r = (e) => String(e ?? "").replace(/[&<>"']/g, (e) => ({
	"&": "&amp;",
	"<": "&lt;",
	">": "&gt;",
	"\"": "&quot;",
	"'": "&#39;"
})[e]), i = {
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
	localPage: null
}, a = () => i.me && i.me === i.leader, o = () => i.mode === "free" && i.localPage ? i.localPage : i.stage.page;
function s() {
	let e = sessionStorage.getItem("acc.session");
	if (!e) throw Error("No Discord session in this tab. Open the classroom from the course pages inside the Activity rather than by its address.");
	let t = JSON.parse(e);
	i.token = t.token, i.classroomId = t.classroomId;
}
function c() {
	let e = location.protocol === "https:" ? "wss" : "ws", n = new WebSocket(`${e}://${location.host}${t("/acc/ws/" + i.classroomId)}`);
	i.ws = n, n.onopen = () => {
		n.send(JSON.stringify({
			token: i.token,
			course_id: i.courseId
		})), y("connected");
	}, n.onclose = () => {
		y("reconnecting"), setTimeout(c, 2e3);
	}, n.onmessage = (e) => u(JSON.parse(e.data));
}
var l = (e) => i.ws?.readyState === 1 && i.ws.send(JSON.stringify(e));
function u(e) {
	switch (e.seq && e.seq > i.seq + 1 && e.event !== "snapshot" && l({ intent: "resync" }), e.seq && (i.seq = e.seq), e.event) {
		case "snapshot":
			i.me = e.you, i.leader = e.leader, i.mode = e.mode, i.stage = e.stage, i.roster = e.roster, i.courseId = e.course_id, x(), f();
			break;
		case "roster":
			i.roster = e.roster, i.leader = e.leader, d(), b();
			break;
		case "stage":
			i.stage = e.stage, i.mode = e.mode, i.localPage = null, b(), f();
			break;
		case "mode":
			i.mode = e.mode, i.stage = e.stage, b();
			break;
		case "post":
			g(e.post);
			break;
		case "posts": m(e.posts);
	}
}
function d() {
	let e = n("faces");
	e.innerHTML = i.roster.map((e) => `
    <figure class="tile ${e.id === i.leader ? "leader" : ""}" data-id="${r(e.id)}">
      ${e.avatar ? `<img class="avatar" src="${r(e.avatar)}" alt="">` : `<div class="avatar initials">${r((e.name || "?")[0].toUpperCase())}</div>`}
      <figcaption>
        ${e.hand ? "<span class=\"hand\">✋</span>" : ""}
        <span class="nm">${r(e.name)}</span>
        ${e.id === i.leader ? "<span class=\"tag\">presenting</span>" : ""}
      </figcaption>
    </figure>`).join(""), n("count").textContent = `${i.roster.length} in the room`;
}
async function f() {
	let e = i.stage, s = n("stage");
	if (e.kind === "idle" || !e.doc_id) {
		s.innerHTML = `<div class="empty">
      <p>Nothing on the board yet.</p>
      <p class="dim">${a() ? "Pick something from the shelf to present." : "Waiting for the presenter."}</p></div>`, n("stageTitle").textContent = "No material";
		return;
	}
	let c = o(), u = t(`/acc/api/page?doc_id=${encodeURIComponent(e.doc_id)}&page=${c}&classroom_id=${encodeURIComponent(i.classroomId)}`), d = await (await fetch(u, { headers: { Authorization: `Bearer ${i.token}` } })).json();
	n("stageTitle").textContent = `${d.filename || e.filename} · page ${d.page} of ${d.pages}`, s.innerHTML = d.text ? `<article class="page">${r(d.text).replace(/\n\n+/g, "</p><p>").replace(/^/, "<p>") + "</p>"}</article>` : "<div class=\"empty\"><p>This page has no indexed text.</p>\n         <p class=\"dim\">Nothing on it can be cited, which is worth knowing before the seminar.</p></div>", n("pageNo").textContent = `${d.page} / ${d.pages}`, l({
		intent: "posts",
		anchor_kind: "reading",
		anchor_id: e.doc_id
	});
}
function p(e) {
	let t = Math.max(1, o() + e);
	if (i.mode === "free" && !a()) {
		i.localPage = t, f();
		return;
	}
	a() && l({
		intent: "stage",
		...i.stage,
		page: t
	});
}
function m(e) {
	n("posts").innerHTML = e.length ? e.map(h).join("") : "<li class=\"empty dim\">No one has said anything about this yet.</li>", n("posts").scrollTop = n("posts").scrollHeight;
}
var h = (e) => `<li class="post">
    <span class="who">${r(e.member_name)}</span>
    ${e.page ? `<span class="at">p.${e.page}</span>` : ""}
    <span class="what">${r(e.text)}</span></li>`;
function g(e) {
	let t = n("posts");
	t.querySelector(".empty") && (t.innerHTML = ""), t.insertAdjacentHTML("beforeend", h(e)), t.scrollTop = t.scrollHeight;
}
async function _() {
	let { documents: e } = await (await fetch(t(`/acc/api/documents?classroom_id=${encodeURIComponent(i.classroomId)}`), { headers: { Authorization: `Bearer ${i.token}` } })).json();
	n("shelf").innerHTML = e.length ? e.map((e) => `<li><button class="doc" data-doc="${r(e.doc_id)}"
        data-name="${r(e.filename)}" ${e.status === "ready" ? "" : "disabled"}>
        <span class="nm">${r(e.filename)}</span>
        <span class="meta dim">${e.status === "ready" ? `${e.pages} pages` : r(e.detail || e.status)}</span>
      </button></li>`).join("") : "<li class=\"empty dim\">No material yet. Drop a reading, or photograph one.</li>";
}
async function v(e) {
	let n = new FormData();
	n.append("file", e), n.append("classroom_id", i.classroomId), y(`ingesting ${e.name}`);
	let r = await (await fetch(t("/acc/api/upload"), {
		method: "POST",
		headers: { Authorization: `Bearer ${i.token}` },
		body: n
	})).json();
	y(r.detail || `${r.status}: ${r.chunks ?? 0} passages`), await _();
}
var y = (e) => {
	n("status").textContent = e;
};
function b() {
	n("modeBtn").textContent = i.mode === "follow" ? "Following presenter" : "Reading freely", n("modeBtn").hidden = !a(), n("prev").disabled = n("next").disabled = i.stage.kind === "idle", document.body.classList.toggle("is-leader", a());
}
function x() {
	d(), b(), _();
}
function S() {
	n("prev").onclick = () => p(-1), n("next").onclick = () => p(1), n("modeBtn").onclick = () => l({
		intent: "mode",
		mode: i.mode === "follow" ? "free" : "follow"
	}), n("handBtn").onclick = (e) => {
		l({
			intent: "hand",
			raised: !!e.currentTarget.classList.toggle("on")
		});
	}, n("shelf").onclick = (e) => {
		let t = e.target.closest(".doc");
		if (t) {
			if (!a()) {
				i.localPage = 1, i.stage = {
					...i.stage,
					kind: "reading",
					doc_id: t.dataset.doc,
					filename: t.dataset.name,
					page: 1
				}, f();
				return;
			}
			l({
				intent: "stage",
				kind: "reading",
				doc_id: t.dataset.doc,
				filename: t.dataset.name,
				page: 1
			});
		}
	};
	let e = n("drop");
	e.onclick = () => n("file").click(), n("file").onchange = (e) => e.target.files[0] && v(e.target.files[0]), e.ondragover = (t) => {
		t.preventDefault(), e.classList.add("over");
	}, e.ondragleave = () => e.classList.remove("over"), e.ondrop = (t) => {
		t.preventDefault(), e.classList.remove("over"), t.dataTransfer.files[0] && v(t.dataTransfer.files[0]);
	}, n("say").onkeydown = (e) => {
		if (e.key !== "Enter" || e.shiftKey) return;
		e.preventDefault();
		let t = e.target.value.trim();
		t && (l({
			intent: "post",
			anchor_kind: "reading",
			anchor_id: i.stage.doc_id || "",
			page: o() || 0,
			text: t
		}), e.target.value = "");
	};
}
async function C() {
	try {
		S(), s(), c(), document.body.classList.remove("booting");
	} catch (e) {
		n("boot").innerHTML = `<div style="max-width:34rem;text-align:center">
         <p>Could not join the room.</p>
         <p style="color:#b5bac1;font-size:.82rem">${r(e && (e.stack || e.message) || e)}</p>
       </div>`;
	}
}
window.addEventListener("unhandledrejection", (e) => {
	document.body.classList.contains("booting") && (n("boot").textContent = `Could not join the room: ${e.reason?.message || e.reason}`);
}), C();
//#endregion
