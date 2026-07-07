"""Tests for the read-only REST surface."""
import pytest
from rest_framework.test import APIClient

from chat.models import Message, Room


@pytest.fixture
def api():
    return APIClient()


@pytest.mark.django_db
def test_room_list_includes_message_counts(api, room):
    Message.objects.create(room=room, author_name="a", content="one")
    Message.objects.create(room=room, author_name="b", content="two")

    resp = api.get("/api/rooms/")
    assert resp.status_code == 200
    body = resp.json()
    assert body["count"] == 1
    entry = body["results"][0]
    assert entry["slug"] == "general"
    assert entry["message_count"] == 2


@pytest.mark.django_db
def test_room_detail_by_slug(api, room):
    resp = api.get(f"/api/rooms/{room.slug}/")
    assert resp.status_code == 200
    assert resp.json()["name"] == "General"


@pytest.mark.django_db
def test_room_detail_missing_returns_404(api):
    assert api.get("/api/rooms/ghost/").status_code == 404


@pytest.mark.django_db
def test_history_is_ordered_oldest_first(api, room):
    Message.objects.create(room=room, author_name="a", content="first")
    Message.objects.create(room=room, author_name="a", content="second")

    resp = api.get(f"/api/rooms/{room.slug}/messages/")
    assert resp.status_code == 200
    results = resp.json()["results"]
    assert [m["content"] for m in results] == ["first", "second"]


@pytest.mark.django_db
def test_history_missing_room_returns_404(api):
    assert api.get("/api/rooms/ghost/messages/").status_code == 404


@pytest.mark.django_db
def test_history_pagination_limit(api, room):
    for i in range(5):
        Message.objects.create(room=room, author_name="a", content=str(i))

    resp = api.get(f"/api/rooms/{room.slug}/messages/?limit=2")
    body = resp.json()
    assert body["count"] == 5
    assert len(body["results"]) == 2
