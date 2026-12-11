import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import bcrypt
from fastapi import Depends, FastAPI
import httpx
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import auth
from app.api.deps import create_access_token, get_current_user
from app.config import Settings, get_settings
from app.database import Base, get_db
from app.models import AdminCredential


class AuthTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database_url = f"sqlite+aiosqlite:///{Path(directory.name) / 'auth.db'}"
        self.open_database()
        async with self.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

        app = FastAPI()
        app.include_router(auth.router)

        @app.get("/protected")
        def protected(user: str = Depends(get_current_user)):
            return {"user": user}

        async def test_database():
            async with self.sessions() as db:
                yield db

        self.settings = Settings(_env_file=None, secret_key="test-signing-key", admin_password="custom test password")
        app.dependency_overrides[get_settings] = lambda: self.settings
        app.dependency_overrides[get_db] = test_database
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)

    def open_database(self):
        self.engine = create_async_engine(self.database_url, hide_parameters=True)
        self.addAsyncCleanup(self.engine.dispose)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    async def login(self, password):
        return await self.client.post("/api/auth/login", json={"username": "admin", "password": password})

    async def change(self, token, current, new):
        return await self.client.post(
            "/api/auth/password",
            headers={"Authorization": f"Bearer {token}"} if token else {},
            json={"current_password": current, "new_password": new},
        )

    async def protected(self, token):
        return await self.client.get("/protected", headers={"Authorization": f"Bearer {token}"})

    async def test_incomplete_or_example_configuration_blocks_login_and_old_tokens(self):
        original = self.settings
        for changes in (
            {"secret_key": ""},
            {"secret_key": "change-me"},
            {"secret_key": "change-me-in-production"},
            {"admin_password": ""},
            {"admin_password": "admin1234"},
        ):
            self.settings = original.model_copy(update=changes)
            with self.subTest(changes=changes):
                old_token = create_access_token("admin", self.settings)
                self.assertEqual((await self.login(self.settings.admin_password)).status_code, 503)
                self.assertEqual((await self.protected(old_token)).status_code, 401)

    async def test_bcrypt_and_plaintext_logins_issue_working_tokens(self):
        password = "custom test password"
        for configured in (password, bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=4)).decode()):
            self.settings.admin_username = "admin"
            self.settings.admin_password = configured
            self.assertEqual((await self.login("incorrect")).status_code, 401)
            response = await self.login(password)
            self.assertEqual(response.status_code, 200)
            token = response.json()["access_token"]
            self.assertEqual((await self.protected(token)).json(), {"user": "admin"})
            self.settings.admin_username = "new-admin"
            self.assertEqual((await self.protected(token)).status_code, 401)

    async def test_malformed_bcrypt_configuration_does_not_raise_server_error(self):
        self.settings.admin_password = "$2b$invalid"
        self.assertEqual((await self.login("custom test password")).status_code, 401)

    async def test_password_change_persists_revokes_sessions_and_disables_bootstrap_password(self):
        original = self.settings.admin_password
        token = (await self.login(original)).json()["access_token"]
        second_token = create_access_token("admin", self.settings)
        self.assertEqual((await self.protected(second_token)).status_code, 200)
        updated = "A fresh password for this test"
        self.assertEqual((await self.change(token, original, updated)).json(), {"ok": True})

        async with self.sessions() as db:
            credential = await db.get(AdminCredential, "admin")
            self.assertTrue(await asyncio.to_thread(bcrypt.checkpw, updated.encode(), credential.password_hash.encode()))
            self.assertNotEqual(credential.password_hash, updated)
        await self.engine.dispose()
        self.open_database()

        self.assertEqual((await self.protected(token)).status_code, 401)
        self.assertEqual((await self.protected(second_token)).status_code, 401)
        self.assertEqual((await self.login(original)).status_code, 401)
        self.settings.admin_password = ""
        result = await self.login(updated)
        self.assertEqual(result.status_code, 200)
        new_token = result.json()["access_token"]
        self.assertEqual((await self.protected(new_token)).status_code, 200)
        self.assertEqual((await self.change(new_token, updated, "A second new password")).status_code, 200)
        self.assertEqual((await self.protected(new_token)).status_code, 401)

    async def test_rejects_bad_requests_without_echoing_credentials(self):
        original = self.settings.admin_password
        token = (await self.login(original)).json()["access_token"]
        self.assertEqual((await self.change(None, original, "Another test password")).status_code, 401)
        self.assertEqual((await self.change(token, "incorrect", "Another test password")).status_code, 403)
        for invalid in ("short", " " * 12, "☃" * 25, original):
            self.assertEqual((await self.change(token, original, invalid)).status_code, 422)
        invalid_body = await self.client.post(
            "/api/auth/password",
            headers={"Authorization": f"Bearer {token}"},
            json={"current_password": [original], "new_password": "Do not echo this password"},
        )
        self.assertEqual(invalid_body.status_code, 422)
        self.assertNotIn(original, invalid_body.text)
        self.assertNotIn("Do not echo this password", invalid_body.text)
        self.assertEqual((await self.login(original)).status_code, 200)

    async def test_concurrent_first_changes_cannot_overwrite_the_winner(self):
        original = self.settings.admin_password
        token = (await self.login(original)).json()["access_token"]
        passwords = ("First proposed password", "Second proposed password")
        responses = await asyncio.gather(*(self.change(token, original, password) for password in passwords))
        statuses = [response.status_code for response in responses]
        self.assertEqual(statuses.count(200), 1)
        winner = statuses.index(200)
        self.assertEqual((await self.login(passwords[winner])).status_code, 200)
        self.assertEqual((await self.login(passwords[1 - winner])).status_code, 401)
