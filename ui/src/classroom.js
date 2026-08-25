import { DiscordSDK } from '@discord/embedded-app-sdk'
import { drawGraph } from './graphview.js'
import * as adv from './adventure.js'

// Inside the iframe every request carries the /.proxy prefix, which Discord
// strips before it reaches the service. Outside Discord it must be absent, so
// the same bundle runs in a plain browser for local testing.
const inDiscord = location.hostname.endsWith('discordsays.com')
const api = (p) => (inDiscord ? `/.proxy${p}` : p)
const $ = (id) => document.getElementById(id)
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))

const state = {
  token: null, me: null, classroomId: null, courseId: '',
  leader: '', mode: 'follow', stage: { kind: 'idle' }, roster: [],
  seq: 0, ws: null, localPage: null, sessionDocs: new Set(),
  loadedDoc: null, doc: null, pagesWithText: [], shownPageCache: 0, session: '',
  board: null, queue: [], current: null, asked: 0, streak: 0, lastChosen: '',
  episodes: [], episode: 0, stops: [], done: new Set(), tiles: null,
  picked: [], sceneStep: 0, sceneTotal: 0, helped: false, sessionDocs: new Set(),
}

const isLeader = () => state.me && state.me === state.leader
// In follow mode the stage is the room's. In free mode a student reads at their
// own pace, which is the same stage object with a local page override.
const shownPage = () =>
  state.mode === 'free' && state.localPage ? state.localPage : state.stage.page

// --- connect -----------------------------------------------------------------

// The room is the Activity's launch URL, which is the only page the SDK can
// complete its handshake from: it reads frame_id and instance_id out of
// location.search, and any navigation away from the launch URL drops them and
// leaves the SDK hanging with no error.
async function connect() {
  const cfg = await (await fetch(api('/acc/api/config'))).json()
  if (!cfg.client_id) throw new Error('DISCORD_CLIENT_ID is not set on the server')

  const sdk = new DiscordSDK(cfg.client_id)
  await sdk.ready()
  const { code } = await sdk.commands.authorize({
    client_id: cfg.client_id, response_type: 'code', state: '', prompt: 'none',
    scope: ['identify'],
  })
  const { access_token } = await (await fetch(api('/acc/api/token'), {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ code }),
  })).json()
  state.token = access_token
  await sdk.commands.authenticate({ access_token })

  // The room is the channel. instance_id changes on every launch and could
  // never identify the room itself.
  state.classroomId = `${sdk.guildId || 'dm'}:${sdk.channelId}`
  // instance_id names this launch, which is exactly what a session is.
  state.session = new URLSearchParams(location.search).get('instance_id') || 'dev'
}

function openSocket() {
  const scheme = location.protocol === 'https:' ? 'wss' : 'ws'
  const ws = new WebSocket(`${scheme}://${location.host}${api('/acc/ws/' + state.classroomId)}`)
  state.ws = ws
  ws.onopen = () => {
    ws.send(JSON.stringify({ token: state.token, course_id: state.courseId }))
    setStatus('connected')
  }
  ws.onclose = () => {
    setStatus('reconnecting')
    setTimeout(openSocket, 2000)
  }
  ws.onmessage = (e) => onEvent(JSON.parse(e.data))
}

const send = (msg) => state.ws?.readyState === 1 && state.ws.send(JSON.stringify(msg))

