"""REST API routes (mounted under /api/)."""
from django.urls import path

from . import views

app_name = "chat-api"

urlpatterns = [
    path("rooms/", views.RoomListView.as_view(), name="room-list"),
    path(
        "rooms/<slug:slug>/",
        views.RoomDetailView.as_view(),
        name="room-detail",
    ),
    path(
        "rooms/<slug:slug>/messages/",
        views.RoomHistoryView.as_view(),
        name="room-history",
    ),
]
