import { DiscordSDK } from '@discord/embedded-app-sdk'
import { drawGraph } from './graphview.js'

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
  seq: 0, ws: null, localPage: null, sessionDocs: new Set(), pagesWithText: [], loadedDoc: null, doc: null, shownPageCache: 0,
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

/** Open a document at its first page that has text, so nobody lands on a
 *  title page and concludes the upload failed. */
async function openDocument(docId, filename) {
  state.loadedDoc = null
  let page = 1
  try {
    const r = await fetch(
      api(`/acc/api/page?doc_id=${encodeURIComponent(docId)}&page=1` +
          `&classroom_id=${encodeURIComponent(state.classroomId)}`),
      { headers: { Authorization: `Bearer ${state.token}` } })
    const d = await r.json()
    page = (d.pages_with_text || [])[0] || 1
  } catch (e) { /* fall back to page 1 */ }

  if (isLeader()) {
    send({ intent: 'stage', kind: 'reading', doc_id: docId, filename, page })
  } else {
    state.localPage = page
    state.stage = { ...state.stage, kind: 'reading', doc_id: docId, filename, page }
    loadStage()
  }
}

async function loadStage() {
  const s = state.stage
  const stage = $('stage')
  if (s.kind === 'graph') return loadGraph()
  if (s.kind === 'idle' || !s.doc_id) {
    stage.innerHTML = `<div class="empty">
      <p>Nothing on the board yet.</p>
      <p class="dim">${isLeader() ? 'Pick something from the shelf to present.'
                                  : 'Waiting for the presenter.'}</p></div>`
    $('stageTitle').textContent = 'No material'
    $('pageNo').textContent = ''
    return
  }

  // Fetch once per document, then scroll. Re-fetching on every page turn was
  // what made this feel like a slideshow.
  if (state.loadedDoc !== s.doc_id) {
    const r = await fetch(
      api(`/acc/api/document?doc_id=${encodeURIComponent(s.doc_id)}` +
          `&classroom_id=${encodeURIComponent(state.classroomId)}`),
      { headers: { Authorization: `Bearer ${state.token}` } })
    const d = await r.json()
    state.loadedDoc = s.doc_id
    state.doc = d
    state.pagesWithText = d.pages_with_text || []
    stage.innerHTML = d.sections.length ? renderDoc(d)
      : `<div class="empty"><p>Nothing in this file could be indexed.</p>
           <p class="dim">Nothing in it can be cited, which is worth knowing
           before the seminar.</p></div>`
    stage.onscroll = onStageScroll
  }
  scrollToPage(shownPage())
  markPage(shownPage())
}

function renderDoc(d) {
  const para = (t) => esc(t).split(/\n\n+/).map((p) => `<p>${p}</p>`).join('')
  const body = d.sections.map((sec) => `
    <section class="pg" data-page="${sec.page}">
      <span class="pgno" aria-hidden="true">${sec.page}</span>
      ${para(sec.text)}
    </section>`).join('')
  const note = d.truncated_after
    ? `<p class="dim tail">Showing up to page ${d.truncated_after} of ${d.pages}.
         The rest is indexed and searchable, just not laid out here.</p>`
    : ''
  return `<article class="page">${body}${note}</article>`
}

function scrollToPage(page) {
  const el = $('stage').querySelector(`.pg[data-page="${page}"]`)
  if (el) el.scrollIntoView({ block: 'start', behavior: 'smooth' })
}

function markPage(page) {
  const d = state.doc
  $('stageTitle').textContent = d
    ? `${d.filename || state.stage.filename} · ${d.pages} pages` : ''
  $('pageNo').textContent = page ? `p. ${page}` : ''
}

/** Which page is at the top of the view, and if this client is presenting,
 *  tell the room so everyone scrolls together. */
let scrollTimer = null
function onStageScroll() {
  const stage = $('stage')
  let current = shownPage()
  for (const sec of stage.querySelectorAll('.pg')) {
    if (sec.offsetTop - stage.scrollTop <= 80) current = Number(sec.dataset.page)
  }
  if (current === state.shownPageCache) return
  state.shownPageCache = current
  markPage(current)
  if (state.mode === 'free' && !isLeader()) { state.localPage = current; return }
  if (!isLeader()) return
  clearTimeout(scrollTimer)
  scrollTimer = setTimeout(() => {
    send({ intent: 'stage', ...state.stage, page: current })
  }, 400)
}

function turnPage(delta) {
  // Step to the next page that has text. Paging through blanks is not
  // navigation, it is the reader looking broken.
  const pages = state.pagesWithText
  const here = shownPage()
  let next
  if (pages.length) {
    const at = pages.indexOf(here)
    const idx = at === -1
      ? pages.findIndex((p) => (delta > 0 ? p > here : p < here))
      : at + delta
    next = pages[Math.max(0, Math.min(pages.length - 1, idx === -1 ? 0 : idx))]
  } else {
    next = Math.max(1, here + delta)
  }
  if (next === here) return
  if (state.mode === 'free' && !isLeader()) { state.localPage = next; loadStage(); return }
  if (!isLeader()) return
  send({ intent: 'stage', ...state.stage, page: next })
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
  const inGraph = state.stage.kind === 'graph'
  $('graphBtn').textContent = inGraph ? '← Text' : 'Graph'
  $('prev').disabled = $('next').disabled = state.stage.kind === 'idle' || inGraph
  document.body.classList.toggle('is-leader', isLeader())
}

function renderAll() { renderRoster(); renderBar(); loadShelf() }

function wire() {
  $('prev').onclick = () => turnPage(-1)
  $('next').onclick = () => turnPage(1)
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

  $('graphBtn').onclick = () => {
    // A toggle. Going into the graph and not being able to get back out was
    // the bug; the button now says which way it goes.
    const back = state.stage.kind === 'graph'
    const next = back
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
    openDocument(b.dataset.doc, b.dataset.name)
  }

  const drop = $('drop')
  drop.onclick = () => $('file').click()
  $('file').onchange = (e) => e.target.files[0] && upload(e.target.files[0])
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
