"""Cola de concurrencia FIFO en memoria (SPEC sección 7).

Un slot se ocupa por sesión completa (desde que el WS es aceptado y activado
hasta que cierra). Si se alcanza MAX_CONCURRENT_SESSIONS, las conexiones
nuevas esperan en cola y reciben actualizaciones de posición cada vez que
su posición cambia.
"""
import asyncio
import logging
from collections import deque
from dataclasses import dataclass, field
from typing import Awaitable, Callable

from app.config import settings

logger = logging.getLogger(__name__)

PositionCallback = Callable[[int, int], Awaitable[None]]


@dataclass
class QueueTicket:
    """Representa una conexión en espera o activa."""

    position: int = -1  # 0 = activa, >0 = posición en cola (1-based)
    event: asyncio.Event = field(default_factory=asyncio.Event)
    on_position: PositionCallback | None = None


class QueueManager:
    """Gestor de concurrencia: máximo de sesiones activas + cola FIFO."""

    def __init__(
        self,
        max_concurrent: int | None = None,
        avg_turn_seconds: int | None = None,
    ) -> None:
        self.max_concurrent = max_concurrent or settings.MAX_CONCURRENT_SESSIONS
        self.avg_turn_seconds = avg_turn_seconds or settings.AVG_TURN_SECONDS
        self._active = 0
        self._queue: deque[QueueTicket] = deque()
        self._lock = asyncio.Lock()

    @property
    def active_count(self) -> int:
        return self._active

    @property
    def queued_count(self) -> int:
        return len(self._queue)

    async def acquire(
        self, on_position: PositionCallback | None = None
    ) -> QueueTicket:
        """Pide un slot. Si no hay, encola y notifica la posición inicial."""
        async with self._lock:
            if self._active < self.max_concurrent:
                self._active += 1
                return QueueTicket(position=0)

            ticket = QueueTicket(on_position=on_position)
            self._queue.append(ticket)
            ticket.position = len(self._queue)
            if on_position is not None:
                try:
                    await on_position(
                        ticket.position, ticket.position * self.avg_turn_seconds
                    )
                except Exception:  # noqa: BLE001
                    logger.warning("Fallo al notificar posición en cola", exc_info=True)
            return ticket

    async def wait_active(self, ticket: QueueTicket) -> None:
        """Bloquea hasta que el ticket es activado (si estaba en cola)."""
        if ticket.position == 0:
            return
        await ticket.event.wait()

    async def release(self, ticket: QueueTicket) -> None:
        """Libera un slot (sesión terminada) y promueve el siguiente en cola."""
        async with self._lock:
            if ticket.position == 0:
                self._active = max(0, self._active - 1)
            elif ticket in self._queue:
                self._queue.remove(ticket)

            await self._promote_locked()

    async def cancel(self, ticket: QueueTicket) -> None:
        """Quita de la cola un cliente que se desconectó antes de ser activado."""
        async with self._lock:
            if ticket in self._queue:
                self._queue.remove(ticket)
                await self._promote_locked()

    async def _promote_locked(self) -> None:
        """Activa los tickets en cola que correspondan y notifica posiciones."""
        # Activar tantas sesiones en cola como slots libres haya.
        while self._queue and self._active < self.max_concurrent:
            nxt = self._queue.popleft()
            self._active += 1
            nxt.position = 0
            nxt.event.set()
            if nxt.on_position is not None:
                try:
                    await nxt.on_position(0, 0)
                except Exception:  # noqa: BLE001
                    logger.warning(
                        "Fallo al notificar activación de sesión", exc_info=True
                    )
            logger.info("Sesión en cola activada (slots activos: %d)", self._active)

        # Re-notificar posiciones de los que quedan esperando.
        await self._notify_positions_locked()

    async def _notify_positions_locked(self) -> None:
        """Notifica a cada ticket en cola su nueva posición y espera estimada."""
        for i, ticket in enumerate(self._queue, start=1):
            ticket.position = i
            if ticket.on_position is not None:
                try:
                    await ticket.on_position(i, i * self.avg_turn_seconds)
                except Exception:  # noqa: BLE001
                    logger.warning("Fallo al notificar posición en cola", exc_info=True)


queue_manager = QueueManager()
