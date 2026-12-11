import unittest
from unittest.mock import patch

import bcrypt
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.api import auth
from app.api.deps import create_access_token, get_current_user
from app.config import Settings


class AuthTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(auth.router)

        @app.get("/protected")
        def protected(user: str = Depends(get_current_user)):
            return {"user": user}

        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.settings = Settings(_env_file=None, secret_key="test-signing-key", admin_password="custom test password")

    def login(self, password):
        return self.client.post("/api/auth/login", json={"username": "admin", "password": password})

    def test_incomplete_or_example_configuration_blocks_login_and_old_tokens(self):
        for changes in (
            {"secret_key": ""},
            {"secret_key": "change-me"},
            {"secret_key": "change-me-in-production"},
            {"admin_password": ""},
            {"admin_password": "admin1234"},
        ):
            settings = self.settings.model_copy(update=changes)
            with self.subTest(changes=changes), patch("app.api.deps.settings", settings):
                old_token = create_access_token("admin")
                self.assertEqual(self.login(settings.admin_password).status_code, 503)
                self.assertEqual(
                    self.client.get("/protected", headers={"Authorization": f"Bearer {old_token}"}).status_code,
                    401,
                )

    def test_bcrypt_and_plaintext_logins_issue_working_tokens(self):
        password = "custom test password"
        for configured in (password, bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=4)).decode()):
            settings = self.settings.model_copy(update={"admin_password": configured})
            with patch("app.api.deps.settings", settings):
                self.assertEqual(self.login("incorrect").status_code, 401)
                response = self.login(password)
                self.assertEqual(response.status_code, 200)
                token = response.json()["access_token"]
                result = self.client.get("/protected", headers={"Authorization": f"Bearer {token}"})
                self.assertEqual(result.json(), {"user": "admin"})
                settings.admin_username = "new-admin"
                self.assertEqual(
                    self.client.get("/protected", headers={"Authorization": f"Bearer {token}"}).status_code,
                    401,
                )

    def test_malformed_bcrypt_configuration_does_not_raise_server_error(self):
        settings = self.settings.model_copy(update={"admin_password": "$2b$invalid"})
        with patch("app.api.deps.settings", settings):
            self.assertEqual(self.login("custom test password").status_code, 401)
