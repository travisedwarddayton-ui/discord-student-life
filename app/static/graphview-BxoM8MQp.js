//#region src/graphview.js
var e = 40, t = (e) => String(e ?? "").replace(/[&<>"']/g, (e) => ({
	"&": "&amp;",
	"<": "&lt;",
	">": "&gt;",
	"\"": "&quot;",
	"'": "&#39;"
})[e]);
function n(e) {
	let n = e.nodes.slice(0, 40), i = new Set(n.map((e) => e.node_id)), a = e.edges.filter((e) => i.has(e.subject_id) && i.has(e.object_id)), o = r(n, a, 900, 620), s = (e) => {
		let n = o[e.subject_id], r = o[e.object_id];
		return `<line x1="${n.x}" y1="${n.y}" x2="${r.x}" y2="${r.y}" class="edge">
      <title>${t(e.predicate)} — ${t(e.quote || "")}</title></line>`;
	}, c = (e) => {
		let n = o[e.node_id], r = 5 + Math.min(11, e.mentions * 1.6);
		return `<g class="node k-${t(e.kind)}" transform="translate(${n.x},${n.y})">
      <circle r="${r}"><title>${t(e.label)} · ${t(e.kind)} · ${e.mentions} mentions</title></circle>
      <text y="${-r - 5}">${t(e.label.slice(0, 26))}</text></g>`;
	}, l = e.nodes.length - n.length;
	return `<div class="graphwrap">
    <svg viewBox="0 0 900 620" preserveAspectRatio="xMidYMid meet" role="img"
         aria-label="Knowledge graph of the uploaded material">
      <g class="edges">${a.map(s).join("")}</g>
      <g class="nodes">${n.map(c).join("")}</g>
    </svg>
    <p class="dim graphnote">${e.nodes.length} things, ${e.edges.length} connections${l > 0 ? `, showing the ${n.length} most mentioned` : ""}. Hover a line for the sentence it came from.</p>
  </div>`;
}
function r(e, t, n, r) {
	let i = {};
	e.forEach((t, a) => {
		let o = a / e.length * Math.PI * 2;
		i[t.node_id] = {
			x: n / 2 + Math.cos(o) * n * .32,
			y: r / 2 + Math.sin(o) * r * .32
		};
	});
	let a = t.map((e) => [i[e.subject_id], i[e.object_id]]);
	for (let t = 0; t < 220; t++) {
		let n = 1 - t / 220;
		for (let t = 0; t < e.length; t++) for (let r = t + 1; r < e.length; r++) {
			let a = i[e[t].node_id], o = i[e[r].node_id], s = o.x - a.x, c = o.y - a.y, l = Math.hypot(s, c) || .01;
			if (l < 150) {
				let e = (150 - l) / l * .5 * n;
				s *= e, c *= e, a.x -= s, a.y -= c, o.x += s, o.y += c;
			}
		}
		for (let [e, t] of a) {
			if (!e || !t) continue;
			let r = t.x - e.x, i = t.y - e.y, a = Math.hypot(r, i) || .01, o = (a - 110) / a * .06 * n;
			e.x += r * o, e.y += i * o, t.x -= r * o, t.y -= i * o;
		}
	}
	for (let t of e) {
		let e = i[t.node_id];
		e.x = Math.max(60, Math.min(n - 60, Math.round(e.x))), e.y = Math.max(30, Math.min(r - 24, Math.round(e.y)));
	}
	return i;
}
//#endregion
export { n, r, e as t };
