"""Asks Firebase to show a message on someone's device.

Firebase passes it on to the browser's own service. Our service worker,
web/public/notifications-worker.js, shows it.
"""

import asyncio
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta

import httpx
import jwt

from backend.app.auth.models import utc_now
from backend.app.core.config import settings
from backend.app.core.logging import get_logger

logger = get_logger()

SIGN_IN_URL = "https://oauth2.googleapis.com/token"
SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
SEND_URL = "https://fcm.googleapis.com/v1/projects/{project}/messages:send"
# A device that is off for longer doesn't get old news
KEEP_SECONDS = 60 * 60
SENDS_AT_ONCE = 10
# What Firebase says about a device that will never work again
GONE = {"UNREGISTERED", "SENDER_ID_MISMATCH"}

# The current sign-in, and until when it works
_access: tuple[str, datetime] | None = None


@dataclass(frozen=True)
class Message:
    title: str
    body: str
    path: str  # the page it opens
    tag: str  # the same one again replaces the first on the device


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=10)


async def _sign_in(client: httpx.AsyncClient) -> str:
    global _access
    now = utc_now()
    if _access and _access[1] > now:
        return _access[0]
    assertion = jwt.encode(
        {
            "iss": settings.FIREBASE_CLIENT_EMAIL,
            "scope": SCOPE,
            "aud": SIGN_IN_URL,
            "iat": now,
            "exp": now + timedelta(hours=1),
        },
        # On one line in the settings file
        settings.FIREBASE_PRIVATE_KEY.replace("\\n", "\n"),
        algorithm="RS256",
    )
    reply = await client.post(
        SIGN_IN_URL,
        data={
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
            "assertion": assertion,
        },
    )
    reply.raise_for_status()
    body = reply.json()
    # A little early, so it never runs out on the way
    ends = now + timedelta(seconds=body["expires_in"] - 60)
    _access = (body["access_token"], ends)
    return _access[0]


def _error_code(reply: httpx.Response) -> str:
    try:
        error = reply.json()["error"]
        codes = [d["errorCode"] for d in error.get("details", []) if "errorCode" in d]
        return codes[0] if codes else error["status"]
    except (ValueError, KeyError, TypeError, AttributeError):
        return "UNKNOWN"


async def send(message: Message, devices: list[str]) -> set[str]:
    """Returns the devices that are gone. Others that fail are only logged."""
    slots = asyncio.Semaphore(SENDS_AT_ONCE)
    async with _client() as client:
        access = await _sign_in(client)

        async def send_one(device: str) -> str | None:
            """The device when it is gone"""
            async with slots:
                try:
                    reply = await client.post(
                        SEND_URL.format(project=settings.FIREBASE_PROJECT_ID),
                        headers={"Authorization": f"Bearer {access}"},
                        json={
                            "message": {
                                "fid": device,
                                # Only data, so our own service worker shows it
                                "data": asdict(message),
                                "webpush": {
                                    "headers": {
                                        "TTL": str(KEEP_SECONDS),
                                        "Urgency": "high",
                                    }
                                },
                            }
                        },
                    )
                except httpx.HTTPError as e:
                    logger.warning(f"Firebase did not answer: {type(e).__name__}")
                    return None
            if reply.is_success:
                return None
            code = _error_code(reply)
            if code in GONE:
                return device
            logger.warning(f"Firebase refused a message: {reply.status_code} {code}")
            return None

        found = await asyncio.gather(*map(send_one, devices))
    return {device for device in found if device}
