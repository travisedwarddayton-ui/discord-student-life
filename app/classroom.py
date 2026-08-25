"""The classroom, as one object.

A class is not a thing in code. It is a row. `Classroom` is instantiated once
per live session and holds the state that exists only while people are in the
room together: who is present, what is on the stage, whose camera is on, and
what the class is saying about the work in front of it.

Nothing in this module knows the name of a course. A course arrives as a
`course_id` string and as documents in the store. That is the whole trick: one
object serves every class, because everything that differs between classes is
data rather than code.

Two lifetimes, kept apart on purpose:

  * **Durable** state goes to the lakehouse through `store.py`. Uploaded
    material, and what the class wrote about it, outlive the session.
  * **Session** state lives here, in memory, and is allowed to die when the
    last person leaves. A camera frame, a page cursor and a raised hand are
    worth nothing tomorrow.
"""
from __future__ import annotations

import asyncio
import dataclasses
import time
from dataclasses import dataclass, field
from typing import Any

# Control events must arrive. Frames are allowed to be dropped, because a
# subscriber that cannot keep up with video would otherwise stall the room for
# everyone. The queue is sized for a short burst, not for buffering a stream.
QUEUE_LIMIT = 64
# A tile goes stale rather than freezing on a face that left ten minutes ago.
CAMERA_STALE_SECONDS = 12.0


@dataclass(frozen=True)
class Member:
    """Resolved server side from the Discord token, never from the client."""
    id: str
    name: str
    avatar: str = ""


@dataclass
class Presence:
    member: Member
    joined_at: float
    camera: bool = False
    hand: bool = False
    last_frame_at: float = 0.0
    connections: int = 0

    def public(self) -> dict:
        fresh = self.camera and (time.monotonic() - self.last_frame_at) < CAMERA_STALE_SECONDS
        return {
            "id": self.member.id, "name": self.member.name, "avatar": self.member.avatar,
            "camera": bool(fresh), "hand": self.hand,
        }


@dataclass
class Stage:
    """What the room is looking at.

    `kind` is the only thing that changes between a reading and an assignment,
    which is why presentation mode is one field rather than two screens.
    """
    kind: str = "idle"           # idle | reading | assignment
    doc_id: str = ""
    filename: str = ""
    page: int = 1
    assignment_id: str = ""
    title: str = ""

    def public(self) -> dict:
        return dataclasses.asdict(self)


class Subscriber:
    """One connected client. Owns a bounded queue and its own drop policy."""

    def __init__(self, member_id: str):
        self.member_id = member_id
        self.queue: asyncio.Queue[dict] = asyncio.Queue(maxsize=QUEUE_LIMIT)
        self.dropped = 0

    def send(self, event: dict) -> None:
        try:
            self.queue.put_nowait(event)
        except asyncio.QueueFull:
            # Shed video before control. Losing a frame is invisible; losing a
            # page turn desynchronises the room.
            if event.get("event") == "frame":
                self.dropped += 1
                return
            try:
                self.queue.get_nowait()      # make room by dropping the oldest
                self.queue.put_nowait(event)
            except (asyncio.QueueEmpty, asyncio.QueueFull):
                self.dropped += 1


