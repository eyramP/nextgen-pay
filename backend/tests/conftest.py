import os

# Set before the app is imported. Nothing here is a real secret
os.environ["ENVIRONMENT"] = "local"
os.environ["JWT_SECRET_KEY"] = "test-only-key-for-email-links-000000"
os.environ["SIGNING_KEY"] = "test-only-key-for-sessions-000000000"
os.environ["ENCRYPTION_KEY"] = "test-only-key-for-secrets-0000000000"
os.environ["AUTH_ATTEMPTS_PER_IP"] = "30"
os.environ["PROMPTS_PER_PHONE"] = "1000"
os.environ["WEB_BASE_URL"] = "http://web.test"
os.environ["MAIL_FROM"] = "test@example.com"
os.environ["SUPPORT_EMAIL"] = "help@example.com"

import base64
import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.twofactor.totp import TOTP
from sqlalchemy import make_url, text

from backend.app.auth.models import StaffRole
from backend.app.core.config import settings
from backend.app.core.db import async_session, engine
from backend.app.core.emails import messages
from backend.app.core.rate_limit import redis_client
from backend.app.main import app
from backend.app.notifications import firebase, news, service
from backend.app.notifications.tasks import send_notification_task
from backend.app.scripts.add_staff import add_staff

PASSWORD = "correct-horse-1"
AUTH = "/api/v1/auth"


@pytest.fixture(scope="session", autouse=True)
def migrated_database():
    # The tests empty every table, so refuse to run anywhere else
    if not (make_url(settings.DATABASE_URL).database or "").endswith("_test"):
        pytest.exit("DATABASE_URL must name a database ending in _test. Use make test")
    command.upgrade(Config("alembic.ini"), "head")


@pytest.fixture(autouse=True)
async def clean_state(migrated_database):
    async with engine.begin() as conn:
        # The ledger refuses to be emptied, so its triggers are off for this only
        await conn.execute(text("set local session_replication_role = replica"))
        await conn.execute(
            text(
                'truncate "user", merchant, ledgeraccount, ledgertransaction, '
                "ledgerentry, payment, simulatorcharge, payday, moneycheck, morningemail, "
                "simulatorpayout, simulatorrefund cascade"
            )
        )
    if keys := await redis_client.keys("rate:*"):
        await redis_client.delete(*keys)


@pytest.fixture
async def db():
    async with async_session() as session:
        yield session


@dataclass
class Email:
    to: str
    subject: str
    body: str

    @property
    def code(self) -> str:
        return re.search(r"\b\d{6}\b", self.body).group()

    @property
    def token(self) -> str:
        return re.search(r"#token=(\S+)", self.body).group(1)


@pytest.fixture(autouse=True)
def no_hold(monkeypatch):
    """Nothing is held for new shops, except in test_holds.py"""
    monkeypatch.setattr(settings, "HOLD_PERCENT", 0)


@pytest.fixture(autouse=True)
def no_wait(monkeypatch):
    """What happened is in the list at once, except where a test says otherwise"""
    monkeypatch.setattr(news, "SETTLES", timedelta(0))


@pytest.fixture(autouse=True)
def outbox(monkeypatch) -> list[Email]:
    """Emails the app tried to send"""
    sent: list[Email] = []

    class FakeTask:
        id = "test"

    def delay(*, recipients, subject, html_content, plain_content):
        sent.append(Email(recipients[0], subject, plain_content))
        return FakeTask()

    monkeypatch.setattr(messages.send_email_task, "delay", delay)
    return sent


def client(ip: str = "10.0.0.1") -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app, client=(ip, 1), raise_app_exceptions=False)
    return httpx.AsyncClient(transport=transport, base_url="http://api.test")


async def sign_up(
    email: str, business: str = "Ama's Shop", ip: str = "10.0.0.1", **more
):
    return await client(ip).post(
        f"{AUTH}/sign-up",
        json={
            "email": email,
            "password": PASSWORD,
            "first_name": "Ama",
            "last_name": "Mensah",
            "business_name": business,
            "kind": "individual",
        }
        | more,
    )


async def log_in(outbox, email: str, ip: str = "10.0.0.1") -> httpx.AsyncClient:
    c = client(ip)
    r = await c.post(f"{AUTH}/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    r = await c.post(
        f"{AUTH}/login/verify", json={"email": email, "otp": outbox[-1].code}
    )
    assert r.status_code == 200, r.text
    return c


