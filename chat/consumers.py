"""
Async WebSocket consumers.

``ChatConsumer`` powers a single room: it authenticates the socket, joins
the room's channel-layer group, replays recent history, persists inbound
messages, and fans out chat / presence / typing events to every other
member of the room.

Wire protocol
-------------
Client -> server frames (JSON)::

    {"type": "chat.message", "content": "hello"}
    {"type": "typing", "state": "start" | "stop"}
    {"type": "presence.ping"}

Server -> client frames (JSON)::

    {"type": "chat.message", "id", "room", "author", "content", "created_at"}
    {"type": "presence.state",  "members": [...], "count": N}
    {"type": "presence.join",   "user", "members": [...], "count": N}
    {"type": "presence.leave",  "user", "members": [...], "count": N}
    {"type": "typing",          "user", "state": "start" | "stop"}
    {"type": "system",          "message"}
    {"type": "error",           "detail"}
"""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from .models import Message, Room

MAX_MESSAGE_LENGTH = 2000
HISTORY_LIMIT = 50

# Anonymous display names may only contain these characters. This keeps
# the presence roster clean and prevents control characters leaking in.
_NAME_RE = re.compile(r"^[\w .\-]{1,80}$")


class PresenceRegistry:
    """In-process roster of who is connected to each room.

    A single source of truth for presence within one server process. It
    maps ``room_slug -> {channel_name: username}`` so the same person
    opening two tabs is counted per-connection, and disconnects reliably
    remove exactly the right entry.

    Note on scaling: this registry is per-process. Running multiple ASGI
    workers means each worker only sees its own local roster. For a
    single-process deployment (or the in-memory channel layer used in
    tests) it is exact; for multi-process production presence, back this
    with Redis (see the README "Scaling" section).
    """

    def __init__(self) -> None:
        self._rooms: dict[str, dict[str, str]] = defaultdict(dict)

    def add(self, room: str, channel: str, username: str) -> None:
        self._rooms[room][channel] = username

    def remove(self, room: str, channel: str) -> None:
        members = self._rooms.get(room)
        if members:
            members.pop(channel, None)
            if not members:
                self._rooms.pop(room, None)

    def members(self, room: str) -> list[str]:
        """Distinct, sorted display names currently in the room."""
        return sorted(set(self._rooms.get(room, {}).values()))


# Module-level singleton shared by every consumer instance in the process.
presence = PresenceRegistry()


