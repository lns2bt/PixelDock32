import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
from ipaddress import IPv4Network
import os
from pathlib import Path
import socket
import ssl
import sys
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, Mock

from fastapi import FastAPI
import httpx
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import display, integrations, time_stage
from app.api.deps import get_current_user
from app.config import Settings
from app.connect import fingerprint, identity_file, initialize, listener
from app.database import Base, get_db
from app.models import ConnectDevice, ConnectSettings
from app.services.connect import cinema_policy, issue_code, LEASE_SECONDS
from app.services.display import DisplayService, DisplaySleepingError
from app.services.time_stage.settings import Config


ADMIN = "/api/admin/integrations"
PAIR = "/api/integrations/v1/pair"
CINEMA = "/api/integrations/v1/cinema"


class ConnectTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        engine = create_async_engine(f"sqlite+aiosqlite:///{self.root}/test.db")
        self.addAsyncCleanup(engine.dispose)
        self.sessions = async_sessionmaker(engine, expire_on_commit=False)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.driver = Mock()
        self.display = DisplayService(self.sessions, self.driver, None, lambda: {}, 30, None, day_brightness=14)
        self.config = Config().model_dump(mode="json")
        self.config["timezone"] = "UTC"
        self.config["sleep"]["enabled"] = False
        self.display.configure_time_stage(self.config)
        self.display._get_enabled_module_rows = AsyncMock(return_value=[])
        self.web = FastAPI()
        self.web.state.display_service = self.display
        self.web.state.connect_url = "https://127.0.0.1:8443"
        for router in (integrations.router, time_stage.router, display.router):
            self.web.include_router(router)

        async def db():
            async with self.sessions() as session:
                yield session

        self.web.dependency_overrides[get_db] = db
        self.web.dependency_overrides[get_current_user] = lambda: "admin"
        self.admin = self.client(self.web)
        self.api = integrations.device_app(self.display, IPv4Network("127.0.0.0/8"))
        self.devices = self.client(self.api)

    def client(self, app, host="127.0.0.1", scheme="https"):
        transport = httpx.ASGITransport(app=app, client=(host, 12345))
        client = httpx.AsyncClient(transport=transport, base_url=f"{scheme}://test")
        self.addAsyncCleanup(client.aclose)
        return client

    async def configure(self, enabled=True, blackout=True):
        result = await self.admin.put(ADMIN, json={"enabled": enabled, "blackout": blackout})
        self.assertEqual(result.status_code, 200)
        return result.json()

    async def invite(self, name="Omarchy Hue"):
        async with self.sessions() as db:
            return await issue_code(db, name)

    async def pair(self, name="Omarchy Hue"):
        result = await self.devices.post(PAIR, json={"code": await self.invite(name)})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.headers["cache-control"], "no-store")
        return {"Authorization": "Bearer " + result.json()["token"]}

    async def send(self, headers, active):
        result = await self.devices.put(CINEMA, headers=headers, json={"active": active})
        self.assertEqual(result.json(), {"ok": True, "active": active})

    async def test_one_time_invitation_and_separate_auth_domains(self):
        self.assertFalse((await self.admin.get(ADMIN)).json()["enabled"])
        with self.assertRaises(ValueError):
            await self.invite()
        await self.configure()
        old, code = await self.invite(), await self.invite()
        self.assertEqual((await self.devices.post(PAIR, json={"code": old})).status_code, 401)
        results = await asyncio.gather(*(self.devices.post(PAIR, json={"code": code}) for _ in range(2)))
        self.assertEqual(sorted(r.status_code for r in results), [200, 401])
        token = next(r.json()["token"] for r in results if r.status_code == 200)
        headers = {"Authorization": f"Bearer {token}"}
        async with self.sessions() as db:
            device = await db.scalar(select(ConnectDevice))
            self.assertNotEqual(device.token_digest, token)
            self.assertIsNone((await db.get(ConnectSettings, 1)).pairing_digest)
        summary = await self.admin.get(ADMIN)
        self.assertNotIn(token, summary.text)
        self.assertNotIn(device.token_digest, summary.text)
        for path in (ADMIN, "/api/modules", "/api/debug/status", "/openapi.json", "/docs", "/"):
            self.assertEqual((await self.devices.get(path, headers=headers)).status_code, 404)
        self.assertEqual((await self.admin.put(CINEMA, headers=headers, json={"active": True})).status_code, 404)
        del self.web.dependency_overrides[get_current_user]
        self.assertEqual((await self.admin.get(ADMIN, headers=headers)).status_code, 401)
        for path in ("/api/time-stage/sleep", "/api/display/brightness", "/api/display/capture"):
            self.assertEqual((await self.admin.post(path, headers=headers, json={})).status_code, 401)

    async def test_expiry_strict_inputs_subnet_and_throttling(self):
        await self.configure()
        code = await self.invite()
        async with self.sessions() as db:
            (await db.get(ConnectSettings, 1)).pairing_until = 1
            await db.commit()
        self.assertEqual((await self.devices.post(PAIR, json={"code": code})).status_code, 401)
        for client in (self.client(self.api, scheme="http"), self.client(self.api, host="192.168.1.23")):
            result = await client.post(PAIR, headers={"X-Forwarded-For": "127.0.0.1",
                                                      "X-Forwarded-Proto": "https"}, json={"code": code})
            self.assertEqual(result.status_code, 403)
        headers = await self.pair()
        self.assertEqual((await self.devices.put(CINEMA, json={"active": True})).status_code, 401)
        for payload in ({"active": 1}, {"active": "false"}, {"active": True, "brightness": 20}, {"mode": "wake"}):
            self.assertEqual((await self.devices.put(CINEMA, headers=headers, json=payload)).status_code, 422)
        self.assertFalse(self.display.is_sleeping())
        self.assertEqual((await self.devices.post(PAIR, json={"code": "x"*600})).status_code, 413)
        for _ in range(31):
            result = await self.devices.post(PAIR, json={"code": code})
        self.assertEqual(result.status_code, 429)

    async def test_per_device_leases_revoke_disable_and_renew(self):
        await self.configure()
        first, second = await self.pair("A"), await self.pair("B")
        await self.send(first, True)
        await self.send(second, True)
        await self.send(first, False)
        await self.send(first, False)
        self.assertTrue(self.display.is_sleeping())
        async with self.sessions() as db:
            saved_until, blackout = await cinema_policy(db)
            self.assertTrue(blackout)
            self.assertAlmostEqual(saved_until - time.time(), LEASE_SECONDS, delta=3)
            self.assertEqual(saved_until, self.display.time_stage.cinema_until)
            (await db.scalar(select(ConnectDevice).where(ConnectDevice.name == "B"))).sleep_until = 1
            await db.commit()
        await self.send(second, True)
        self.assertGreaterEqual(self.display.time_stage.cinema_until, saved_until)
        rows = (await self.admin.get(ADMIN)).json()["devices"]
        response = await self.admin.delete(f"{ADMIN}/{rows[1]['id']}")
        self.assertEqual(len(response.json()["devices"]), 1)
        self.assertFalse(self.display.is_sleeping())
        self.assertEqual((await self.devices.put(CINEMA, headers=second, json={"active": True})).status_code, 401)
        await self.send(first, True)
        code = await self.invite()
        await self.configure(enabled=False)
        self.assertFalse(self.display.is_sleeping())
        self.assertEqual((await self.devices.put(CINEMA, headers=first, json={"active": True})).status_code, 401)
        await self.configure()
        self.assertFalse(self.display.is_sleeping())
        self.assertEqual((await self.devices.post(PAIR, json={"code": code})).status_code, 401)

    async def test_blackout_blocks_previews_and_restores_underlying_sleep(self):
        await self.configure()
        headers = await self.pair()
        self.display.preview_time_stage("retro_cartridge")
        await self.send(headers, True)
        frame, _ = await self.display._get_next_frame()
        self.driver.set_brightness.assert_called_with(0)
        self.assertFalse(any(map(any, frame)))
        self.assertIsNone(self.display._stage_preview)
        self.assertEqual(self.display.time_stage_status()["sleep"]["mode"], "cinema")
        with self.assertRaises(DisplaySleepingError):
            self.display.set_manual_text("NO", 10)
        self.display.set_brightness(23)
        self.driver.set_brightness.assert_called_with(0)
        await self.configure(blackout=False)
        frame, _ = await self.display._get_next_frame()
        self.assertTrue(any(map(any, frame)))
        self.driver.set_brightness.assert_called_with(1)
        wall = datetime.now(timezone.utc)
        self.display._stage_now = lambda: wall
        self.config["sleep"].update(mode="sleep", until=(wall + timedelta(hours=5)).isoformat())
        self.display.configure_time_stage(self.config)
        await self.send(headers, False)
        self.assertTrue(self.display.is_sleeping())
        await self.send(headers, True)
        wall += timedelta(hours=4, minutes=1)
        self.assertEqual(self.display.time_stage_status()["sleep"]["mode"], "sleep")
        wall += timedelta(hours=1)
        await self.display._get_next_frame()
        self.driver.set_brightness.assert_called_with(23)
        self.assertFalse(self.display.is_sleeping())

    async def test_admin_wake_survives_renewal_until_automatic_or_expiry(self):
        await self.configure()
        headers = await self.pair()
        await self.send(headers, True)
        await self.display._apply_stage_brightness()
        self.driver.set_brightness.assert_called_with(0)

        sleep = "/api/time-stage/sleep"
        result = await self.admin.post(sleep, json={"mode": "wake"})
        self.assertEqual(result.status_code, 200)
        override = result.json()["sleep"]
        self.assertEqual(override["mode"], "wake")
        self.assertFalse(override["active"])
        await self.send(headers, True)
        self.assertEqual(self.display.time_stage_status()["sleep"], override)
        await self.display._apply_stage_brightness()
        self.driver.set_brightness.assert_called_with(14)

        automatic = await self.admin.post(sleep, json={"mode": "auto"})
        self.assertEqual(automatic.json()["sleep"]["mode"], "cinema")
        await self.display._apply_stage_brightness()
        self.driver.set_brightness.assert_called_with(0)

        timed = await self.admin.post(sleep, json={"mode": "wake", "minutes": 30})
        deadline = datetime.fromisoformat(timed.json()["sleep"]["until"])
        self.display._stage_now = lambda: deadline - timedelta(seconds=1)
        self.assertFalse(self.display.is_sleeping())
        self.display._stage_now = lambda: deadline
        self.assertEqual(self.display.time_stage_status()["sleep"]["mode"], "cinema")

    async def test_admin_sleep_uses_night_clock_even_when_cinema_requests_blackout(self):
        await self.configure()
        headers = await self.pair()
        result = await self.admin.post("/api/time-stage/sleep", json={"mode": "sleep", "minutes": 120})
        override = result.json()["sleep"]
        self.assertEqual(override["mode"], "sleep")
        for active in (True, False):
            await self.send(headers, active)
            self.assertEqual(self.display.time_stage_status()["sleep"], override)
            await self.display._apply_stage_brightness()
            self.driver.set_brightness.assert_called_with(1)

    async def test_restore_during_nightly_schedule_does_not_wake(self):
        await self.configure()
        headers = await self.pair()
        wall = datetime.now(timezone.utc)
        self.config["sleep"].update(enabled=True, start=(wall + timedelta(minutes=10)).strftime("%H:%M"),
                                     end=(wall + timedelta(hours=2)).strftime("%H:%M"))
        self.display.configure_time_stage(self.config)
        self.display._stage_now = lambda: wall
        self.assertFalse(self.display.is_sleeping())
        await self.send(headers, True)
        wall += timedelta(minutes=20)
        await self.send(headers, False)
        self.assertTrue(self.display.is_sleeping())
        self.assertEqual(self.display.time_stage_status()["sleep"]["mode"], "auto")
        await self.display._get_next_frame()
        self.driver.set_brightness.assert_called_with(1)

    async def test_local_tls_identity_and_real_isolated_listener(self):
        for bind in ("0.0.0.0/0", "192.168.1.2/8", "8.8.8.8/32"):
            with self.assertRaises(ValidationError):
                Settings(_env_file=None, connect_bind=bind)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        settings = Settings(_env_file=None, connect_bind="127.0.0.1/32", connect_port=port,
                            connect_directory=str(self.root / "connect"))
        initialize(settings)
        with self.assertRaises(FileExistsError):
            initialize(settings)
        self.assertEqual(identity_file(settings).stat().st_mode & 0o777, 0o600)
        context = ssl.create_default_context(cafile=str(identity_file(settings)))
        async with listener(self.web, settings):
            async with asyncio.timeout(3):
                while not self.web.state.connect_url:
                    await asyncio.sleep(.01)
            await self.configure()
            async with httpx.AsyncClient(base_url=self.web.state.connect_url, verify=context, trust_env=False) as client:
                result = await client.get("/api/debug/status")
                self.assertEqual(result.status_code, 404)
                tls = result.extensions["network_stream"].get_extra_info("ssl_object")
                self.assertEqual(hashlib.sha256(tls.getpeercert(binary_form=True)).hexdigest(), fingerprint(settings))
                # The operator issues the code in another process, sharing only
                # the database and local identity with the running controller.
                cli = await asyncio.create_subprocess_exec(
                    sys.executable, "-m", "app.connect", "pair", "Omarchy Hue",
                    env={**os.environ, "DATABASE_URL": f"sqlite+aiosqlite:///{self.root}/test.db",
                         "CONNECT_BIND": settings.connect_bind, "CONNECT_PORT": str(port),
                         "CONNECT_DIRECTORY": settings.connect_directory},
                    stdout=asyncio.subprocess.PIPE,
                )
                output, _ = await cli.communicate()
                self.assertEqual(cli.returncode, 0)
                lines = output.decode().splitlines()
                self.assertEqual(lines[0], "URL: " + self.web.state.connect_url)
                self.assertEqual(lines[1], "SHA-256: " + fingerprint(settings))
                response = await client.post(PAIR, json={"code": lines[2].split()[-1]})
                auth = {"Authorization": "Bearer " + response.json()["token"]}
                result = await client.put(CINEMA, headers=auth, json={"active": True})
                self.assertEqual(result.json(), {"ok": True, "active": True})
        self.assertIsNone(self.web.state.connect_url)
