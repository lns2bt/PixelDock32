from datetime import datetime, timedelta, timezone
from hmac import compare_digest

import bcrypt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.database import get_db
from app.models import AdminCredential

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


def verify_password(plain_password: str, password: str, *, legacy: bool = False) -> bool:
    try:
        plain_bytes = plain_password.encode("utf-8")
    except UnicodeEncodeError:
        return False
    if password.startswith("$2"):
        try:
            # Preserve the old behaviour only for bcrypt hashes configured in .env.
            if legacy:
                plain_bytes = plain_bytes[:72]
            return bcrypt.checkpw(plain_bytes, password.encode("utf-8"))
        except ValueError:
            return False
    return compare_digest(plain_bytes, password.encode("utf-8"))


def create_access_token(subject: str, settings: Settings, session_version: str | None = None) -> str:
    expires_delta = timedelta(minutes=settings.access_token_expire_minutes)
    expire = datetime.now(timezone.utc) + expires_delta
    payload = {"sub": subject, "exp": expire}
    if session_version is not None:
        payload["session_version"] = session_version
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


async def get_current_user(
    token: str = Depends(oauth2_scheme),
    settings: Settings = Depends(get_settings),
    db: AsyncSession = Depends(get_db),
) -> str:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not settings.session_signing_configured:
        raise credentials_exception
    try:
        payload = jwt.decode(
            token, settings.secret_key, algorithms=["HS256"],
            options={"require_exp": True, "require_sub": True},
        )
        username = payload.get("sub")
        if username != settings.admin_username:
            raise credentials_exception
    except JWTError as exc:
        raise credentials_exception from exc
    session_version = await db.scalar(
        select(AdminCredential.session_version).where(AdminCredential.username == username)
    )
    if payload.get("session_version") != session_version:
        raise credentials_exception
    if session_version is None and not settings.authentication_configured:
        raise credentials_exception
    return username
