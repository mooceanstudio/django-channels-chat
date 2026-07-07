"""Persistence models for chat rooms and messages."""
from __future__ import annotations

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.text import slugify


class Room(models.Model):
    """A named chat room that groups a stream of messages.

    The ``slug`` doubles as the channel-layer group key, so it must be
    stable and URL/identifier safe.
    """

    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=140, unique=True, db_index=True)
    topic = models.CharField(max_length=255, blank=True, default="")
    is_private = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.name

    def save(self, *args, **kwargs) -> None:
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    @property
    def group_name(self) -> str:
        """Channel-layer group name used to broadcast to this room."""
        return f"chat.room.{self.slug}"


class Message(models.Model):
    """A single chat message persisted for history replay."""

    room = models.ForeignKey(
        Room, related_name="messages", on_delete=models.CASCADE
    )
    # Author name is stored denormalised so history survives even if an
    # anonymous/ephemeral display name was used. When an authenticated
    # user is present we also keep the FK for auditing.
    author_name = models.CharField(max_length=80)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        related_name="chat_messages",
        on_delete=models.SET_NULL,
    )
    content = models.TextField()
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [
            models.Index(fields=["room", "created_at"]),
        ]

    def __str__(self) -> str:  # pragma: no cover - trivial
        preview = self.content[:32]
        return f"{self.author_name}: {preview}"