function onEvent(m) {
  // A gap means this client missed something. Ask for the truth rather than
  // painting a room that has moved on.
  if (m.seq && m.seq > state.seq + 1 && m.event !== 'snapshot') send({ intent: 'resync' })
  if (m.seq) state.seq = m.seq

  switch (m.event) {
    case 'snapshot':
      state.me = m.you; state.leader = m.leader; state.mode = m.mode
      state.stage = m.stage; state.roster = m.roster; state.courseId = m.course_id
      state.sessionDocs = new Set(m.session_docs || [])
      renderAll(); loadStage(); break
    case 'document':
      // Someone else uploaded. Everyone's shelf updates without a refresh,
      // which is the whole point of doing this in a room.
      state.sessionDocs = new Set(m.session_docs || [])
      setStatus(`${m.document.filename} added`)
      loadShelf(); break
    case 'explaining':
      // Everyone sees the passage light up and who asked, before the answer
      // exists. Waiting together is part of the point.
      highlight(m.selection)
      pendingExplain(m)
      break
    case 'explained':
      resolveExplain(m)
      break
    case 'asking':
      { const o = $('askOut'); if (o) o.innerHTML = '<div class="ans dim">thinking…</div>' }
      break
    case 'answered':
      { const o = $('askOut'); if (o) o.innerHTML = adv.drawAnswer(m) }
      break
    case 'quest_marked':
      marked(m); break
    case 'quest_progress':
      setStatus(`${m.by} ${m.correct ? 'cleared one' : 'missed one'}`); break
    case 'graph_progress':
      setStatus(m.state === 'reading' ? `reading ${m.filename} into the graph`
        : m.state === 'failed' ? `could not read ${m.filename || 'that'}: ${m.detail || ''}`
        : `${m.filename}: ${m.nodes} things, ${m.edges} connections`)
      if (state.stage.kind === 'graph' && m.state === 'done') loadStage()
      break
    case 'roster':
      state.roster = m.roster; state.leader = m.leader; renderRoster(); renderBar(); break
    case 'stage':
      state.stage = m.stage; state.mode = m.mode; state.localPage = null
      renderBar()
      // The presenter scrolling should move followers, not reload their view.
      if (m.stage.doc_id === state.loadedDoc && m.stage.kind === 'reading') {
        if (m.stage.page !== state.shownPageCache) scrollToPage(m.stage.page)
        markPage(m.stage.page)
      } else loadStage()
      break
    case 'mode':
      state.mode = m.mode; state.stage = m.stage; renderBar(); break
    case 'post':
      appendPost(m.post); break
    case 'posts':
      renderPosts(m.posts); break
  }
}

// --- faces -------------------------------------------------------------------

function renderRoster() {
  const grid = $('faces')
  grid.innerHTML = state.roster.map((p) => `
    <figure class="tile ${p.id === state.leader ? 'leader' : ''}" data-id="${esc(p.id)}">
      ${p.avatar ? `<img class="avatar" src="${esc(p.avatar)}" alt="">`
                 : `<div class="avatar initials">${esc((p.name || '?')[0].toUpperCase())}</div>`}
      <figcaption>
        ${p.hand ? '<span class="hand">✋</span>' : ''}
        <span class="nm">${esc(p.name)}</span>
        ${p.id === state.leader ? '<span class="tag">presenting</span>' : ''}
      </figcaption>
    </figure>`).join('')
  $('count').textContent = `${state.roster.length} in the room`
}

// --- the stage ---------------------------------------------------------------

/** Open a document at its first page that has text, so nobody lands on a title
 *  page and concludes the upload failed. */
async function openDocument(docId, filename) {
  state.loadedDoc = null
  let page = 1
  try {
    const r = await fetch(
      api(`/acc/api/page?doc_id=${encodeURIComponent(docId)}&page=1` +
          `&classroom_id=${encodeURIComponent(state.classroomId)}`),
      { headers: { Authorization: `Bearer ${state.token}` } })
    page = ((await r.json()).pages_with_text || [])[0] || 1
  } catch (e) { /* fall back to page 1 */ }

  if (isLeader()) send({ intent: 'stage', kind: 'reading', doc_id: docId, filename, page })
  else {
    state.localPage = page
    state.stage = { ...state.stage, kind: 'reading', doc_id: docId, filename, page }
    loadStage()
  }
}

async function loadStage() {
  const s = state.stage
  const stage = $('stage')
  if (s.kind === 'graph') return loadGraph()
  if (s.kind === 'board') return loadBoard()
  if (s.kind === 'idle' || !s.doc_id) {
    stage.innerHTML = `<div class="empty">
      <p>Nothing on the board yet.</p>
      <p class="dim">${isLeader() ? 'Pick something from the shelf to present.'
                                  : 'Waiting for the presenter.'}</p></div>`
    $('stageTitle').textContent = 'No material'
    $('pageNo').textContent = ''
    return
  }

  // Fetched once per document, then scrolled. Re-fetching on every page turn
  // is what made this feel like a slideshow.
  if (state.loadedDoc !== s.doc_id) {
    const r = await fetch(
      api(`/acc/api/document?doc_id=${encodeURIComponent(s.doc_id)}` +
          `&classroom_id=${encodeURIComponent(state.classroomId)}`),
      { headers: { Authorization: `Bearer ${state.token}` } })
    const d = await r.json()
    state.loadedDoc = s.doc_id
    state.doc = d
    state.pagesWithText = d.pages_with_text || []
    stage.innerHTML = (d.sections || []).length ? renderDoc(d)
      : `<div class="empty"><p>Nothing in this file could be indexed.</p>
           <p class="dim">Nothing in it can be cited, which is worth knowing
           before the seminar.</p></div>`
    stage.onscroll = onStageScroll
    watchAttention()
  }
  scrollToPage(shownPage(), false)
  markPage(shownPage())
  send({ intent: 'posts', anchor_kind: 'reading', anchor_id: s.doc_id })
}

