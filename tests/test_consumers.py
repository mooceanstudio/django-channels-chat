"""
Consumer tests driven by Channels' ``WebsocketCommunicator``.

These exercise the real async code path end to end: the in-memory channel
layer, group broadcast, message persistence, presence, and typing events.

``transaction=True`` is required because the consumer touches the ORM from
a worker thread (via ``database_sync_to_async``); it must see rows the test
committed, which only works outside the default per-test transaction.
"""
import pytest
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator

from chat.models import Message
from chat.routing import websocket_urlpatterns

# Applied to every test in the module.
pytestmark = [pytest.mark.asyncio, pytest.mark.django_db(transaction=True)]


def build_application():
    """A bare URLRouter application (no Origin validation) for tests."""
    return URLRouter(websocket_urlpatterns)


async def connect(slug: str, username: str | None = None):
    """Open and accept a communicator against a room; return it."""
    path = f"/ws/chat/{slug}/"
    if username:
        path += f"?username={username}"
    communicator = WebsocketCommunicator(build_application(), path)
    connected, _ = await communicator.connect()
    assert connected is True
    return communicator


async def drain_until(communicator, wanted_type, *, limit=10):
    """Read frames until one of ``wanted_type`` arrives; return it."""
    for _ in range(limit):
        frame = await communicator.receive_json_from()
        if frame["type"] == wanted_type:
            return frame
    raise AssertionError(f"Never received a {wanted_type!r} frame")


async def test_connect_sends_history_and_presence(room):
    comm = await connect(room.slug, "alice")

    history = await comm.receive_json_from()
    assert history["type"] == "history"
    assert history["messages"] == []

    state = await comm.receive_json_from()
    assert state["type"] == "presence.state"
    assert state["members"] == ["alice"]
    assert state["count"] == 1

    await comm.disconnect()


async def test_unknown_room_is_rejected_with_code(db):
    communicator = WebsocketCommunicator(
        build_application(), "/ws/chat/does-not-exist/?username=x"
    )
    connected, code = await communicator.connect()
    assert connected is False
    assert code == 4404


async def test_message_is_broadcast_and_persisted(room):
    alice = await connect(room.slug, "alice")
    bob = await connect(room.slug, "bob")

    # Clear the join/history noise for both sockets.
    await drain_until(alice, "presence.state")
    await drain_until(bob, "presence.state")

    await alice.send_json_to({"type": "chat.message", "content": "hi bob"})

    alice_msg = await drain_until(alice, "chat.message")
    bob_msg = await drain_until(bob, "chat.message")
    assert alice_msg["content"] == "hi bob"
    assert alice_msg["author"] == "alice"
    assert bob_msg["content"] == "hi bob"
    assert alice_msg["id"] == bob_msg["id"]

    # Persisted exactly once.
    count = await _amessage_count(room.id)
    assert count == 1

    await alice.disconnect()
    await bob.disconnect()


async def test_empty_message_is_rejected(room):
    comm = await connect(room.slug, "alice")
    await drain_until(comm, "presence.state")

    await comm.send_json_to({"type": "chat.message", "content": "   "})
    err = await drain_until(comm, "error")
    assert "empty" in err["detail"].lower()

    assert await _amessage_count(room.id) == 0
    await comm.disconnect()


async def test_overlong_message_is_rejected(room):
    comm = await connect(room.slug, "alice")
    await drain_until(comm, "presence.state")

    await comm.send_json_to(
        {"type": "chat.message", "content": "x" * 5000}
    )
    err = await drain_until(comm, "error")
    assert "exceeds" in err["detail"].lower()
    await comm.disconnect()


async def test_unknown_type_yields_error(room):
    comm = await connect(room.slug, "alice")
    await drain_until(comm, "presence.state")

    await comm.send_json_to({"type": "nonsense"})
    err = await drain_until(comm, "error")
    assert err["type"] == "error"
    await comm.disconnect()


async def test_typing_is_relayed_to_others_not_sender(room):
    alice = await connect(room.slug, "alice")
    await drain_until(alice, "presence.state")

    bob = await connect(room.slug, "bob")
    await drain_until(bob, "presence.state")
    # bob's arrival queues a presence.join on alice's socket; consume it so
    # the receive_nothing assertion below only sees typing traffic.
    await drain_until(alice, "presence.join")

    await alice.send_json_to({"type": "typing", "state": "start"})

    typing = await drain_until(bob, "typing")
    assert typing["user"] == "alice"
    assert typing["state"] == "start"

    # Sender must not receive its own typing echo.
    assert await alice.receive_nothing(timeout=0.2) is True

    await alice.disconnect()
    await bob.disconnect()


async def test_presence_join_and_leave_are_broadcast(room):
    alice = await connect(room.slug, "alice")
    await drain_until(alice, "presence.state")

    bob = await connect(room.slug, "bob")
    join = await drain_until(alice, "presence.join")
    assert join["user"] == "bob"
    assert set(join["members"]) == {"alice", "bob"}
    assert join["count"] == 2

    await bob.disconnect()
    leave = await drain_until(alice, "presence.leave")
    assert leave["user"] == "bob"
    assert leave["members"] == ["alice"]
    assert leave["count"] == 1

    await alice.disconnect()


async def test_history_replays_persisted_messages(room):
    await _acreate_message(room.id, "seed", "earlier message")

    comm = await connect(room.slug, "alice")
    history = await comm.receive_json_from()
    assert history["type"] == "history"
    assert len(history["messages"]) == 1
    assert history["messages"][0]["content"] == "earlier message"
    await comm.disconnect()


# -- async ORM helpers -------------------------------------------------------

from channels.db import database_sync_to_async  # noqa: E402


@database_sync_to_async
def _amessage_count(room_id: int) -> int:
    return Message.objects.filter(room_id=room_id).count()


@database_sync_to_async
def _acreate_message(room_id: int, author: str, content: str) -> None:
    Message.objects.create(
        room_id=room_id, author_name=author, content=content
    )
