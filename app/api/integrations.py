"""Web-admin controls and an isolated, HTTPS-only device application."""

import asyncio
from collections import deque
from ipaddress import ip_address
import re
import time

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, StrictBool, ValidationError
from sqlalchemy import select, update

from app.api.deps import get_current_user
from app.models import ConnectDevice, ConnectSettings
from app.services.connect import publish_policy, redeem_code, set_cinema


router = APIRouter(prefix="/api/admin/integrations", dependencies=[Depends(get_current_user)])


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: StrictBool
    blackout: StrictBool


async def _summary(request, db):
    settings = await db.get(ConnectSettings, 1)
    devices = await db.scalars(select(ConnectDevice).order_by(ConnectDevice.name))
    now = time.time()
    return {
        "url": request.app.state.connect_url,
        "enabled": settings.enabled if settings else False,
        "blackout": settings.blackout if settings else True,
        "devices": [
            {"id": device.id, "name": device.name, "last_seen": device.last_seen,
             "active_until": device.sleep_until if (device.sleep_until or 0) > now else None}
            for device in devices
        ],
    }


@router.get("")
async def list_devices(request: Request):
    async with request.app.state.display_service.session_factory() as db:
        return await _summary(request, db)


@router.put("")
async def configure(payload: Preferences, request: Request):
    display = request.app.state.display_service
    if payload.enabled and not request.app.state.connect_url:
        raise HTTPException(409, "Configure the Connect HTTPS listener on the Pi first.")
    async with display.brightness_lock, display.session_factory() as db:
        settings = await db.get(ConnectSettings, 1)
        if settings is None:
            settings = ConnectSettings(id=1)
            db.add(settings)
        settings.enabled = payload.enabled
        settings.blackout = payload.blackout
        if not payload.enabled:
            # Clear even an invitation concurrently issued by the local CLI.
            await db.execute(update(ConnectSettings).where(ConnectSettings.id == 1).values(
                pairing_digest=None, pairing_until=None, pairing_name=None))
            await db.execute(update(ConnectDevice).values(sleep_until=None))
        await publish_policy(db, display)
        return await _summary(request, db)


@router.delete("/{device_id}")
async def revoke(device_id: str, request: Request):
    display = request.app.state.display_service
    async with display.brightness_lock, display.session_factory() as db:
        device = await db.get(ConnectDevice, device_id)
        if device is None:
            raise HTTPException(404, "Device not found.")
        await db.delete(device)
        await publish_policy(db, display)
        return await _summary(request, db)


class CinemaRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    active: StrictBool


class PairRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str


async def _body(request, model):
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(415)
    raw = bytearray()
    try:
        async with asyncio.timeout(3):
            async for chunk in request.stream():
                if len(raw) + len(chunk) > 512:
                    raise HTTPException(413)
                raw.extend(chunk)
        return model.model_validate_json(raw)
    except TimeoutError:
        raise HTTPException(408) from None
    except ValidationError:
        # Never reflect malformed credentials in validation messages.
        raise HTTPException(422, "Invalid request.") from None


def device_app(display, network):
    """Never include the admin router, static pages, redirects or API docs here."""
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False)
    requests = deque()

    @app.middleware("http")
    async def restrict(request: Request, call_next):
        peer = request.client.host if request.client else None
        try:
            local = peer and ip_address(peer) in network
        except ValueError:
            local = False
        if request.scope["scheme"] != "https" or not local:
            return JSONResponse({"ok": False}, status_code=403)
        now = time.monotonic()
        while requests and requests[0][0] <= now - 60:
            requests.popleft()
        if len(requests) >= 120 or sum(host == peer for _, host in requests) >= 30:
            return JSONResponse({"ok": False}, status_code=429, headers={"Retry-After": "60"})
        requests.append((now, peer))
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/api/integrations/v1/pair")
    async def pair(request: Request):
        payload = await _body(request, PairRequest)
        if not re.fullmatch(r"[A-Za-z0-9_-]{22}", payload.code):
            raise HTTPException(401)
        async with display.brightness_lock, display.session_factory() as db:
            token = await redeem_code(db, payload.code)
            if not token:
                raise HTTPException(401)
        return {"token": token}

    @app.put("/api/integrations/v1/cinema")
    async def cinema(request: Request):
        match = re.fullmatch(r"Bearer (pd32_[A-Za-z0-9_-]{43})", request.headers.get("authorization", ""))
        if not match:
            raise HTTPException(401)
        payload = await _body(request, CinemaRequest)
        async with display.brightness_lock, display.session_factory() as db:
            if not await set_cinema(db, display, match[1], payload.active):
                raise HTTPException(401)
        return {"ok": True, "active": payload.active}

    return app
