# Django Channels Chat

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Django](https://img.shields.io/badge/Django-6.0-092E20?logo=django&logoColor=white)](https://www.djangoproject.com/)
[![Channels](https://img.shields.io/badge/Channels-4.3-0C4B33)](https://channels.readthedocs.io/)
[![Tests](https://img.shields.io/badge/tests-19%20passing-2ea44f)](#testing)
[![License](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Real-time chat and notifications built on **Django + Django Channels (ASGI)**.
Fully asynchronous WebSocket consumers power multi-room messaging with live
**presence**, **typing indicators**, and **message history** — backed by a
channel-layer group broadcast that runs on an in-memory layer for
development/tests and swaps to Redis for production with a single environment
variable.

A read-only **Django REST Framework** API exposes rooms and paginated history,
and a dependency-free **vanilla-JS** page demonstrates the whole thing in the
browser.

---

## Highlights

- **Async consumers** — `AsyncJsonWebsocketConsumer` handling connect,
  receive, disconnect, and channel-layer group events without blocking the
  event loop. All ORM access is marshalled through `database_sync_to_async`.
- **Channel-layer broadcast** — every message, join, leave, and typing event
  fans out to a room's group. In-memory layer for dev/CI; Redis for prod.
- **Live presence** — an authoritative per-process roster reports who is online
  and emits join/leave events; the newcomer receives a full snapshot on connect.
- **Typing indicators** — ephemeral `start`/`stop` events relayed to everyone
  except the sender and never persisted.
- **Message persistence & replay** — messages are stored and the most recent
  history is streamed to a client the instant it connects.
- **REST surface (DRF)** — list rooms (with message counts), fetch a room, and
  page through history, with limit/offset pagination.
- **Origin-validated sockets** — `AllowedHostsOriginValidator` +
  `AuthMiddlewareStack` in front of the WebSocket router.
- **Tested for real** — 19 tests, including consumer tests driven by Channels'
  `WebsocketCommunicator` under `pytest-asyncio`.

---

## Architecture

```
                       ┌──────────────────────────────────────────┐
   Browser  ──HTTP──▶  │  Daphne (ASGI)                           │
   (vanilla │          │   ├── http      → Django views + DRF API │
    JS)      ──WS──▶   │   └── websocket → OriginValidator        │
                       │                    → AuthMiddlewareStack  │
                       │                     → URLRouter           │
                       │                      → ChatConsumer       │
                       └───────────────┬──────────────────────────┘
                                       │  group_send / group_add
                                ┌──────▼───────┐
                                │ Channel Layer│  in-memory (dev/tests)
                                │  (pub/sub)   │  or Redis (production)
                                └──────┬───────┘
                                       │ broadcast to every member
                        ┌──────────────┴──────────────┐
                     ChatConsumer  ChatConsumer   ChatConsumer
                       (tab A)       (tab B)        (tab C)
```

### WebSocket wire protocol

Connect to `ws/chat/<room-slug>/` (optionally `?username=<name>`).

**Client → server**

| Frame | Payload |
| ----- | ------- |
| Send a message | `{"type": "chat.message", "content": "hello"}` |
| Typing status  | `{"type": "typing", "state": "start" \| "stop"}` |
| Presence ping  | `{"type": "presence.ping"}` |

**Server → client**

| Frame | Emitted when |
| ----- | ------------ |
| `history` | On connect — the last 50 messages, oldest first |
| `chat.message` | A message is broadcast to the room |
| `presence.state` | On connect — the current roster snapshot |
| `presence.join` / `presence.leave` | Someone joins or leaves |
| `typing` | Another member starts/stops typing |
| `error` | The inbound frame was invalid |

Invalid rooms are rejected at connect time with application close code
**`4404`**.

---

## Demo UI

```
┌────────────┬─────────────────────────────────────┬────────────┐
│ Channels   │  # Engineering            connected  │  Online  2 │
│ Chat       │  ---------------------------------   │  • dev-lead│
│            │  dev-lead · 09:14                     │  • sam     │
│ name: sam  │    WebSocket p95 latency is 40ms      │            │
│            │                       sam · 09:15     │            │
│ Rooms      │              That refactor paid off ▐ │            │
│ # General 2│  ---------------------------------   │            │
│ # Engineer.│  dev-lead is typing…                  │            │
│ # Random   │  [ Message…                    ][Send]│            │
└────────────┴─────────────────────────────────────┴────────────┘
```

Open the same room in two browser tabs (or two names) to watch messages,
presence, and typing indicators update live.

---

## Tech stack

| Layer | Choice |
| ----- | ------ |
| Language | Python 3.12 |
| Web framework | Django 6.0 |
| Realtime | Django Channels 4.3 (ASGI) |
| ASGI server | Daphne |
| API | Django REST Framework |
| Channel layer | In-memory (dev/tests) · Redis (prod) |
| Database | SQLite (dev) · any Django-supported DB (prod) |
| Client | Vanilla JavaScript (no build step) |
| Tests | pytest · pytest-django · pytest-asyncio · `WebsocketCommunicator` |

---

## Getting started

### Prerequisites

- Python 3.12+

### Setup

```bash
# 1. Create and activate a virtual environment (kept inside the repo, gitignored)
python3 -m venv .venv
source .venv/bin/activate

# 2. Install dependencies (use requirements-dev.txt to include the test tools)
pip install -r requirements-dev.txt

# 3. Apply migrations
python manage.py migrate

# 4. Seed a few demo rooms and sample messages
python manage.py seed_rooms --with-messages

# 5. Run the ASGI server (serves HTTP *and* WebSockets)
python -m daphne -b 127.0.0.1 -p 8000 config.asgi:application
#   ...or, equivalently, via Django's Channels-aware runserver:
# python manage.py runserver 127.0.0.1:8000
```

Open <http://127.0.0.1:8000/> and start chatting. Open a second tab to see
realtime updates.

### REST API

```bash
curl http://127.0.0.1:8000/api/rooms/                       # list rooms
curl http://127.0.0.1:8000/api/rooms/general/              # one room
curl http://127.0.0.1:8000/api/rooms/general/messages/     # paginated history
curl "http://127.0.0.1:8000/api/rooms/general/messages/?limit=20&offset=40"
```

---

## Testing

The suite exercises the real async code path — the in-memory channel layer,
group broadcast, persistence, presence, and typing — through Channels'
`WebsocketCommunicator`.

```bash
pip install -r requirements-dev.txt
pytest            # 19 passed
pytest -v         # verbose, per-test names
```

Consumer tests run with `django_db(transaction=True)` because the consumer
touches the ORM from a worker thread and must observe committed rows.

---

## Configuration

All configuration is environment-driven (`config/settings.py`):

| Variable | Default | Purpose |
| -------- | ------- | ------- |
| `DJANGO_DEBUG` | `True` | Debug mode toggle |
| `DJANGO_SECRET_KEY` | dev key | Secret key (set in production) |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1,0.0.0.0` | Allowed hosts / WS origins |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | _(empty)_ | Trusted origins for HTTPS forms |
| `REDIS_URL` | _(unset)_ | When set, switch the channel layer to Redis |
| `DATABASE_NAME` | `db.sqlite3` | SQLite database path |

---

## Scaling to production

The default in-memory channel layer is perfect for development and tests but
lives inside a single process. To run multiple ASGI workers (or multiple
machines) and still broadcast across all of them:

1. Install the Redis layer (already listed, commented, in `requirements.txt`):
   ```bash
   pip install channels-redis
   ```
2. Point the app at Redis:
   ```bash
   export REDIS_URL=redis://localhost:6379/0
   ```
   `config/settings.py` automatically selects `RedisChannelLayer` when
   `REDIS_URL` is present.

**Presence note:** the presence roster in `chat/consumers.py` is authoritative
per process. For multi-process presence, replace the in-memory
`PresenceRegistry` with a Redis-backed set keyed by room — the consumer already
funnels every add/remove/read through that one class, so it is the single seam
to change.

---

## Project structure

```
django-channels-chat/
├── config/
│   ├── settings.py        # Environment-driven settings (layer, DB, DRF)
│   ├── asgi.py            # ASGI entrypoint: HTTP + WebSocket protocol router
│   ├── wsgi.py            # WSGI entrypoint for sync tooling
│   └── urls.py            # Root URL conf (admin, /api/, demo page)
├── chat/
│   ├── consumers.py      # Async ChatConsumer + PresenceRegistry
│   ├── routing.py        # WebSocket URL patterns
│   ├── models.py         # Room, Message
│   ├── serializers.py    # DRF serializers
│   ├── views.py          # REST views + demo page
│   ├── api_urls.py       # /api/ routes
│   ├── urls.py           # demo page route
│   ├── admin.py          # Django admin registration
│   ├── management/commands/seed_rooms.py
│   └── templates/chat/index.html   # Vanilla-JS demo client
├── tests/
│   ├── conftest.py       # Fixtures (+ presence reset)
│   ├── test_consumers.py # WebsocketCommunicator async tests
│   ├── test_api.py       # DRF endpoint tests
│   └── test_models.py    # Model tests
├── requirements.txt
├── requirements-dev.txt
├── pytest.ini
├── manage.py
└── LICENSE
```

---

## License

Released under the [MIT License](LICENSE). Copyright (c) 2026 mooceanstudio.
