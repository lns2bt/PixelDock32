"""PixelDock Connect persistence. Device credentials are independent of web sessions."""

import hashlib
import secrets
import time
from uuid import uuid4

from sqlalchemy import func, select, update

from app.models import ConnectDevice, ConnectSettings


PAIR_SECONDS = 300
LEASE_SECONDS = 4 * 3600


def digest(secret: str) -> str:
    return hashlib.sha256(secret.encode("ascii")).hexdigest()


async def issue_code(db, name: str) -> str:
    """Local operator only. A new code invalidates any pending invitation."""
    code = secrets.token_urlsafe(16)
    result = await db.execute(
        update(ConnectSettings)
        .where(ConnectSettings.id == 1, ConnectSettings.enabled.is_(True))
        .values(pairing_digest=digest(code), pairing_name=name, pairing_until=int(time.time()) + PAIR_SECONDS)
    )
    if result.rowcount != 1:
        raise ValueError("Enable Cinema under Advanced → Integrations first.")
    await db.commit()
    return code


async def redeem_code(db, code: str) -> str | None:
    now = int(time.time())
    # Consume the invitation and create the device in the same transaction.
    result = await db.execute(
        update(ConnectSettings)
        .where(ConnectSettings.id == 1, ConnectSettings.enabled.is_(True),
               ConnectSettings.pairing_digest == digest(code), ConnectSettings.pairing_until > now)
        .values(pairing_digest=None, pairing_until=None)
    )
    if result.rowcount != 1:
        return None
    settings = await db.get(ConnectSettings, 1)
    token = "pd32_" + secrets.token_urlsafe(32)
    db.add(ConnectDevice(id=uuid4().hex, name=settings.pairing_name, token_digest=digest(token), last_seen=now))
    settings.pairing_name = None
    await db.commit()
    return token


async def cinema_policy(db):
    settings = await db.get(ConnectSettings, 1)
    if not settings or not settings.enabled:
        return None, True
    deadline = await db.scalar(select(func.max(ConnectDevice.sleep_until)))
    return deadline, settings.blackout


async def publish_policy(db, display):
    """Call under brightness_lock. Never publish an uncommitted sleep change."""
    policy = await cinema_policy(db)
    await db.commit()
    display.time_stage.cinema_until, display.time_stage.cinema_blackout = policy


async def set_cinema(db, display, token: str, active: bool) -> bool:
    settings = await db.get(ConnectSettings, 1)
    if not settings or not settings.enabled:
        return False
    now = int(time.time())
    result = await db.execute(
        update(ConnectDevice)
        .where(ConnectDevice.token_digest == digest(token))
        .values(last_seen=now, sleep_until=now + LEASE_SECONDS if active else None)
    )
    if result.rowcount != 1:
        return False
    await publish_policy(db, display)
    return True
