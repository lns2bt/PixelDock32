"""Local provisioning and the dedicated TLS listener for PixelDock Connect."""

import argparse
import asyncio
from contextlib import asynccontextmanager, nullcontext
from datetime import datetime, timedelta, timezone
import errno
from ipaddress import IPv4Interface
import logging
import os
from pathlib import Path
import socket
import ssl
import stat

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
import uvicorn
from sqlalchemy.exc import SQLAlchemyError

from app.api.integrations import device_app
from app.config import get_settings
from app.database import SessionLocal, engine
from app.services.connect import issue_code


log = logging.getLogger(__name__)


def identity_file(settings):
    return Path(settings.connect_directory) / "identity.pem"


def initialize(settings):
    """Create one stable identity. Never silently replace a pinned certificate."""
    path = identity_file(settings)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "PixelDock32 Connect")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=3650))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(IPv4Interface(settings.connect_bind).ip)]),
                           critical=False)
            .sign(key, hashes.SHA256()))
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as file:
        file.write(cert.public_bytes(serialization.Encoding.PEM))
        file.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                     serialization.NoEncryption()))


def fingerprint(settings):
    path = identity_file(settings)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
        raise ValueError(f"{path} must be a private regular file (chmod 600)")
    cert = x509.load_pem_x509_certificate(path.read_bytes())
    return cert.fingerprint(hashes.SHA256()).hex()


class _DeviceServer(uvicorn.Server):
    def capture_signals(self):
        # The outer web server owns process signals and drives our lifespan.
        return nullcontext()


async def _serve(web, settings, server):
    address = (str(IPv4Interface(settings.connect_bind).ip), settings.connect_port)
    while True:
        try:
            sock = socket.create_server(address, backlog=16)
            break
        except OSError as exc:
            if exc.errno != errno.EADDRNOTAVAIL:
                raise
            # systemd may start PixelDock before DHCP has assigned the LAN IP.
            await asyncio.sleep(5)
    with sock:
        web.state.connect_url = f"https://{address[0]}:{address[1]}"
        try:
            await server.serve(sockets=[sock])
        finally:
            web.state.connect_url = None


@asynccontextmanager
async def listener(web, settings):
    web.state.connect_url = None
    if not settings.connect_bind:
        yield
        return
    interface = IPv4Interface(settings.connect_bind)
    config = uvicorn.Config(
        device_app(web.state.display_service, interface.network),
        ssl_certfile=str(identity_file(settings)), proxy_headers=False,
        ssl_ciphers="ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-ECDSA-AES256-GCM-SHA384",
        server_header=False, log_config=None, lifespan="off", ws="none",
        limit_concurrency=16, timeout_keep_alive=3, timeout_graceful_shutdown=5,
    )
    server = _DeviceServer(config)

    async def run():
        try:
            fingerprint(settings)
            config.load()
            config.ssl.minimum_version = ssl.TLSVersion.TLSv1_2
            await _serve(web, settings, server)
        except (OSError, ValueError):
            log.exception("Connect HTTPS unavailable; check CONNECT_BIND and run python -m app.connect init if needed")

    task = asyncio.create_task(run())
    try:
        yield
    finally:
        server.should_exit = True
        if not server.started:
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def _invite(name):
    try:
        async with SessionLocal() as db:
            return await issue_code(db, name)
    finally:
        await engine.dispose()


def main():
    parser = argparse.ArgumentParser(description="Provision PixelDock Connect locally on the Pi.")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("init", help="Create the TLS identity once, before starting Connect")
    commands.add_parser("fingerprint", help="Show the trusted SHA-256 pin")
    pair = commands.add_parser("pair", help="Issue a single-use pairing code")
    pair.add_argument("name", help="Device label for the web admin")
    args = parser.parse_args()
    settings = get_settings()
    if not settings.connect_bind:
        parser.error("Set CONNECT_BIND to the Pi's LAN IP and subnet prefix first.")
    try:
        if args.action == "init":
            initialize(settings)
        print(f"URL: https://{IPv4Interface(settings.connect_bind).ip}:{settings.connect_port}")
        print(f"SHA-256: {fingerprint(settings)}")
        if args.action == "pair":
            name = args.name.strip()
            if not name.isprintable() or not 1 <= len(name) <= 64:
                parser.error("Use a device label of 1–64 printable characters.")
            print(f"Single-use code (5 minutes): {asyncio.run(_invite(name))}")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    except SQLAlchemyError:
        parser.error("Cannot issue a code. Check the database and start PixelDock32 first.")


if __name__ == "__main__":
    main()
