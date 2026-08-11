import { DiscordSDK } from '@discord/embedded-app-sdk'

const $ = (id) => document.getElementById(id)

// Inside the iframe every request must carry the /.proxy prefix; Discord strips
// it again before the request reaches this service. Outside Discord (plain
// browser, for local testing) it must be absent.
const inDiscord = location.hostname.endsWith('discordsays.com')
const api = (path) => (inDiscord ? `/.proxy${path}` : path)

let token = null
const authed = () => ({ Authorization: `Bearer ${token}` })

async function connect() {
  const cfg = await (await fetch(api('/acc/api/config'))).json()
  const CLIENT_ID = cfg.client_id
  const REDIRECT_URI = cfg.redirect_uri
  if (!CLIENT_ID) throw new Error('DISCORD_CLIENT_ID is not set on the server')
  const sdk = new DiscordSDK(CLIENT_ID)
  await sdk.ready()
  // Deliberately no redirect_uri here. The embedded SDK uses Discord's RPC
  // OAuth2 flow, which rejects any redirect you pass it ("Redirect URI cannot
  // be used in the RPC OAuth2 Authorization flow") but still requires one to be
  // registered so it has something to default to. Omitting it makes Discord
  // fall back to the first entry under OAuth2 -> Redirects, which must be
  // https://127.0.0.1. Registered but never sent.
  const { code } = await sdk.commands.authorize({
    client_id: CLIENT_ID,
    response_type: 'code',
    state: '',
    prompt: 'none',
    scope: ['identify'],
  })
  const res = await fetch(api('/acc/api/token'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ code }),
  })
  const { access_token } = await res.json()
  token = access_token
  const auth = await sdk.commands.authenticate({ access_token })
  $('who').textContent = auth.user.username
}

async function refreshDocs() {
  const res = await fetch(api('/acc/api/documents'), { headers: authed() })
  const { documents } = await res.json()
  $('docs').innerHTML = documents.length
    ? documents.map(renderDoc).join('')
    : '<li class="empty">No material yet</li>'
  $('ask').disabled = !documents.some((d) => d.status === 'ready')
}

function renderDoc(d) {
  const score = d.verify_score < 0
    ? 'unverified'
    : `${Math.round(d.verify_score * 100)}% retrievable`
  const meta = d.status === 'ready'
    ? `${d.chunks} passages · ${d.pages} pages · ${score}`
    : d.detail || d.status
  return `<li class="doc ${d.status}">
    <span class="name">${escapeHtml(d.filename)}</span>
    <span class="meta">${escapeHtml(meta)}</span>
    <button class="del" data-id="${d.doc_id}" title="Remove">×</button>
  </li>`
}

const escapeHtml = (s) =>
  String(s).replace(/[&<>"']/g, (c) =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))

async function uploadFiles(files) {
  for (const file of files) {
    const row = document.createElement('li')
    row.className = 'doc pending'
    row.innerHTML = `<span class="name">${escapeHtml(file.name)}</span>
                     <span class="meta">reading, chunking, indexing, verifying…</span>`
    $('docs').prepend(row)

    const body = new FormData()
    body.append('file', file)
    try {
      const res = await fetch(api('/acc/api/upload'), { method: 'POST', headers: authed(), body })
      const out = await res.json()
      if (!res.ok) throw new Error(out.detail || 'upload failed')
    } catch (err) {
      row.className = 'doc failed'
      row.querySelector('.meta').textContent = err.message
      continue
    }
    await refreshDocs()
  }
}

async function ask(question) {
  const log = $('log')
  log.insertAdjacentHTML('beforeend', `<div class="turn q">${escapeHtml(question)}</div>`)
  const pending = document.createElement('div')
  pending.className = 'turn a thinking'
  pending.textContent = 'reading your material…'
  log.appendChild(pending)
  log.scrollTop = log.scrollHeight

  const res = await fetch(api('/acc/api/ask'), {
    method: 'POST',
    headers: { ...authed(), 'Content-Type': 'application/json' },
    body: JSON.stringify({ question }),
  })
  const out = await res.json()
  pending.classList.remove('thinking')
  pending.classList.toggle('declined', !!out.declined)
  pending.innerHTML = escapeHtml(out.answer).replace(/\n/g, '<br>')
  if (out.citations?.length) {
    pending.insertAdjacentHTML('beforeend',
      `<div class="cites">${out.citations.map((c) =>
        `<span class="cite" title="${escapeHtml(c.excerpt)}">[${c.marker}] ${escapeHtml(c.filename)} p.${c.page}</span>`
      ).join('')}</div>`)
  }
  log.scrollTop = log.scrollHeight
}

function wire() {
  const zone = $('drop')
  ;['dragenter', 'dragover'].forEach((e) =>
    zone.addEventListener(e, (ev) => { ev.preventDefault(); zone.classList.add('over') }))
  ;['dragleave', 'drop'].forEach((e) =>
    zone.addEventListener(e, (ev) => { ev.preventDefault(); zone.classList.remove('over') }))
  zone.addEventListener('drop', (ev) => uploadFiles(ev.dataTransfer.files))
  zone.addEventListener('click', () => $('picker').click())
  $('picker').addEventListener('change', (ev) => uploadFiles(ev.target.files))

  $('docs').addEventListener('click', async (ev) => {
    const btn = ev.target.closest('.del')
    if (!btn) return
    await fetch(api(`/acc/api/documents/${btn.dataset.id}`), { method: 'DELETE', headers: authed() })
    refreshDocs()
  })

  $('form').addEventListener('submit', (ev) => {
    ev.preventDefault()
    const q = $('ask').value.trim()
    if (!q) return
    $('ask').value = ''
    ask(q)
  })
}

try {
  await connect()
  wire()
  await refreshDocs()
  $('app').classList.remove('loading')
} catch (err) {
  $('boot').textContent = err?.message ?? String(err)
  console.error(err)
}