function renderDoc(d) {
  const para = (t) => esc(t).split(/\n\n+/).map((x) => `<p>${x}</p>`).join('')
  // One section per chunk, because that is the grain attention is recorded at
  // and the grain a citation resolves to. The page number is shown only when
  // it changes, so the margin stays a page marker rather than a ruler.
  let lastPage = null
  const body = d.sections.map((sec) => {
    const label = sec.page !== lastPage ? sec.page : ''
    lastPage = sec.page
    return `
    <section class="pg" data-page="${sec.page}" data-chunk="${esc(sec.chunk_id)}">
      ${label ? `<span class="pgno" aria-hidden="true">${label}</span>` : ''}
      ${para(sec.text)}
    </section>`
  }).join('')
  const note = d.truncated_after
    ? `<p class="dim tail">Showing up to page ${d.truncated_after} of ${d.pages}.
         The rest is indexed and searchable, just not laid out here.</p>`
    : ''
  return `<article class="page">${body}${note}</article>`
}

function scrollToPage(page, smooth = true) {
  const stage = $('stage')
  const el = stage.querySelector(`.pg[data-page="${page}"]`)
  if (!el) return
  // This pane and nothing else. scrollIntoView walks up to the nearest
  // scrollable ancestor, which inside an iframe is the document, and that is
  // what dragged the whole room down the screen.
  const top = el.getBoundingClientRect().top
    - stage.getBoundingClientRect().top + stage.scrollTop
  stage.scrollTo({ top: Math.max(0, top - 8), behavior: smooth ? 'smooth' : 'auto' })
}

function markPage(page) {
  const d = state.doc
  $('stageTitle').textContent = d
    ? `${d.filename || state.stage.filename} · ${d.pages} pages` : ''
  $('pageNo').textContent = page ? `p. ${page}` : ''
}

/** Which page is at the top of the view. If this client is presenting, the
 *  room follows the scroll rather than a page number. */
let scrollTimer = null
function onStageScroll() {
  const stage = $('stage')
  const top = stage.getBoundingClientRect().top
  let current = shownPage()
  for (const sec of stage.querySelectorAll('.pg')) {
    if (sec.getBoundingClientRect().top - top <= 80) current = Number(sec.dataset.page)
  }
  if (current === state.shownPageCache) return
  state.shownPageCache = current
  markPage(current)
  if (state.mode === 'free' && !isLeader()) { state.localPage = current; return }
  if (!isLeader()) return
  clearTimeout(scrollTimer)
  scrollTimer = setTimeout(
    () => send({ intent: 'stage', ...state.stage, page: current }), 400)
}

// --- attention ---------------------------------------------------------------
// The only durable record of where a session's attention went. Everything else
// about a session dies when the last person leaves.

const FLUSH_EVERY_MS = 20000
const attention = { visible: new Map(), pending: new Map(), timer: null, observer: null }

function watchAttention() {
  attention.observer?.disconnect()
  attention.visible.clear()
  // Half the block in view, which is the difference between reading it and
  // scrolling past it on the way somewhere else.
  attention.observer = new IntersectionObserver((entries) => {
    const now = performance.now()
    for (const e of entries) {
      const id = e.target.dataset.chunk
      if (!id) continue
      if (e.isIntersecting) attention.visible.set(id, now)
      else settle(id, now)
    }
  }, { root: $('stage'), threshold: 0.5 })
  for (const sec of $('stage').querySelectorAll('.pg[data-chunk]')) {
    attention.observer.observe(sec)
  }
  if (!attention.timer) attention.timer = setInterval(flushAttention, FLUSH_EVERY_MS)
}

function settle(id, now) {
  const since = attention.visible.get(id)
  if (since === undefined) return
  attention.visible.delete(id)
  attention.pending.set(id, (attention.pending.get(id) || 0) + (now - since) / 1000)
}

