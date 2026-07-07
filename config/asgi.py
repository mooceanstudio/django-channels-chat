"""
ASGI entrypoint.

This is the real server entrypoint. It routes plain HTTP through Django's
ASGI application and WebSocket connections through the Channels stack
defined in ``chat.routing``.
"""
import os

# Settings must be configured before importing anything that touches the
# Django app registry (models, consumers, routing).
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

from django.core.asgi import get_asgi_application  # noqa: E402

# Initialise Django's app registry up front so imports below succeed.
django_asgi_app = get_asgi_application()

from channels.auth import AuthMiddlewareStack  # noqa: E402
from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402
from channels.security.websocket import (  # noqa: E402
    AllowedHostsOriginValidator,
)

from chat.routing import websocket_urlpatterns  # noqa: E402

application = ProtocolTypeRouter(
    {
        "http": django_asgi_app,
        "websocket": AllowedHostsOriginValidator(
            AuthMiddlewareStack(URLRouter(websocket_urlpatterns))
        ),
    }
)
