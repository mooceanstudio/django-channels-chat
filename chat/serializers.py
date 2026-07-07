"""DRF serializers for the read-only REST surface."""
from rest_framework import serializers

from .models import Message, Room


class RoomSerializer(serializers.ModelSerializer):
    message_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Room
        fields = [
            "id",
            "name",
            "slug",
            "topic",
            "is_private",
            "created_at",
            "message_count",
        ]


class MessageSerializer(serializers.ModelSerializer):
    class Meta:
        model = Message
        fields = ["id", "room", "author_name", "content", "created_at"]
