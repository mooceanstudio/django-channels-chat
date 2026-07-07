"""Seed a handful of demo rooms (and optional sample messages).

Run with::

    python manage.py seed_rooms
    python manage.py seed_rooms --with-messages
"""
from __future__ import annotations

from django.core.management.base import BaseCommand

from chat.models import Message, Room

DEMO_ROOMS = [
    ("General", "Company-wide chit-chat and announcements"),
    ("Engineering", "Ship logs, incidents, and code talk"),
    ("Random", "Off-topic, memes, and watercooler moments"),
    ("Support", "Customer questions triaged by the on-call team"),
]

SAMPLE_MESSAGES = [
    ("General", "ops-bot", "Deploy 2026.7.1 rolled out to production."),
    ("General", "priya", "Nice, dashboards look healthy on my end."),
    ("Engineering", "dev-lead", "WebSocket p95 latency is down to 40ms."),
    ("Engineering", "sam", "That async consumer refactor really paid off."),
    ("Support", "on-call", "Ticket #4821 resolved, closing the thread."),
]


class Command(BaseCommand):
    help = "Create demo chat rooms and optional sample messages."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--with-messages",
            action="store_true",
            help="Also insert a few sample messages per room.",
        )

    def handle(self, *args, **options) -> None:
        created = 0
        for name, topic in DEMO_ROOMS:
            room, was_created = Room.objects.get_or_create(
                name=name, defaults={"topic": topic}
            )
            created += int(was_created)
        self.stdout.write(
            self.style.SUCCESS(
                f"Rooms ready ({created} created, "
                f"{len(DEMO_ROOMS) - created} already existed)."
            )
        )

        if options["with_messages"]:
            inserted = 0
            for room_name, author, content in SAMPLE_MESSAGES:
                room = Room.objects.get(name=room_name)
                if not room.messages.filter(content=content).exists():
                    Message.objects.create(
                        room=room, author_name=author, content=content
                    )
                    inserted += 1
            self.stdout.write(
                self.style.SUCCESS(f"Inserted {inserted} sample messages.")
            )