function flushAttention() {
  const now = performance.now()
  // Bank what is still on screen without stopping its clock.
  for (const id of [...attention.visible.keys()]) {
    settle(id, now)
    attention.visible.set(id, now)
  }
  const seen = [...attention.pending.entries()]
    .map(([chunk_id, seconds]) => ({ chunk_id, seconds, doc_id: state.loadedDoc }))
  attention.pending.clear()
  if (seen.length) send({ intent: 'attention', session: state.session, seen })
}

// A tab that is hidden is not being read. Bank and stop rather than counting
// the time someone spent in another window.
document.addEventListener('visibilitychange', () => {
  if (document.hidden) { flushAttention(); attention.visible.clear() }
})
window.addEventListener('pagehide', flushAttention)

// --- the adventure --------------------------------------------------------
// A map you move through and scenes you play, rather than a progress bar with
// questions attached. The shape is Langly's; the content is whatever exam
// guide the room uploaded.

const FIRST_TRY_SECONDS = 25

async function loadBoard() {
  $('stageTitle').textContent = 'Adventure'
  $('pageNo').textContent = ''
  const b = await getJSON(`/acc/api/board?classroom_id=${encodeURIComponent(state.classroomId)}`)
  state.board = b
  if (!b.domains.length) {
    $('stage').innerHTML = `<div class="empty"><p>No adventure yet.</p>
      <p class="dim">Drop an exam guide on the shelf and the map builds itself from it.</p></div>`
    return
  }
  state.episodes = adv.seasons(b)
  state.episode = Math.min(state.episode || 0, state.episodes.length - 1)
  drawEpisode()
}

async function drawEpisode() {
  const ep = state.episodes[state.episode]
  const r = await getJSON(`/acc/api/stops?classroom_id=${
    encodeURIComponent(state.classroomId)}&domain=${encodeURIComponent(ep.name)}`)
  state.stops = r.stops
  state.done = new Set(r.cleared)
  const warn = (state.board.version_mismatch || []).length
    ? `<p class="warn">${esc(state.board.version_mismatch.join(', '))} describes a
        different exam version to this map.</p>` : ''
  $('stage').innerHTML = `<div class="adv">
      <div class="scenery" style="background-image:url('${api('/acc/api/scenery/' +
        encodeURIComponent(ep.name))}')"></div>
      ${warn}
      ${adv.drawMap(ep, state.stops, state.done)}
      ${adv.seasonBar(state.episodes, state.episode)}
    </div>`
  // Land on the stop you are on. Scrolling to the top of a path is how you
  // show someone everything they have not unlocked.
  const map = $('stage').querySelector('.map')
  if (map) map.scrollTop = Number(map.dataset.focus || 0)
  $('stage').querySelectorAll('.node').forEach((n) => {
    n.onclick = () => {
      if (n.dataset.locked === '1') return setStatus('finish the one you are on first')
      startStop(n.dataset.objective)
    }
  })
  const prev = $('epPrev'), next = $('epNext')
  if (prev) prev.onclick = () => { state.episode--; drawEpisode() }
  if (next) next.onclick = () => { state.episode++; drawEpisode() }
}

async function startStop(objectiveId) {
  const r = await getJSON(`/acc/api/quests?classroom_id=${
    encodeURIComponent(state.classroomId)}&objective=${encodeURIComponent(objectiveId)}&limit=12`)
  state.queue = r.quests
  state.sceneTotal = state.queue.length
  state.sceneStep = -1
  if (!state.queue.length) { setStatus('nothing left at that stop'); return drawEpisode() }
  nextScene()
}

function nextScene() {
  const q = state.queue.shift()
  if (!q) return loadBoard()
  state.current = q
  state.sceneStep += 1
  state.tiles = adv.tilesFor(q)
  state.helped = false
  state.picked = new Array(state.tiles.slots).fill('')
  state.asked = performance.now()
  paintScene()
}

