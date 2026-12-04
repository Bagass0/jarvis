"""Mesures en direct du monitoring, côté API.

Le worker publie une mesure toutes les 2 s sur le canal Postgres `monitoring_live` (NOTIFY).
Chaque processus de l'API l'écoute avec UNE connexion (ouverte à la première page Monitoring)
et la redistribue aux pages ouvertes. Les dernières minutes sont gardées en mémoire : une page
qui s'ouvre affiche tout de suite une courbe, sans attendre.
"""

import asyncio
import json
import logging
from collections import deque
from collections.abc import AsyncIterator
from typing import Any

import asyncpg

from app.core.config import get_settings
from app.services.monitoring import LIVE_CHANNEL

logger = logging.getLogger("jarvis.monitoring")

HISTORY = 90  # mesures gardées : 3 min à une mesure toutes les 2 s
KEEPALIVE_SECONDS = 15


class LiveHub:
    def __init__(self) -> None:
        self.history: deque[dict[str, Any]] = deque(maxlen=HISTORY)
        self.subscribers: set[asyncio.Queue[dict[str, Any]]] = set()
        self.connection: asyncpg.Connection | None = None
        self.lock = asyncio.Lock()

    def _on_notify(self, _conn: Any, _pid: int, _channel: str, payload: str) -> None:
        try:
            data = json.loads(payload)
        except ValueError:
            return
        self.history.append(data)
        for queue in self.subscribers:
            if queue.full():  # page trop lente : on jette la plus ancienne mesure
                queue.get_nowait()
            queue.put_nowait(data)

    async def _ensure_listening(self) -> None:
        async with self.lock:
            if self.connection is not None and not self.connection.is_closed():
                return
            settings = get_settings()
            self.history.clear()
            self.connection = await asyncpg.connect(
                user=settings.postgres_user,
                password=settings.postgres_password,
                host=settings.postgres_host,
                port=settings.postgres_port,
                database=settings.postgres_db,
            )
            await self.connection.add_listener(LIVE_CHANNEL, self._on_notify)

    async def stream(self) -> AsyncIterator[dict[str, Any] | None]:
        """Les mesures récentes, puis chaque nouvelle mesure. None = rien depuis 15 s
        (l'appelant envoie de quoi garder la connexion ouverte)."""
        await self._ensure_listening()
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=30)
        self.subscribers.add(queue)
        try:
            yield {"type": "history", "readings": list(self.history)}
            while True:
                try:
                    reading = await asyncio.wait_for(queue.get(), KEEPALIVE_SECONDS)
                except TimeoutError:
                    if self.connection is None or self.connection.is_closed():
                        await self._ensure_listening()  # base redémarrée : on se réabonne
                    yield None
                    continue
                yield {"type": "reading", "reading": reading}
        finally:
            self.subscribers.discard(queue)


hub = LiveHub()
