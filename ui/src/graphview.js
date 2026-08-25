// Drawing, separated from the room so it can be rendered and looked at
// without a Discord session. Pure: graph in, svg string out.
export const GRAPH_NODES = 40

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))

export function drawGraph(g) {
  const shown = g.nodes.slice(0, GRAPH_NODES)
  const keep = new Set(shown.map((n) => n.node_id))
  const edges = g.edges.filter((e) => keep.has(e.subject_id) && keep.has(e.object_id))
  const W = 900, H = 620
  const pos = layout(shown, edges, W, H)

  const line = (e) => {
    const a = pos[e.subject_id], b = pos[e.object_id]
    return `<line x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}" class="edge">
      <title>${esc(e.predicate)} — ${esc(e.quote || '')}</title></line>`
  }
  const dot = (n) => {
    const p = pos[n.node_id]
    const r = 5 + Math.min(11, n.mentions * 1.6)
    return `<g class="node k-${esc(n.kind)}" transform="translate(${p.x},${p.y})">
      <circle r="${r}"><title>${esc(n.label)} · ${esc(n.kind)} · ${n.mentions} mentions</title></circle>
      <text y="${-r - 5}">${esc(n.label.slice(0, 26))}</text></g>`
  }
  const hidden = g.nodes.length - shown.length
  return `<div class="graphwrap">
    <svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid meet" role="img"
         aria-label="Knowledge graph of the uploaded material">
      <g class="edges">${edges.map(line).join('')}</g>
      <g class="nodes">${shown.map(dot).join('')}</g>
    </svg>
    <p class="dim graphnote">${g.nodes.length} things, ${g.edges.length} connections${
      hidden > 0 ? `, showing the ${shown.length} most mentioned` : ''}. Hover a line for the sentence it came from.</p>
  </div>`
}


export // A small spring simulation, deterministic so the same material always draws
// the same picture and people can talk about "the cluster on the left".
function layout(nodes, edges, W, H) {
  const pos = {}
  nodes.forEach((n, i) => {
    const a = (i / nodes.length) * Math.PI * 2
    pos[n.node_id] = { x: W / 2 + Math.cos(a) * W * 0.32, y: H / 2 + Math.sin(a) * H * 0.32 }
  })
  const linked = edges.map((e) => [pos[e.subject_id], pos[e.object_id]])
  for (let step = 0; step < 220; step++) {
    const k = 1 - step / 220
    for (let i = 0; i < nodes.length; i++) {
      for (let j = i + 1; j < nodes.length; j++) {
        const a = pos[nodes[i].node_id], b = pos[nodes[j].node_id]
        let dx = b.x - a.x, dy = b.y - a.y
        let d = Math.hypot(dx, dy) || 0.01
        if (d < 150) {
          const push = ((150 - d) / d) * 0.5 * k
          dx *= push; dy *= push
          a.x -= dx; a.y -= dy; b.x += dx; b.y += dy
        }
      }
    }
    for (const [a, b] of linked) {
      if (!a || !b) continue
      const dx = b.x - a.x, dy = b.y - a.y
      const d = Math.hypot(dx, dy) || 0.01
      const pull = ((d - 110) / d) * 0.06 * k
      a.x += dx * pull; a.y += dy * pull; b.x -= dx * pull; b.y -= dy * pull
    }
  }
  for (const n of nodes) {
    const p = pos[n.node_id]
    p.x = Math.max(60, Math.min(W - 60, Math.round(p.x)))
    p.y = Math.max(30, Math.min(H - 24, Math.round(p.y)))
  }
  return pos
}