function paintScene() {
  $('stage').innerHTML = `<div class="adv">
      <div class="scenery" style="background-image:url('${api('/acc/api/scenery/' +
        encodeURIComponent(state.current.domain))}')"></div>
      <button class="exit" id="exitScene">✕</button>
      ${adv.drawScene(state.current, state.sceneStep, state.sceneTotal,
                      state.tiles, state.picked)}
    </div>`
  $('exitScene').onclick = () => loadBoard()
  $('stage').querySelectorAll('.tile').forEach((t) => {
    t.onclick = () => {
      const at = state.picked.findIndex((p) => !p)
      if (at === -1) return
      state.picked[at] = t.dataset.word
      paintScene()
    }
  })
  $('stage').querySelectorAll('.slot').forEach((sl) => {
    sl.onclick = () => { state.picked[Number(sl.dataset.slot)] = ''; paintScene() }
  })
  const check = $('checkBtn')
  if (check) check.onclick = submitScene
  const ask = $('askInput')
  if (ask) ask.onkeydown = (e) => {
    if (e.key !== 'Enter' || e.shiftKey) return
    e.preventDefault()
    const q = e.target.value.trim()
    if (!q) return
    // Asking is allowed on the question in front of you, and is recorded.
    state.helped = true
    send({ intent: 'ask', text: q })
    e.target.value = ''
  }
}

function submitScene() {
  const chosen = state.picked.join(' ')
  state.lastChosen = chosen
  state.pendingSeconds = (performance.now() - state.asked) / 1000
  $('checkBtn').disabled = true
  send({ intent: 'quest_answer', quest_id: state.current.quest_id,
         chosen, seconds: state.pendingSeconds, helped: !!state.helped })
}

async function marked(m) {
  const seconds = state.pendingSeconds || 0
  state.streak = m.correct ? (state.streak || 0) + 1 : 0
  // Cleared it, did it unaided, did it quickly.
  const stars = m.correct
    ? 1 + (m.helped ? 0 : 1) + (seconds < FIRST_TRY_SECONDS ? 1 : 0) : 0
  const check = $('checkBtn')
  if (check) {
    check.classList.add(m.correct ? 'right' : 'wrong')
    check.textContent = m.correct ? 'Correct' : 'Not this time'
  }
  if (m.correct) state.done?.add(state.current.objective_id)
  const source = await getJSON(`/acc/api/source?classroom_id=${
    encodeURIComponent(state.classroomId)}&chunk_id=${encodeURIComponent(m.chunk_id || '')}`)
  const slot = $('verdictSlot') || $('teach')
  if (slot) slot.insertAdjacentHTML('beforeend',
    adv.drawVerdict(state.current, m, stars, source)
    + (m.helped ? '<div class="helped">You asked about this one, so it keeps two stars.</div>' : ''))
  const next = $('nextScene')
  if (next) next.onclick = nextScene
}

const getJSON = async (path) => (await fetch(api(path), {
  headers: { Authorization: `Bearer ${state.token}` } })).json()

// --- the graph ---------------------------------------------------------------

async function loadGraph() {
  $('stageTitle').textContent = 'What the material is about'
  $('pageNo').textContent = ''
  const r = await fetch(
    api(`/acc/api/graph?classroom_id=${encodeURIComponent(state.classroomId)}`),
    { headers: { Authorization: `Bearer ${state.token}` } })
  const g = await r.json()
  $('stage').innerHTML = g.nodes.length
    ? drawGraph(g)
    : `<div class="empty"><p>No graph yet.</p>
         <p class="dim">Upload something and the room reads it into one.</p></div>`
}


// --- select and explain ------------------------------------------------------
// Ported from the NYU study reader's selection menu, over our extracted text
// rather than over pdf.js, so it works the same on a pdf, a photographed page
// that came in through ocr, and a text file with an unfamiliar extension.

const selectedText = () => {
  const s = window.getSelection()
  return s ? s.toString().trim() : ''
}

const selectionInStage = () => {
  const s = window.getSelection()
  if (!s || !s.rangeCount) return false
  return $('stage').contains(s.getRangeAt(0).commonAncestorContainer)
}

function showPill(x, y) {
  const pill = $('selPill')
  pill.style.left = `${Math.max(8, x)}px`
  pill.style.top = `${y}px`
  pill.hidden = false
}

const hidePill = () => { $('selPill').hidden = true }

function askExplain(privately) {
  const text = selectedText()
  if (!text) return
  send({ intent: 'explain', text, doc_id: state.stage.doc_id || '',
         page: shownPage() || 0, private: privately })
  hidePill()
  try { window.getSelection().removeAllRanges() } catch (e) { /* nothing selected */ }
}

/** Wrap the first occurrence of a phrase on the stage, walking text nodes so
 *  the markup around it is never disturbed. */
