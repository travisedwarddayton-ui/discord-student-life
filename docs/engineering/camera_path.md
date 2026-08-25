# The camera path

2026-08-25. The requirement is a camera in the student experience. This records
what is actually blocked, measured rather than assumed, and the three paths
that remain open.

## What is blocked, measured

A probe was injected into the proxied page and run once inside the real
Activity iframe, in the Discord desktop client. It reported:

```
where:            1536721846232154132.discordsays.com
framed:           true
ancestor:         ["https://discordapp.com"]
hasMediaDevices:  object          <- the API exists
hasGUM:           true            <- getUserMedia exists
policyCamera:     false           <- Permissions Policy does not delegate camera
allowedFeatures:  []
permission:       denied
devices:          [audioinput, videoinput, audiooutput]   (unlabelled)
gum:              FAIL NotAllowedError: Permission denied
```

This is a more useful result than the received wisdom, which says Discord stubs
out `getUserMedia` in its Electron fork. On this build it is not stubbed. The
API is present, the media stack is present, and three devices enumerate. What
is missing is the delegation: the iframe is not granted `camera` by Permissions
Policy, so the call fails with `NotAllowedError`.

Two consequences follow, and both matter more than the block itself.

**No prompt will ever appear.** A `NotAllowedError` from a policy block is not
user recoverable. Do not build a "please allow camera access" affordance, do
not write a retry, and do not tell a student to check their browser settings.
Nothing they can do will change the outcome.

**The block is one attribute wide.** If Discord ever adds `camera` to the
iframe's allow list, in frame capture starts working with no change on our
side. So the capture module should be written so that its transport is chosen
at runtime, not baked in. Today it always runs out of frame. One day it might
not.

## Three things get called "camera"

Separating them is what makes this tractable, because they have different
answers.

| What the student wants | Path | Build cost |
| --- | --- | --- |
| To see and be seen by the class | Discord's native voice video | None. It already works |
| To show physical work to the class | Companion capture page | Moderate |
| To capture material into the class corpus | Photograph, recognise, ingest | Built, see below |

### Path 1: faces, which are Discord's job

The Activity runs inside a voice channel where Discord's own camera and screen
share already work. That video belongs to Discord's WebRTC stack. Our app
cannot see it, capture it, or control it, and it can only learn who is speaking
through `SPEAKING_START` and `SPEAKING_STOP`.

This is the right division rather than a limitation to route around. WebRTC is
explicitly unsupported for Activities, so live video is a fight we would lose.
A seminar is the instructor's camera on in the voice channel with the reading
page synced in the Activity beside it.

### Path 2: `initiateImageUpload()`, the camera inside the Activity

The SDK exposes `initiateImageUpload()`, which presents Discord's own file
upload flow in the client. Because the camera is opened by Discord's native
code and not by our iframe, the Permissions Policy that blocks `getUserMedia`
does not apply. On a phone that flow reaches the camera directly.

This is the shortest path to a camera that never leaves the Activity, and it
should be tried first. Unverified: the exact response shape, and the mobile
behaviour on iOS. Both need a real device test before this is designed around.

### Path 3: the companion capture page

For a laptop webcam, for continuous capture, and for using a phone as a scanner
while the Activity stays on the desktop.

`openExternalLink()` opens a URL in the system browser. That page is served
from our own origin, is not inside Discord's iframe, and therefore has ordinary
camera access:

```
Activity                          Companion (system browser or phone)
  |                                 |
  |-- openExternalLink(/capture?    |
  |     s=<instance>&t=<token>) --->|
  |                                 |  getUserMedia works here. Normal origin.
  |<--------- frames over WS -------|
```

The pairing token is short lived, single use, and bound server side to
`(instance_id, member_id)` resolved from the OAuth token, never from anything
the client asserts. For the phone-as-scanner case the Activity renders the same
URL as a QR code instead of opening it.

Frames return over the websocket, not a peer connection, because WebSockets are
supported through the Discord proxy and WebRTC is not. That is fine for stills
and poor for live video, which is precisely why live video stays on Path 1.

## What is built

Path 3's payload and Path 2's payload are the same thing: an image that has to
become citable text. That part is done and tested.

**`app/ocr.py`.** Local recognition, no vision API. A rasteriser registry
mirroring the extractor registry, so a new camera format is a registration
rather than an edit to the caller. HEIC is handled explicitly because it is
what an iPhone produces by default and tesseract cannot read it.

**`app/extract.py`.** Registers jpeg, png, webp, heic, heif and tiff. The image
extractor deliberately returns one empty page rather than raising, so `assess`
reaches its own verdict and the graph routes to recognition.

**`app/graph.py`.** A new `ocr` node, and a new edge:

```
extract ─▶ assess ─┬─▶ chunk
             ▲     ├─(no text layer)─▶ ocr
             │     └─(unreadable)────▶ fail
             └───────────────────────────┘
```

The gate that used to reject a photograph is now the gate that triggers
recognition on one. Recognition runs at most once per document, so the pair
cannot ping pong, and clearing `status` hands the verdict back to `assess` so
recognised text passes exactly the same quality bar as extracted text rather
than a softer one. A document that was born digital never pays for any of this.

### Measured, end to end

A real page rendered to an image, converted to HEIC, and pushed through the
service as if a phone had produced it:

```
status: ready | pages: 1 | chunks: 1 | verify_score: 1.0
detail: text recovered by OCR from 1 page(s)

Q: How many students paste AI text straight into submissions?
A: 12% of students paste AI text straight into submissions, up from 3% in
   2024 [1]. Based on the 1,054 surveyed, that is about 126 students [1].
   [1] IMG_4021.HEIC p.1
```

Re-uploading the same bytes returns `duplicate`, so the camera path inherits
the idempotency the rest of the pipeline already had. The refusal gate still
closes on an off-corpus question.

## A defect found on the way

The first OCR run committed with `verify_score: -1.0` and
`verification could not run: 'NoneType' object has no attribute 'find'`.

That is not an OCR problem. The served model reasons before it answers and that
reasoning is charged against `max_tokens`. At the probe's budget of 400 the
reply was truncated mid thought and came back with a null `content`, which
raised an `AttributeError` three frames from the cause. Measured directly:

```
max_tokens=400   finish_reason=length  content=None   completion_tokens=400
max_tokens=1200  finish_reason=stop    content=OK     completion_tokens=822
```

The graph treats a failed verification as "index anyway, score unknown", so the
document committed and nothing looked wrong. The quality gate the README calls
the reason this is a graph rather than a script was silently off.

It predates the camera work and would have bitten any long passage. Fixed by
giving the probe a budget that fits the model's reasoning, and by raising an
honest error on an empty reply instead of an `AttributeError`. The same null
would have returned a 500 to a student mid question in `answer.generate`, so it
is guarded there too.

This matters more for photographs than for clean PDFs. Recognised text is
exactly the case where you want the retrieval round trip to tell you whether
what was indexed can actually be found again.

## What remains

1. Test `initiateImageUpload()` on a real iPhone and record the response shape.
2. Build the companion capture page and the session pairing token.
3. Decide where a captured frame lands: the class corpus, an assignment, or a
   discussion thread anchored to a passage.
4. Recognition is synchronous inside the ingest graph. A forty page scan will
   hold a worker. It belongs behind the same queue as generation.
