import { DiscordSDK } from '@discord/embedded-app-sdk'

// Injected into the proxied course pages, which are the Activity's entry point.
//
// The Embedded App SDK reads frame_id and instance_id out of the launch URL's
// query string, so only the page Discord actually launched can complete the
// handshake. Any other page in the app is one navigation removed from those
// parameters and the SDK there hangs forever without erroring.
//
// So the handshake happens exactly once, here, at the launch URL, and the
// result is left in sessionStorage for whatever the student opens next. That
// keeps the course dashboard as the entry point, which is what it should have
// stayed, and lets the classroom be an ordinary page rather than something the
// Activity has to boot into.
const KEY = 'acc.session'

async function handshake() {
  if (sessionStorage.getItem(KEY)) return          // already done this launch
  const cfg = await (await fetch('/.proxy/acc/api/config')).json()
  if (!cfg.client_id) return

  const sdk = new DiscordSDK(cfg.client_id)
  await sdk.ready()
  const { code } = await sdk.commands.authorize({
    client_id: cfg.client_id, response_type: 'code', state: '', prompt: 'none',
    scope: ['identify'],
  })
  const { access_token } = await (await fetch('/.proxy/acc/api/token', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ code }),
  })).json()
  await sdk.commands.authenticate({ access_token })

  sessionStorage.setItem(KEY, JSON.stringify({
    token: access_token,
    // The class is the channel. instance_id changes on every launch and could
    // never identify the class itself.
    classroomId: `${sdk.guildId || 'dm'}:${sdk.channelId}`,
  }))
}

// Never let a failed handshake break the course pages, which do not need it.
handshake().catch((e) => console.warn('[accelerator] discord handshake failed', e))