function highlight(phrase) {
  const stage = $('stage')
  stage.querySelectorAll('mark.sel').forEach((m) => m.replaceWith(...m.childNodes))
  const needle = (phrase || '').trim().slice(0, 120).toLowerCase()
  if (needle.length < 4) return
  const walker = document.createTreeWalker(stage, NodeFilter.SHOW_TEXT)
  let node
  while ((node = walker.nextNode())) {
    const at = node.textContent.toLowerCase().indexOf(needle)
    if (at === -1) continue
    const range = document.createRange()
    range.setStart(node, at)
    range.setEnd(node, at + needle.length)
    const mark = document.createElement('mark')
    mark.className = 'sel'
    try { range.surroundContents(mark) } catch (e) { return }
    mark.scrollIntoView({ block: 'center', behavior: 'smooth' })
    return
  }
}

function pendingExplain(m) {
  const list = $('posts')
  if (list.querySelector('.empty')) list.innerHTML = ''
  list.insertAdjacentHTML('beforeend', `<li class="post explain pending" id="pending">
      <span class="who">${esc(m.by)} asked about a passage</span>
      <span class="quoted">${esc(m.selection)}</span>
      <span class="what dim">thinking…</span></li>`)
  list.scrollTop = list.scrollHeight
}

function resolveExplain(m) {
  const el = $('pending')
  const body = m.failed
    ? `<span class="what dim">could not explain that: ${esc(m.detail || '')}</span>`
    : `<span class="what">${esc(m.answer)}</span>` + (m.citations || []).map((c) =>
        `<span class="at">${esc(c.filename)} p.${c.page}</span>`).join('')
  const html = `<li class="post explain">
      <span class="who">${esc(m.by)} asked about a passage</span>
      <span class="quoted">${esc(m.selection)}</span>${body}</li>`
  if (el) el.outerHTML = html
  else $('posts').insertAdjacentHTML('beforeend', html)
  $('posts').scrollTop = $('posts').scrollHeight
}

// --- discussion --------------------------------------------------------------

function renderPosts(posts) {
  $('posts').innerHTML = posts.length
    ? posts.map(postHtml).join('')
    : '<li class="empty dim">No one has said anything about this yet.</li>'
  $('posts').scrollTop = $('posts').scrollHeight
}

const postHtml = (p) => `<li class="post">
    <span class="who">${esc(p.member_name)}</span>
    ${p.page ? `<span class="at">p.${p.page}</span>` : ''}
    <span class="what">${esc(p.text)}</span></li>`

function appendPost(p) {
  const list = $('posts')
  if (list.querySelector('.empty')) list.innerHTML = ''
  list.insertAdjacentHTML('beforeend', postHtml(p))
  list.scrollTop = list.scrollHeight
}

// --- shelf and upload --------------------------------------------------------

async function loadShelf() {
  const r = await fetch(
    api(`/acc/api/documents?classroom_id=${encodeURIComponent(state.classroomId)}`),
    { headers: { Authorization: `Bearer ${state.token}` } })
  const { documents } = await r.json()
  $('shelf').innerHTML = documents.length
    ? documents.map((d) => `<li><button class="doc" data-doc="${esc(d.doc_id)}"
        data-name="${esc(d.filename)}" ${d.status === 'ready' ? '' : 'disabled'}>
        <span class="nm">${esc(d.filename)}${
          state.sessionDocs.has(d.doc_id) ? '<span class="new">new</span>' : ''}</span>
        <span class="meta dim">${d.status === 'ready' ? `${d.pages} pages`
          : esc(d.detail || d.status)}</span>
      </button></li>`).join('')
    : '<li class="empty dim">No material yet. Drop a reading, or photograph one.</li>'
}

async function upload(file) {
  const fd = new FormData()
  fd.append('file', file)
  fd.append('classroom_id', state.classroomId)
  setStatus(`ingesting ${file.name}`)
  const r = await fetch(api('/acc/api/upload'), {
    method: 'POST', headers: { Authorization: `Bearer ${state.token}` }, body: fd })
  const d = await r.json()
  setStatus(d.detail || `${d.status}: ${d.chunks ?? 0} passages`)
  await loadShelf()
}

// --- chrome ------------------------------------------------------------------

const setStatus = (t) => { $('status').textContent = t }

function renderBar() {
  $('modeBtn').textContent = state.mode === 'follow' ? 'Following presenter' : 'Reading freely'
  $('modeBtn').hidden = !isLeader()
  $('graphBtn').textContent = state.stage.kind === 'graph' ? '← Text' : 'Graph'
  $('boardBtn').textContent = state.stage.kind === 'board' ? '← Text' : 'Pathway'
  document.body.classList.toggle('is-leader', isLeader())
}

