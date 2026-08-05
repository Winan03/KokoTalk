"""Tests de la Fase 4: cola de concurrencia FIFO (SPEC sección 7)."""
import asyncio
import unittest

from app.services.queue_manager import QueueManager


class QueueManagerTestCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.qm = QueueManager(max_concurrent=2, avg_turn_seconds=30)

    async def test_first_two_are_active_immediately(self):
        positions = []
        t1 = await self.qm.acquire()
        t2 = await self.qm.acquire()
        positions.append(t1.position)
        positions.append(t2.position)
        self.assertEqual(positions, [0, 0])
        self.assertEqual(self.qm.active_count, 2)
        self.assertEqual(self.qm.queued_count, 0)

    async def test_third_waits_in_queue_with_position(self):
        notifications = []

        async def on_pos(position, wait_s):
            notifications.append((position, wait_s))

        await self.qm.acquire()
        await self.qm.acquire()
        t3 = await self.qm.acquire(on_position=on_pos)
        self.assertEqual(t3.position, 1)
        self.assertEqual(self.qm.queued_count, 1)
        self.assertEqual(notifications, [(1, 30)])  # pos 1 * 30s

    async def test_release_promotes_next_and_notifies_position_changes(self):
        notifications = []

        async def on_pos(position, wait_s):
            notifications.append((position, wait_s))

        t1 = await self.qm.acquire()
        t2 = await self.qm.acquire()
        t3 = await self.qm.acquire(on_position=on_pos)
        t4 = await self.qm.acquire(on_position=on_pos)

        self.assertEqual(t3.position, 1)
        self.assertEqual(t4.position, 2)

        await self.qm.release(t1)  # libera slot -> t3 se activa

        # t3 activado, t4 ahora en posición 1
        self.assertEqual(t3.position, 0)
        self.assertTrue(t3.event.is_set())
        self.assertEqual(t4.position, 1)
        # t3 recibe activación (0,0); t4 re-notificado en posición 1
        self.assertEqual(notifications, [(1, 30), (2, 60), (0, 0), (1, 30)])

    async def test_wait_active_returns_when_promoted(self):
        t1 = await self.qm.acquire()
        t2 = await self.qm.acquire()
        t3 = await self.qm.acquire()

        async def release_first():
            await asyncio.sleep(0.05)
            await self.qm.release(t1)

        await asyncio.gather(release_first(), self.qm.wait_active(t3))
        self.assertEqual(t3.position, 0)
        self.assertEqual(self.qm.active_count, 2)
        self.assertEqual(self.qm.queued_count, 0)

    async def test_cancel_waiting_session_releases_nothing_but_removes_from_queue(self):
        t1 = await self.qm.acquire()
        await self.qm.acquire()
        t3 = await self.qm.acquire()
        t4 = await self.qm.acquire()
        self.assertEqual(self.qm.queued_count, 2)

        # t3 se desconecta mientras espera
        await self.qm.release(t3)
        self.assertEqual(self.qm.queued_count, 1)
        self.assertEqual(t4.position, 1)
        # t1 sigue activo, un slot libre, t4 no se activa (solo 1 libre)
        self.assertEqual(t4.position, 1)
        self.assertEqual(self.qm.active_count, 2)


if __name__ == "__main__":
    unittest.main()
