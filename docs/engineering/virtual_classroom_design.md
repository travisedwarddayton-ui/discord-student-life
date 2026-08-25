# The virtual classroom

Code level design. Written 2026-08-25, before any code.

The requirement: a classroom is **one object** that gets instantiated per class.
Any student can join any class, read the material, work the assignments, and
discuss them together. Nothing about a course may live in code.

Today the service is single user by construction. `store.py` filters every read
and write by one scalar `tenant_id`, which is `discord:<user_id>`. That single
line of design is what makes it single user, and replacing it is the bulk of
this work. Everything else is additive.

## 1. Three objects, not one

Conflating these is exactly what produces a module per course.

| Object | Lifetime | Grain | Where it lives |
| --- | --- | --- | --- |
| `ClassroomSpec` | Permanent | One per course | `acc_courses`, `acc_assignments`, `acc_reading_links` |
| `ClassroomState` | Permanent | One per course | `acc_threads`, `acc_posts`, `acc_progress` |
| `ClassroomSession` | One launch | One per Discord `instance_id` | Memory plus `acc_sessions` |

`Classroom` is the single facade over all three. It is the only object the rest
of the application talks to.

```python
class Classroom:
    """One class, live. Instantiated per launch, never subclassed per course."""

    def __init__(self, spec: ClassroomSpec, state: ClassroomState, bus: Bus): ...

    @classmethod
    async def open(cls, *, course_id: str, instance_id: str,
                   channel_id: str, guild_id: str) -> "Classroom": ...

    async def join(self, member: Member) -> Snapshot: ...
    async def leave(self, member: Member) -> None: ...
    async def surface(self, name: str, member: Member, **kw) -> dict: ...
    async def act(self, action: Action, member: Member) -> list[Event]: ...
```

There is no `NyuClassroom` and no `Ccea1009xClassroom`. Adding a class means
adding rows, which means ingesting a syllabus. `structure.py` already writes
those rows and is already committed. It is currently imported by nothing.

**The rule that keeps it single.** Anything that could differ between courses
must be expressible as data on `ClassroomSpec`. If something genuinely cannot
be, it is a *capability*, registered once by name in a surface registry and
selected by the spec. It is never a subclass.

## 2. The scope refactor

This is the load bearing change. Everything else depends on it.

`store.py` today enforces two invariants in its docstring: tenant isolation and
idempotency. Isolation is implemented as one string. A classroom needs two axes,
because a member reads *both* their own private material *and* the shared class
material in the same retrieval, and one scalar cannot express a set.

Replace the scalar with a pair on every row that is currently keyed by tenant:

```python
("owner_id",    pa.string()),   # discord:<user_id>. who uploaded it. never blank
("audience_id", pa.string()),   # member:<user_id> | classroom:<course_id>. never blank
```

`owner_id` carries attribution and the right to delete. `audience_id` decides
who may retrieve. The reader passes the set it is entitled to:

```python
@dataclass(frozen=True)
class Scope:
    member_id: str                 # always present
    classroom_ids: tuple[str, ...] # classes this member has joined

    def audiences(self) -> tuple[str, ...]:
        return (f"member:{self.member_id}",
                *(f"classroom:{c}" for c in self.classroom_ids))
```

`_require(tenant_id)` becomes `_require_audiences(scope)`, raising on an empty
set for the same reason it raises today. Every query gets
`audience_id IN (...)` instead of `tenant_id = '...'`. The invariant in the
docstring stays true, it just widens from one tenant to an entitled set, and it
still lives in exactly one module.

**Migration.** One idempotent pass over `acc_documents` and `acc_chunks`:

```
owner_id    = tenant_id
audience_id = "member:" + tenant_id
```

Every existing row becomes private material owned by its uploader, which is
what it already is. Re-running the pass is a no-op because it is keyed on rows
where `audience_id` is blank.

**Why not simply add a `course_id` column.** Because retrieval must span
private and shared material in one query and cite across both. A nullable
`course_id` forces either two queries and a merge, or a filter that silently
drops one side. The audience set makes the entitled scope explicit at the call
site and keeps the enforcement in `store.py`.

## 3. What Discord gives us, and what it does not

Verified against the current documentation rather than assumed.

**Given.**

- `getInstanceConnectedParticipants()` returns everyone connected to the
  instance, no scope required.
- `ACTIVITY_INSTANCE_PARTICIPANTS_UPDATE` fires when that set changes.
- `SPEAKING_START` and `SPEAKING_STOP` and `VOICE_STATE_UPDATE` report who is
  talking, under the `rpc.voice.read` scope.
- `instance_id` in the launch query string is a stable key for one running
  session in one channel. We already log it on every request.

So the roster and presence come for free. There is no reason to build them.

**Not given.**

- **No state synchronisation of any kind.** Discord routes traffic and reports
  participants. Shared state is entirely ours to build.
- **No WebRTC.** Explicitly unsupported for Activities.
- WebSockets are supported, routed through the proxy at
  `<app_id>.discordsays.com`.

The documentation is also explicit that client supplied data is not
authoritative and that user generated content such as usernames must be
sanitised before display. Both shape the transport below.

## 4. Transport

One endpoint, on the origin we already serve, so it rides the existing single
root URL mapping and needs no new Developer Portal configuration:

```
GET /acc/ws/{instance_id}
```

**Server authoritative.** Clients send intents, never state.

```
client → {"intent": "open_reading", "doc_id": "...", "page": 12}
server → {"event": "focus_changed", "seq": 41, "by": "...", "doc_id": "...", "page": 12}
```

