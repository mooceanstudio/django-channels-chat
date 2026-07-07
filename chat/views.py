"""HTTP views: a read-only REST API plus the demo client page."""
from __future__ import annotations

from django.db.models import Count
from django.shortcuts import render
from rest_framework import generics
from rest_framework.exceptions import NotFound

from .models import Message, Room
from .serializers import MessageSerializer, RoomSerializer


class RoomListView(generics.ListAPIView):
    """List all rooms with their persisted message counts."""

    serializer_class = RoomSerializer

    def get_queryset(self):
        return Room.objects.annotate(message_count=Count("messages"))


class RoomDetailView(generics.RetrieveAPIView):
    """Retrieve a single room by slug."""

    serializer_class = RoomSerializer
    lookup_field = "slug"

    def get_queryset(self):
        return Room.objects.annotate(message_count=Count("messages"))


class RoomHistoryView(generics.ListAPIView):
    """Paginated message history for a room, oldest first."""

    serializer_class = MessageSerializer

    def get_queryset(self):
        slug = self.kwargs["slug"]
        if not Room.objects.filter(slug=slug).exists():
            raise NotFound(f"No room with slug '{slug}'.")
        return Message.objects.filter(room__slug=slug).select_related("room")


def index(request):
    """Render the vanilla-JS demo client."""
    rooms = Room.objects.annotate(message_count=Count("messages"))
    return render(request, "chat/index.html", {"rooms": rooms})
