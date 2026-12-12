from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

import httpx
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.deps import get_current_user
from app.config import Settings
import app.main as main
from app.models import ConnectDevice, ConnectSettings, DisplayPreference


class AppLifecycleTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.settings = Settings(_env_file=None, led_transport="mock", dht_enabled=False, connect_bind="",
                                 mapping_state_file=str(Path(directory.name) / "mapping.json"), asset_directory=str(Path(directory.name) / "assets"))
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        self.external = Mock(cache={}, start=AsyncMock(), stop=AsyncMock(), _tasks=[], _running=False, settings=self.settings)
        self.wall = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
        self.enterContext(patch.object(main, "datetime")).now.side_effect = lambda zone: self.wall.astimezone(zone)
        self.enterContext(patch.object(main.DisplayService, "_stage_now", side_effect=lambda: self.wall))
        for name, replacement in (("settings", self.settings), ("engine", self.engine), ("SessionLocal", self.sessions)):
            patcher = patch.object(main, name, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.object(main, "ExternalDataService", return_value=self.external)
        patcher.start()
        self.addCleanup(patcher.stop)
        main.app.dependency_overrides[get_current_user] = lambda: "test-user"
        self.addCleanup(main.app.dependency_overrides.pop, get_current_user)

    async def test_full_lifespan_with_database_and_mock_display(self):
        async with main.lifespan(main.app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test") as client:
                result = await client.get("/api/debug/led/metrics")
                self.assertEqual(result.status_code, 200)
                self.assertEqual(result.json()["result"]["transport"], "mock")
                self.assertEqual((await client.post("/api/display/text", json={"text": "PIXEL", "seconds": 2})).status_code, 200)
                self.assertEqual((await client.get("/api/debug/status")).status_code, 200)
                display = main.app.state.display_service
                self.assertEqual(display.target_fps, 30)
        self.assertFalse(display._running)
        self.assertTrue(display._task.done())
        self.external.stop.assert_awaited_once()

    async def test_initialization_failure_closes_initialized_driver(self):
        driver = Mock()
        with patch.object(main, "LEDDriver", return_value=driver), patch.object(main, "LEDMapper", side_effect=RuntimeError("mapping failure")):
            with self.assertRaisesRegex(RuntimeError, "mapping failure"):
                async with main.lifespan(main.app):
                    pass
        driver.close.assert_called_once()
        self.external.stop.assert_awaited_once()

    async def test_saved_zero_brightness_is_loaded_before_driver_initialization(self):
        self.settings.led_brightness = 12
        async with self.engine.begin() as connection:
            await connection.run_sync(main.Base.metadata.create_all)
        async with self.sessions() as db:
            db.add(DisplayPreference(key='brightness',value=0))
            await db.commit()
        async with main.lifespan(main.app):
            driver = main.app.state.display_service.led_driver
            self.assertEqual(driver.get_debug_snapshot(poll=False)['brightness'],0)

    async def test_restart_during_cinema_starts_black_even_before_network_is_ready(self):
        async with self.engine.begin() as conn:
            await conn.run_sync(main.Base.metadata.create_all)
        async with self.sessions() as db:
            db.add(ConnectSettings(id=1, enabled=True, blackout=True))
            db.add(ConnectDevice(id="panel", name="Hue", token_digest="unused", last_seen=0,
                                 sleep_until=int(self.wall.timestamp()) + 3600))
            await db.commit()
        async with main.lifespan(main.app):
            display = main.app.state.display_service
            self.assertIsNone(main.app.state.connect_url)
            self.assertEqual(display.led_driver.settings.led_brightness, 0)
            self.assertTrue(display.is_sleeping())
            self.wall = self.wall.replace(hour=13)
            await display._apply_stage_brightness()
            self.assertEqual(display.led_driver.get_debug_snapshot(poll=False)["brightness"], self.settings.led_brightness)

    async def test_restart_at_night_initializes_driver_dim_and_retains_day_value(self):
        self.wall = self.wall.replace(hour=3)
        self.settings.led_brightness = 14
        async with main.lifespan(main.app):
            display = main.app.state.display_service
            self.assertEqual(display.led_driver.settings.led_brightness, 1)
            self.assertEqual(display.day_brightness, 14)
            self.wall = self.wall.replace(hour=12)
            await display._apply_stage_brightness()
            self.assertEqual(display.led_driver.get_debug_snapshot(poll=False)['brightness'], 14)