Identity is resolved server side from the OAuth bearer token against
`/users/@me`, which is exactly what the existing `tenant()` dependency in
`api.py` already does. The socket reuses it. A client that names its own
member id is rejected, not trusted.

**Sequencing.** Each instance keeps a monotonic `seq`. A client that detects a
gap asks for a snapshot instead of patching blindly. This makes a late joiner
and a reconnecting client the same code path, which is the difference between
one implementation and two.

**Fan out.** An in process room registry is correct to one uvicorn worker and
wrong at the second. Past that, a Redis pub/sub backplane on channel
`classroom:{instance_id}`, each worker relaying to its own sockets. Redis is
already running on this box as `apostles-redis-1`. Note the port collision
warning in the NYU README before binding anything.

## 5. Surfaces

A surface is a named view over a `Classroom`. This is the mechanism that keeps
pedagogy out of course code.

```python
SURFACES: dict[str, type[Surface]] = {
    "reading":    ReadingSurface,      # a document, page synced
    "assignment": AssignmentSurface,   # prompt, plus this member's own work
    "discussion": DiscussionSurface,   # threads anchored to a passage
    "ask":        AskSurface,          # the existing answer graph, class scoped
    "roster":     RosterSurface,       # from the SDK, not from us
}
```

Every surface takes `(classroom, member, **kw)` and returns plain data. Adding
a way of teaching means adding a surface once, for every course at once.

**Two co-presence modes, one field.**

- `follow`: the leader's focus, meaning document plus page plus highlight, is
  broadcast and everyone's view follows.
- `free`: everyone navigates alone, and presence shows where others are.

That single field on the session is the whole difference between a lecture and
a study hall. Resisting the urge to build them as two features is the point.

## 6. Discussion, anchored

A post is not a chat message. It is:

```
(chunk_id, page, quoted_span) → thread → posts
```

Anchoring to `chunk_id` reuses the grain the retrieval index already has, so a
discussion is addressable by the same key an answer cites. A student can click
a citation in a grounded answer and land in the argument about that passage.

**Do not rebuild general chat.** Discord is already the best chat in the room
and the students are already in it. Our threads exist only where the anchor
matters, which is the part Discord cannot do.

## 7. Where LangGraph genuinely belongs

Not in the socket. A fan out is not a graph and wrapping it in one would be
shape without substance.

Genuinely graph shaped:

- The existing **ingest** graph, now writing an `audience_id`.
- The existing **answer** graph, now retrieving across an audience set. Its
  refusal gate matters more in a classroom than it did for one person, because
  a hollow answer now misleads thirty.
- The **syllabus** graph in `structure.py`, finally wired. This is the graph
  that turns a course into data, which is what makes the single Classroom
  object possible at all.
- A new **discussion digest** graph:

```
gather ─▶ cluster ─▶ ground ─▶ draft ─▶ verify ─┬─▶ publish
                                   ▲            │
                                   └── revise ◀─┘
```

`verify` refuses to publish a digest whose claims do not resolve to real
passages, the same gate shape the ingest graph already uses for retrieval round
tripping. Publishing is a node, not a side effect.

## 8. Camera

Asked directly, so answered directly, in two parts.

**Inside the Activity iframe: no.**

- The Embedded App SDK exposes no camera or video command.
- WebRTC is explicitly unsupported for Activities.
- `getUserMedia` is stubbed out in Discord's Electron fork, because Electron
  has no concept of permissions. The standing feature request to allow webcam
  access in Activities has no staff response and remains open.

**In the voice channel around it: yes, and it is Discord's own.**

The Activity runs inside a voice channel, where Discord's native camera and
screen share already work. That video is Discord's, not ours. Our application
cannot see it, capture it, or control it. It can only know who is speaking, via
`SPEAKING_START` and `SPEAKING_STOP`.

This split is the right architecture rather than a limitation to route around.
Faces and voices belong to Discord's WebRTC stack, which we would never beat.
The material belongs to us. A seminar is the instructor's camera on in the
voice channel, with the reading page synced in the Activity beside it.

## 9. Capacity, the real constraint

The bottleneck is not sockets. It is one 4090 serving `qwen3-30b`.

Thirty students asking at once is thirty generations, plus the embedding call
per question, against a single serving model that is also answering the coach
in the upstream app. Before this is a classroom for real:

- one queue per classroom with a visible position, rather than silent latency
- a concurrency ceiling that fails politely instead of timing out
- retrieval and generation measured separately, because only one of them is
  the problem

## 10. Order of work

Each phase leaves the system working.

| Phase | Change | Visible result |
| --- | --- | --- |
| P0 | Scope refactor, `owner_id` plus `audience_id`, migration | Nothing. Everything behaves as before |
| P1 | Wire `structure.py`, syllabus to course | A course becomes data. Committed code stops being dead |
| P2 | Websocket, presence, follow mode | Two people see the same page |
| P3 | Anchored discussion | A citation becomes a conversation |
| P4 | Digest graph | The class gets a grounded summary of its own argument |

P0 has no user visible effect and is the phase that must not be skipped or
hurried. Every later phase is cheap only because it happened.

## Sources

- Discord, How Activities Work: https://docs.discord.com/developers/activities/how-activities-work
- Discord, Embedded App SDK reference: https://docs.discord.com/developers/developer-tools/embedded-app-sdk
- Discord, Activities networking: https://docs.discord.com/developers/activities/development-guides/networking
- Webcam access in Activities, discord-api-docs discussion 7183: https://github.com/discord/discord-api-docs/discussions/7183
