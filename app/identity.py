"""Who is calling, resolved against Discord rather than believed.

Discord's own guidance is that data from the client is not authoritative. So
the only thing a client is ever trusted to send is its access token, and this
module turns that into a user by asking Discord. Everything downstream, the
tenant a document is filed under and the name on a post, comes from here.

One implementation, used by both the HTTP surface and the websocket, because
two would eventually disagree about what counts as authenticated.
"""
from __future__ import annotations

import httpx

from .classroom import Member

ME = "https://discord.com/api/v10/users/@me"
# Discord's CDN, which the Activity sandbox already allows, unlike an arbitrary
# avatar host.
AVATAR = "https://cdn.discordapp.com/avatars/{id}/{hash}.png?size=64"


class NotAuthenticated(Exception):
    """Raised rather than returning an anonymous member, so a caller cannot
    accidentally treat a failed lookup as a successful one."""


def tenant_id(user_id: str) -> str:
    """The personal scope. Prefixed so it can never collide with a classroom."""
    return f"discord:{user_id}"


async def resolve(token: str) -> Member:
    token = (token or "").removeprefix("Bearer ").strip()
    if not token:
        raise NotAuthenticated("missing bearer token")
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.get(ME, headers={"Authorization": f"Bearer {token}"})
    if r.status_code != 200:
        raise NotAuthenticated("discord rejected the token")
    u = r.json()
    avatar = AVATAR.format(id=u["id"], hash=u["avatar"]) if u.get("avatar") else ""
    # global_name is the display name; username is the handle. Prefer what the
    # person chose to be called.
    name = u.get("global_name") or u.get("username") or "student"
    return Member(id=u["id"], name=name, avatar=avatar)
