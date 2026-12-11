from datetime import datetime, timedelta, timezone
from hmac import compare_digest

import bcrypt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt

from app.config import get_settings

settings = get_settings()
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


def verify_password(plain_password: str, password: str) -> bool:
    plain_bytes = plain_password.encode("utf-8")
    if password.startswith("$2"):
        try:
            # Existing bcrypt hashes use the first 72 bytes of the password.
            return bcrypt.checkpw(plain_bytes[:72], password.encode("utf-8"))
        except ValueError:
            return False
    return compare_digest(plain_bytes, password.encode("utf-8"))


def check_login(username: str, password: str) -> bool:
    if not settings.authentication_configured:
        raise HTTPException(
            status_code=503,
            detail="Set a custom SECRET_KEY and ADMIN_PASSWORD in the server configuration before logging in.",
        )
    return username == settings.admin_username and verify_password(password, settings.admin_password)


def create_access_token(subject: str) -> str:
    expires_delta = timedelta(minutes=settings.access_token_expire_minutes)
    expire = datetime.now(timezone.utc) + expires_delta
    payload = {"sub": subject, "exp": expire}
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


async def get_current_user(token: str = Depends(oauth2_scheme)) -> str:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not settings.authentication_configured:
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
    return username
