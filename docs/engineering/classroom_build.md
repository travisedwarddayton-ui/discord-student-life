# The classroom, as built

2026-08-25. What shipped, what it cost, and the one thing that nearly sank it.

## Shape

One `Classroom` object, instantiated per class, holding only what exists while
people are in the room together. A course reaches it as a `course_id` string
and as documents in the store, so the same object serves every class and there
is nothing per course anywhere in the tree.

```
app/classroom.py   the object: presence, stage, mode, leader, fan out
app/realtime.py    two sockets, pairing, intent handling
app/identity.py    who is calling, asked of Discord, never believed
app/store.py       acc_posts, and a page reader for the stage
ui/src/classroom.js  the room
app/static/capture.html  the camera, on an origin that is allowed one
```

**A class is a channel.** `instance_id` changes on every launch, so it names a
session and could never name the class. `guild:channel` is the durable key, so
next week's session finds last week's material and last week's argument still
there.

## The room

`Classroom` keeps presence, one `Stage`, a `mode`, and a leader. Everything the
UI shows is derived from those four things.

- **Faces** are a filmstrip across the top, one tile per person, initials until
  a frame arrives.
- **Stage** renders the page from `acc_chunks`, which means the room reads
  exactly what retrieval can see. A page that shows blank here cannot be cited,
  and finding that out by looking is better than finding out through a hollow
  answer.
- **Mode** is one field. `follow` and the room turns pages together; `free` and
  a student reads at their own pace. That field is the entire difference
  between a lecture and a study hall, and building it as two screens would have
  been the mistake.
- **Leader** is whoever arrived first, reassigned to the longest present when
  they leave, so a study session with no instructor still has someone who can
  turn a page.

Only the leader moves the stage. A student's `stage` intent is dropped server
side rather than hidden in the UI.

## Fan out, and what is allowed to be lost

Every subscriber has a bounded queue with an explicit drop policy: **shed video
before control**. A dropped frame is invisible; a dropped page turn
desynchronises the room. A slow client degrades to a stale face rather than
stalling everyone.

Events carry a monotonic `seq`. A client that sees a gap asks for a snapshot
rather than painting a room that has moved on, which makes a late joiner and a
reconnect the same code path.

## Camera and microphone

**Microphone: Discord's.** The room says so in the footer. We do not touch
audio and should not: the voice channel is already the best thing in the
building, and WebRTC is unsupported for Activities anyway.

**Camera: outside the frame, relayed in.** The Activity iframe is not granted
`camera` by Permissions Policy, measured directly. So the room issues a
single use, five minute, server bound pairing link. Open it on this computer
for a laptop webcam, or photograph the QR to use a phone. The companion page
captures at 4fps, 320px wide, and pushes JPEG data URLs over a socket that can
publish a face into one seat and read nothing at all.

Frames are relayed, never stored. The room is the only place they exist.

That is faces, not video calling. It is honest about what it is: enough to see
who is present, who is nodding, and who has stepped away.

## The finding that cost the most

The classroom was first reachable by a link from the proxied course UI. It
loaded, and then hung forever on "Joining the room", with no error anywhere.

The Embedded App SDK reads `frame_id` and `instance_id` out of the launch URL's
query string. A document navigation inside the iframe drops them, after which
`sdk.ready()` never resolves. It does not throw. It waits.

Carrying the query string across the link was not enough on its own, so the
surface that needs the SDK now **is** the launch URL, selected by
`ACC_ACTIVITY_ROOT`:

- `app` serves the proxied course UI at `/`, with a link into the room
- `classroom` serves the room at `/`

Two lessons worth keeping. An Activity is a single page application whether or
not you meant it to be. And a boot failure must render somewhere visible: the
status line was inside the room element, which is hidden until boot succeeds,
so the one message that would have explained the hang could never be seen.
There is no devtools inside an Activity.

## Tested

`tests/e2e_classroom.py`, 21 checks, all passing. Two students, real sockets,
real rooms, real lakehouse writes. The only stub is `identity.resolve`, which
would otherwise need two live Discord accounts; it returns exactly what the
real one returns.

Covered: both students in one room object, leadership, a student failing to
move the stage, raised hands, both posts reaching both students live and
surviving in the lakehouse, a capture link issued, redeemed, relayed and then
refused on reuse, sequencing, and the room emptying on the last departure.

`tests/e2e_camera_browser.py`, passing. Real Chromium, real `getUserMedia`,
real socket, into a real room: 15 JPEG frames in four seconds, 3.2 to 4.4 KB
each, correctly attributed, no console errors. The video device is Chromium's
synthetic one so the test does not depend on who holds `/dev/video0`;
everything downstream of the device is the shipping path.

Verified live in Discord: the room renders, the websocket connects, the roster
shows, and the camera sheet issues a working QR against the tunnel host.

## Known limits

1. **One worker.** Rooms are in process. A second uvicorn worker means two
   rooms with the same name and neither can see the other. Redis pub/sub on
   `classroom:{id}` is the fix, and Redis is already on this box.
2. **Scope is still a scalar.** Classroom material is filed under a
   `classroom:<id>` tenant, which works because `store.py` already keys on one
   string. Retrieval cannot yet span a student's private notes and the class
   shelf in one query. That is the `owner_id` plus `audience_id` refactor in
   `virtual_classroom_design.md`, still P0.
3. **Assignments are not wired.** Posts carry an `assignment` anchor and the
   store keeps it, but nothing creates assignments yet. That waits on
   `structure.py` being wired, which is P1.
4. **Faces do not scale to a lecture.** Thirty tiles at 4fps is thirty JPEG
   streams through one Cloudflare tunnel. Fine for a seminar. For a lecture,
   only the speaker's tile should be live.
