"""Event bus interface for chat / game events between connections.

Step 1-6: InMemoryBus (single instance). Step 7: RedisBus (pub/sub across instances).
Either way, delivery is best effort. The bus is NEVER the record of truth (rule 7):
clients detect gaps via `seq` and resync from Postgres.
"""

import asyncio
import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import Any, Protocol

log = logging.getLogger(__name__)

Handler = Callable[[dict[str, Any]], Awaitable[None]]


class EventBus(Protocol):
    async def publish(self, channel: str, event: dict[str, Any]) -> None: ...

    def subscribe(self, channel: str, handler: Handler) -> None: ...

    def unsubscribe(self, channel: str, handler: Handler) -> None: ...


class InMemoryBus:
    def __init__(self) -> None:
        self._subs: dict[str, list[Handler]] = defaultdict(list)

    async def publish(self, channel: str, event: dict[str, Any]) -> None:
        handlers = list(self._subs.get(channel, ()))
        results = await asyncio.gather(*(h(event) for h in handlers), return_exceptions=True)
        for r in results:
            if isinstance(r, Exception):
                # one broken subscriber must not break the others
                log.error("bus handler failed on %s: %r", channel, r)

    def subscribe(self, channel: str, handler: Handler) -> None:
        self._subs[channel].append(handler)

    def unsubscribe(self, channel: str, handler: Handler) -> None:
        if handler in self._subs.get(channel, []):
            self._subs[channel].remove(handler)
            if not self._subs[channel]:
                del self._subs[channel]