async def activated(outbox, email: str) -> None:
    assert (await sign_up(email)).status_code == 202
    r = await client().post(f"{AUTH}/activate", json={"token": outbox[-1].token})
    assert r.status_code == 200, r.text


@pytest.fixture
async def ama(outbox) -> httpx.AsyncClient:
    """A signed-in shop owner"""
    await activated(outbox, "ama@example.com")
    return await log_in(outbox, "ama@example.com")


@pytest.fixture
async def shop(ama) -> str:
    """The address of Ama's shop in the API"""
    merchants = (await ama.get(f"{AUTH}/me")).json()["merchants"]
    return f"/api/v1/merchants/{merchants[0]['merchant_id']}"


# Staff


@dataclass
class Phone:
    """An authenticator app that scanned the QR code"""

    key: str

    def code(self, later: int = 0) -> str:
        """Now, or so many seconds later"""
        secret = base64.b32decode(self.key)
        at = datetime.now(timezone.utc).timestamp() + later
        return TOTP(secret, 6, hashes.SHA1(), 30).generate(at).decode()  # noqa: S303


async def hired(outbox, email: str, role: StaffRole = StaffRole.SUPPORT) -> None:
    """Added to our staff, with a password but no authenticator yet"""
    await add_staff(email, role, "Efua", "Owusu")
    r = await client().post(
        f"{AUTH}/reset-password",
        json={"token": outbox[-1].token, "new_password": PASSWORD},
    )
    assert r.status_code == 200, r.text


async def set_up(outbox, email: str, ip: str = "10.0.0.5"):
    """Their first sign-in. Returns the browser, the phone and the backup codes"""
    c = client(ip)
    r = await c.post(f"{AUTH}/login", json={"email": email, "password": PASSWORD})
    assert r.json()["next"] == "email_code", r.text
    r = await c.post(
        f"{AUTH}/login/verify", json={"email": email, "otp": outbox[-1].code}
    )
    assert r.json()["next"] == "set_up", r.text
    r = await c.post(f"{AUTH}/authenticator")
    assert r.status_code == 200, r.text
    phone = Phone(r.json()["key"])
    r = await c.post(f"{AUTH}/authenticator/confirm", json={"code": phone.code()})
    assert r.status_code == 200, r.text
    return c, phone, r.json()["backup_codes"]


# Notifications. Nothing contacts Google

PRIVATE_KEY = (
    rsa.generate_private_key(public_exponent=65537, key_size=2048)
    .private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    .decode()
)
FIREBASE_KEYS = {
    "FIREBASE_PROJECT_ID": "test-project",
    "FIREBASE_API_KEY": "public-key",
    "FIREBASE_APP_ID": "public-app",
    "FIREBASE_SENDER_ID": "123",
    "FIREBASE_VAPID_KEY": "public-vapid",
    "FIREBASE_CLIENT_EMAIL": "sender@test-project.example",
    # As it is in a settings file, on one line
    "FIREBASE_PRIVATE_KEY": PRIVATE_KEY.replace("\n", "\\n"),
}


class Pushed(list):
    """What Firebase was asked to send, as (device, message)"""

    async def settle(self, waiting) -> None:
        jobs, waiting[:] = waiting[:], []
        for kwargs in jobs:
            await service.deliver(**json.loads(json.dumps(kwargs)))

    @property
    def titles(self) -> list[str]:
        return [message.title for _, message in self]


@pytest.fixture
def queue(monkeypatch) -> list[dict]:
    """Jobs for the background, not done yet"""
    for name, value in FIREBASE_KEYS.items():
        monkeypatch.setattr(settings, name, value)
    waiting: list[dict] = []
    monkeypatch.setattr(
        send_notification_task,
        "apply_async",
        lambda kwargs, **_: waiting.append(kwargs),
    )
    return waiting


@pytest.fixture
def pushed(queue, monkeypatch) -> Pushed:
    sent = Pushed()
    sent.gone = set()

    async def send(message, devices):
        sent.extend((token, message) for token in devices)
        return sent.gone & set(devices)

    monkeypatch.setattr(firebase, "send", send)
    return sent
