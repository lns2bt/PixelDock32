import asyncio
from uuid import uuid4

import bcrypt
from fastapi import APIRouter, Depends, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import create_access_token, get_current_user, verify_password
from app.config import Settings, get_settings
from app.database import get_db
from app.models import AdminCredential
from app.schemas import LoginRequest, PasswordChangeRequest, TokenResponse


class AuthRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request):
            try:
                return await handler(request)
            except RequestValidationError:
                # Validation errors for credential endpoints must not echo input.
                return JSONResponse(status_code=422, content={"detail": "Invalid authentication request."})

        return handle


router = APIRouter(prefix="/api/auth", tags=["auth"], route_class=AuthRoute)


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    settings: Settings = Depends(get_settings),
    db: AsyncSession = Depends(get_db),
):
    credential = await db.get(AdminCredential, settings.admin_username)
    if not settings.session_signing_configured or (credential is None and not settings.authentication_configured):
        raise HTTPException(
            status_code=503,
            detail="Set a custom SECRET_KEY and ADMIN_PASSWORD in the server configuration before logging in.",
        )
    password = credential.password_hash if credential else settings.admin_password
    if payload.username != settings.admin_username or not await asyncio.to_thread(
        verify_password, payload.password.get_secret_value(), password, legacy=credential is None
    ):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    token = create_access_token(payload.username, settings, credential.session_version if credential else None)
    return TokenResponse(access_token=token)


@router.post("/password")
async def change_password(
    payload: PasswordChangeRequest,
    username: str = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    db: AsyncSession = Depends(get_db),
):
    current_password = payload.current_password.get_secret_value()
    new_password = payload.new_password.get_secret_value()
    try:
        new_bytes = new_password.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise HTTPException(422, "Enter a valid UTF-8 password.") from exc
    if len(new_password) < 12 or not new_password.strip() or len(new_bytes) > 72:
        raise HTTPException(422, "Use at least 12 characters and no more than 72 UTF-8 bytes.")

    credential = await db.get(AdminCredential, username)
    password = credential.password_hash if credential else settings.admin_password
    legacy = credential is None
    if not await asyncio.to_thread(verify_password, current_password, password, legacy=legacy):
        raise HTTPException(403, "The current password is incorrect.")
    if await asyncio.to_thread(verify_password, new_password, password, legacy=legacy):
        raise HTTPException(422, "Choose a password different from your current password.")

    password_hash = (await asyncio.to_thread(bcrypt.hashpw, new_bytes, bcrypt.gensalt())).decode("ascii")
    session_version = uuid4().hex
    conflict = HTTPException(409, "The password changed in another session. Log in again before retrying.")
    try:
        if credential is None:
            db.add(AdminCredential(username=username, password_hash=password_hash, session_version=session_version))
        else:
            result = await db.execute(
                update(AdminCredential)
                .where(AdminCredential.username == username, AdminCredential.session_version == credential.session_version)
                .values(password_hash=password_hash, session_version=session_version)
            )
            if result.rowcount != 1:
                await db.rollback()
                raise conflict
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise conflict from exc
    return {"ok": True}