class Classroom:
    """One live class. Instantiated per session, never subclassed per course."""

    _rooms: dict[str, "Classroom"] = {}

    def __init__(self, classroom_id: str, course_id: str = ""):
        self.id = classroom_id
        self.course_id = course_id
        self.opened_at = time.time()
        self.seq = 0
        self.mode = "follow"                       # follow | free
        self.leader_id = ""
        self.stage = Stage()
        self.presence: dict[str, Presence] = {}
        self.subscribers: set[Subscriber] = set()

    # --- registry ------------------------------------------------------------

    @classmethod
    def get(cls, classroom_id: str, course_id: str = "") -> "Classroom":
        """Instantiate on first arrival. The second student through the door
        joins the same object rather than creating a parallel room."""
        room = cls._rooms.get(classroom_id)
        if room is None:
            room = cls(classroom_id, course_id)
            cls._rooms[classroom_id] = room
        elif course_id and not room.course_id:
            room.course_id = course_id
        return room

    @classmethod
    def rooms(cls) -> dict[str, "Classroom"]:
        return dict(cls._rooms)

    # --- fan out -------------------------------------------------------------

    def subscribe(self, member_id: str) -> Subscriber:
        sub = Subscriber(member_id)
        self.subscribers.add(sub)
        return sub

    def unsubscribe(self, sub: Subscriber) -> None:
        self.subscribers.discard(sub)

    def publish(self, event: str, exclude: str = "", **payload: Any) -> dict:
        """Stamp and fan out. The sequence number is what lets a client notice
        it has missed something and ask for a snapshot instead of quietly
        rendering a stale room."""
        self.seq += 1
        msg = {"event": event, "seq": self.seq, **payload}
        for sub in self.subscribers:
            if exclude and sub.member_id == exclude:
                continue
            sub.send(msg)
        return msg

    # --- membership ----------------------------------------------------------

    def join(self, member: Member) -> Presence:
        seat = self.presence.get(member.id)
        if seat is None:
            seat = Presence(member=member, joined_at=time.time())
            self.presence[member.id] = seat
        seat.connections += 1
        # First one in leads, so a study session with no instructor still has a
        # stage someone can drive.
        if not self.leader_id:
            self.leader_id = member.id
        self.publish("roster", roster=self.roster(), leader=self.leader_id)
        return seat

    def leave(self, member_id: str) -> None:
        seat = self.presence.get(member_id)
        if seat is None:
            return
        seat.connections -= 1
        if seat.connections > 0:
            return
        self.presence.pop(member_id, None)
        if self.leader_id == member_id:
            # Hand the room to whoever has been here longest rather than
            # leaving it with no one able to turn a page.
            remaining = sorted(self.presence.values(), key=lambda p: p.joined_at)
            self.leader_id = remaining[0].member.id if remaining else ""
        self.publish("roster", roster=self.roster(), leader=self.leader_id)

    def roster(self) -> list[dict]:
        return [p.public() for p in sorted(self.presence.values(), key=lambda p: p.joined_at)]

    def is_leader(self, member_id: str) -> bool:
        return member_id == self.leader_id

    # --- what the room is doing ----------------------------------------------

    def set_stage(self, stage: Stage) -> None:
        self.stage = stage
        self.publish("stage", stage=stage.public(), mode=self.mode)

    def set_mode(self, mode: str) -> None:
        self.mode = "free" if mode == "free" else "follow"
        self.publish("mode", mode=self.mode, stage=self.stage.public())

    def set_hand(self, member_id: str, raised: bool) -> None:
        seat = self.presence.get(member_id)
        if seat is None:
            return
        seat.hand = bool(raised)
        self.publish("roster", roster=self.roster(), leader=self.leader_id)

    def set_camera(self, member_id: str, on: bool) -> None:
        seat = self.presence.get(member_id)
        if seat is None:
            return
        seat.camera = bool(on)
        if not on:
            seat.last_frame_at = 0.0
        self.publish("roster", roster=self.roster(), leader=self.leader_id)

    def relay_frame(self, member_id: str, data_url: str) -> None:
        """A face, from the companion capture page. Frames are relayed and never
        stored: this room is the only place they exist."""
        seat = self.presence.get(member_id)
        if seat is None:
            return
        seat.camera = True
        seat.last_frame_at = time.monotonic()
        self.publish("frame", exclude=member_id, member_id=member_id, data=data_url)

    # --- snapshot ------------------------------------------------------------

    def snapshot(self, member_id: str) -> dict:
        return {
            "event": "snapshot",
            "seq": self.seq,
            "classroom_id": self.id,
            "course_id": self.course_id,
            "you": member_id,
            "leader": self.leader_id,
            "mode": self.mode,
            "stage": self.stage.public(),
            "roster": self.roster(),
        }
