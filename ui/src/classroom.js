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
  seq: 0, ws: null, localPage: null,
}

const isLeader = () => state.me && state.me === state.leader
// In follow mode the stage is the room's. In free mode a student reads at their
// own pace, which is the same stage object with a local page override.
const shownPage = () =>
  state.mode === 'free' && state.localPage ? state.localPage : state.stage.page

// --- connect -----------------------------------------------------------------

// The Discord handshake happened once at the launch URL, in entry.js, because
// that is the only page the SDK can talk from. This page just picks up what it
// left. No SDK here at all, which is also why the bundle is small.
function session() {
  const raw = sessionStorage.getItem('acc.session')
  if (!raw) {
    throw new Error(
      'No Discord session in this tab. Open the classroom from the course ' +
      'pages inside the Activity rather than by its address.')
  }
  const s = JSON.parse(raw)
  state.token = s.token
  state.classroomId = s.classroomId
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
      renderAll(); loadStage(); break
    case 'roster':
      state.roster = m.roster; state.leader = m.leader; renderRoster(); renderBar(); break
    case 'stage':
      state.stage = m.stage; state.mode = m.mode; state.localPage = null
      renderBar(); loadStage(); break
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

async function loadStage() {
  const s = state.stage
  const stage = $('stage')
  if (s.kind === 'idle' || !s.doc_id) {
    stage.innerHTML = `<div class="empty">
      <p>Nothing on the board yet.</p>
      <p class="dim">${isLeader() ? 'Pick something from the shelf to present.'
                                  : 'Waiting for the presenter.'}</p></div>`
    $('stageTitle').textContent = 'No material'
    return
  }
  const page = shownPage()
  const url = api(`/acc/api/page?doc_id=${encodeURIComponent(s.doc_id)}&page=${page}` +
                  `&classroom_id=${encodeURIComponent(state.classroomId)}`)
  const r = await fetch(url, { headers: { Authorization: `Bearer ${state.token}` } })
  const d = await r.json()
  $('stageTitle').textContent = `${d.filename || s.filename} · page ${d.page} of ${d.pages}`
  stage.innerHTML = d.text
    ? `<article class="page">${esc(d.text).replace(/\n\n+/g, '</p><p>').replace(/^/, '<p>') + '</p>'}</article>`
    : `<div class="empty"><p>This page has no indexed text.</p>
         <p class="dim">Nothing on it can be cited, which is worth knowing before the seminar.</p></div>`
  $('pageNo').textContent = `${d.page} / ${d.pages}`
  send({ intent: 'posts', anchor_kind: 'reading', anchor_id: s.doc_id })
}

function turnPage(delta) {
  const next = Math.max(1, shownPage() + delta)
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
        <span class="nm">${esc(d.filename)}</span>
        <span class="meta dim">${d.status === 'ready' ? `${d.pages} pages` : esc(d.detail || d.status)}</span>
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
  $('prev').disabled = $('next').disabled = state.stage.kind === 'idle'
  document.body.classList.toggle('is-leader', isLeader())
}

function renderAll() { renderRoster(); renderBar(); loadShelf() }

function wire() {
  $('prev').onclick = () => turnPage(-1)
  $('next').onclick = () => turnPage(1)
  $('modeBtn').onclick = () =>
    send({ intent: 'mode', mode: state.mode === 'follow' ? 'free' : 'follow' })
  $('handBtn').onclick = (e) => {
    const on = !e.currentTarget.classList.toggle('on') === false
    send({ intent: 'hand', raised: on })
  }

  $('shelf').onclick = (e) => {
    const b = e.target.closest('.doc')
    if (!b) return
    if (!isLeader()) { state.localPage = 1; state.stage = { ...state.stage, kind: 'reading', doc_id: b.dataset.doc, filename: b.dataset.name, page: 1 }; loadStage(); return }
    send({ intent: 'stage', kind: 'reading', doc_id: b.dataset.doc, filename: b.dataset.name, page: 1 })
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
    session()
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