function renderAll() { renderRoster(); renderBar(); loadShelf() }

function wire() {
  // Right-click is the desktop gesture. A long press never right-clicks on a
  // phone, so selectionchange raises the same pill there instead.
  $('stage').addEventListener('contextmenu', (e) => {
    if (!selectedText() || !selectionInStage()) return hidePill()
    e.preventDefault()
    showPill(e.clientX, e.clientY + 8)
  })
  let pillTimer = null
  document.addEventListener('selectionchange', () => {
    clearTimeout(pillTimer)
    pillTimer = setTimeout(() => {
      if (!selectedText() || !selectionInStage()) return hidePill()
      const r = window.getSelection().getRangeAt(0).getBoundingClientRect()
      if (!r.width && !r.height) return
      // Below the selection: iOS puts its own callout above it.
      showPill(r.left, r.bottom + 8)
    }, 350)
  })
  document.addEventListener('pointerdown', (e) => {
    if (!e.target.closest('#selPill')) hidePill()
  })
  $('explainBtn').onclick = () => askExplain(false)
  $('explainMeBtn').onclick = () => askExplain(true)


  $('boardBtn').onclick = () => {
    const next = state.stage.kind === 'board'
      ? { ...state.stage, kind: state.stage.doc_id ? 'reading' : 'idle' }
      : { ...state.stage, kind: 'board' }
    if (isLeader()) send({ intent: 'stage', ...next })
    else { state.stage = next; loadStage() }
  }
  $('graphBtn').onclick = () => {
    // A toggle. Going into the graph with no way back out was the bug.
    const next = state.stage.kind === 'graph'
      ? { ...state.stage, kind: state.stage.doc_id ? 'reading' : 'idle' }
      : { ...state.stage, kind: 'graph' }
    if (isLeader()) send({ intent: 'stage', ...next })
    else { state.stage = next; loadStage() }
  }
  $('modeBtn').onclick = () =>
    send({ intent: 'mode', mode: state.mode === 'follow' ? 'free' : 'follow' })
  $('handBtn').onclick = (e) => {
    const on = !e.currentTarget.classList.toggle('on') === false
    send({ intent: 'hand', raised: on })
  }

  $('shelf').onclick = (e) => {
    const b = e.target.closest('.doc')
    if (!b) return
    shelf(false)          // picking something on a phone should get out of the way
    openDocument(b.dataset.doc, b.dataset.name)
  }

  const shelf = (open) => document.body.classList.toggle('shelf-open', open)
  $('materialBtn').onclick = () => shelf(!document.body.classList.contains('shelf-open'))
  $('shelfClose').onclick = () => shelf(false)

  const drop = $('drop')
  drop.onclick = () => $('file').click()
  $('file').onchange = (e) => {
    if (e.target.files[0]) { upload(e.target.files[0]); shelf(false) }
  }
  drop.ondragover = (e) => { e.preventDefault(); drop.classList.add('over') }
  drop.ondragleave = () => drop.classList.remove('over')
  drop.ondrop = (e) => {
    e.preventDefault(); drop.classList.remove('over')
    if (e.dataTransfer.files[0]) upload(e.dataTransfer.files[0])
  }

  $('say').onkeydown = (e) => {
    if (e.key !== 'Enter' || e.shiftKey) return
    e.preventDefault()
    const text = e.target.value.trim()
    if (!text) return
    send({ intent: 'post', anchor_kind: 'reading', anchor_id: state.stage.doc_id || '',
           page: shownPage() || 0, text })
    e.target.value = ''
  }
}

async function boot() {
  try {
    wire()
    await connect()
    openSocket()
    document.body.classList.remove('booting')
  } catch (err) {
    // The status line lives inside the room, which is still hidden at this
    // point, so a failure here would otherwise show as a permanent "joining"
    // with nothing to go on. There is no devtools inside an Activity.
    $('boot').innerHTML =
      `<div style="max-width:34rem;text-align:center">
         <p>Could not join the room.</p>
         <p style="color:#b5bac1;font-size:.82rem">${esc(err && (err.stack || err.message) || err)}</p>
       </div>`
  }
}

// Anything thrown outside the boot path, which would otherwise be silent.
window.addEventListener('unhandledrejection', (e) => {
  if (!document.body.classList.contains('booting')) return
  $('boot').textContent = `Could not join the room: ${e.reason?.message || e.reason}`
})

boot()