class ChatConsumer(AsyncJsonWebsocketConsumer):
    """Handle the lifecycle of one client's connection to one room."""

    async def connect(self) -> None:
        self.room_slug = self.scope["url_route"]["kwargs"]["slug"]
        self.username = self._resolve_username()

        self.room = await self._get_room(self.room_slug)
        if self.room is None:
            # 4404: application-level "room not found" close code.
            await self.close(code=4404)
            return

        self.group_name = self.room.group_name
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()

        # Send the joining client a snapshot: recent history first, then
        # the current roster, so its UI can render immediately.
        history = await self._recent_messages(self.room)
        await self.send_json(
            {"type": "history", "room": self.room_slug, "messages": history}
        )

        presence.add(self.room_slug, self.channel_name, self.username)
        await self.send_json(
            {
                "type": "presence.state",
                "members": presence.members(self.room_slug),
                "count": len(presence.members(self.room_slug)),
            }
        )
        # The joining client already learned the roster from the
        # presence.state frame above, so announce the join to everyone
        # *except* the newcomer to avoid a redundant self-notification.
        await self._broadcast(
            {
                "type": "presence.join",
                "user": self.username,
                "members": presence.members(self.room_slug),
                "count": len(presence.members(self.room_slug)),
            },
            exclude_self=True,
        )

    async def disconnect(self, code: int) -> None:
        # ``connect`` may have closed early (unknown room) before a group
        # was joined; guard every attribute it would have set.
        group = getattr(self, "group_name", None)
        if group is None:
            return
        presence.remove(self.room_slug, self.channel_name)
        await self._broadcast(
            {
                "type": "presence.leave",
                "user": self.username,
                "members": presence.members(self.room_slug),
                "count": len(presence.members(self.room_slug)),
            }
        )
        await self.channel_layer.group_discard(group, self.channel_name)

    async def receive_json(self, content: Any, **kwargs: Any) -> None:
        """Dispatch an inbound client frame by its ``type`` field."""
        if not isinstance(content, dict):
            await self._error("Malformed frame: expected a JSON object.")
            return

        message_type = content.get("type")
        if message_type == "chat.message":
            await self._handle_chat_message(content)
        elif message_type == "typing":
            await self._handle_typing(content)
        elif message_type == "presence.ping":
            await self.send_json(
                {
                    "type": "presence.state",
                    "members": presence.members(self.room_slug),
                    "count": len(presence.members(self.room_slug)),
                }
            )
        else:
            await self._error(f"Unknown message type: {message_type!r}")

    # -- Inbound handlers ------------------------------------------------

    async def _handle_chat_message(self, content: dict[str, Any]) -> None:
        text = content.get("content")
        if not isinstance(text, str):
            await self._error("'content' must be a string.")
            return
        text = text.strip()
        if not text:
            await self._error("Cannot send an empty message.")
            return
        if len(text) > MAX_MESSAGE_LENGTH:
            await self._error(
                f"Message exceeds {MAX_MESSAGE_LENGTH} characters."
            )
            return

        message = await self._persist_message(self.room, self.username, text)
        await self._broadcast(
            {
                "type": "chat.message",
                "id": message.id,
                "room": self.room_slug,
                "author": message.author_name,
                "content": message.content,
                "created_at": message.created_at.isoformat(),
            }
        )

    async def _handle_typing(self, content: dict[str, Any]) -> None:
        state = content.get("state")
        if state not in {"start", "stop"}:
            await self._error("'state' must be 'start' or 'stop'.")
            return
        # Typing indicators are ephemeral: broadcast to everyone except the
        # sender, and never persist them.
        await self._broadcast(
            {"type": "typing", "user": self.username, "state": state},
            exclude_self=True,
        )

    # -- Group event handlers (invoked by the channel layer) -------------
    #
    # ``group_send`` routes a message to the handler named after its
    # ``type`` with dots replaced by underscores. Each handler simply
    # relays the payload to this consumer's own socket, honouring the
    # ``_exclude`` sender guard for events that should skip their origin.

    async def chat_message(self, event: dict[str, Any]) -> None:
        await self._relay(event)

    async def presence_join(self, event: dict[str, Any]) -> None:
        await self._relay(event)

    async def presence_leave(self, event: dict[str, Any]) -> None:
        await self._relay(event)

    async def typing(self, event: dict[str, Any]) -> None:
        await self._relay(event)

    async def system(self, event: dict[str, Any]) -> None:
        await self._relay(event)

    async def _relay(self, event: dict[str, Any]) -> None:
        if event.get("_exclude") == self.channel_name:
            return
        payload = {k: v for k, v in event.items() if not k.startswith("_")}
        await self.send_json(payload)

    # -- Helpers ---------------------------------------------------------

    async def _broadcast(
        self, payload: dict[str, Any], *, exclude_self: bool = False
    ) -> None:
        if exclude_self:
            payload = {**payload, "_exclude": self.channel_name}
        await self.channel_layer.group_send(self.group_name, payload)

    async def _error(self, detail: str) -> None:
        await self.send_json({"type": "error", "detail": detail})

    def _resolve_username(self) -> str:
        """Pick a display name from the authenticated user or query string.

        Authenticated sessions win. Otherwise a ``?username=`` query
        parameter is accepted (validated), falling back to an anonymous
        label derived from the channel name so the roster is never blank.
        """
        user = self.scope.get("user")
        if user is not None and getattr(user, "is_authenticated", False):
            return user.get_username()

        raw_qs = self.scope.get("query_string", b"").decode()
        for pair in raw_qs.split("&"):
            if pair.startswith("username="):
                from urllib.parse import unquote_plus

                candidate = unquote_plus(pair[len("username=") :]).strip()
                if _NAME_RE.match(candidate):
                    return candidate
        # Deterministic-ish anonymous handle.
        suffix = self.channel_name.split("!")[-1][:6] or "0000"
        return f"guest-{suffix}"

    # -- Database access (wrapped for the async event loop) --------------

    @database_sync_to_async
    def _get_room(self, slug: str) -> Room | None:
        return Room.objects.filter(slug=slug).first()

    @database_sync_to_async
    def _persist_message(
        self, room: Room, author_name: str, content: str
    ) -> Message:
        user = self.scope.get("user")
        author = user if getattr(user, "is_authenticated", False) else None
        return Message.objects.create(
            room=room,
            author=author,
            author_name=author_name,
            content=content,
        )

    @database_sync_to_async
    def _recent_messages(self, room: Room) -> list[dict[str, Any]]:
        # Fetch the newest N then present oldest-first for natural reading.
        rows = list(
            room.messages.order_by("-created_at", "-id")[:HISTORY_LIMIT]
        )
        rows.reverse()
        return [
            {
                "id": m.id,
                "author": m.author_name,
                "content": m.content,
                "created_at": m.created_at.isoformat(),
            }
            for m in rows
        ]
