"""Shared pytest fixtures."""
import pytest

from chat.consumers import presence
from chat.models import Room


@pytest.fixture(autouse=True)
def reset_presence():
    """Clear the process-global presence roster around every test.

    The registry is a module-level singleton shared by all consumer
    instances, so state can leak between tests (especially when a failing
    assertion skips a communicator's ``disconnect``). Resetting keeps each
    test hermetic.
    """
    presence._rooms.clear()
    yield
    presence._rooms.clear()


@pytest.fixture
def room(db):
    """A persisted room usable by consumer and API tests."""
    return Room.objects.create(
        name="General", slug="general", topic="Company-wide chat"
    )
