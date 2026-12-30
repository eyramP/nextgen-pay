import hashlib
import hmac
import uuid

from fastapi import Request
from redis.asyncio import Redis
from redis.exceptions import RedisError

from backend.app.core.config import settings
from backend.app.core.errors import api_error
from backend.app.core.logging import get_logger

logger = get_logger()

redis_client = Redis(
    host=settings.REDIS_HOST,
    port=settings.REDIS_PORT,
    db=settings.REDIS_DB,
    socket_timeout=2,
    socket_connect_timeout=2,
)


def _key(action: str, *parts: str) -> str:
    # Hashed, so emails are not readable in Redis
    digest = hashlib.sha256("|".join(parts).lower().encode()).hexdigest()
    return f"rate:{action}:{digest}"


async def _hit(key: str, limit: int, window_seconds: int) -> int:
    """Count one attempt and refuse it when it is over the limit."""
    try:
        async with redis_client.pipeline(transaction=True) as pipe:
            pipe.incr(key)
            pipe.expire(key, window_seconds, nx=True)
            pipe.ttl(key)
            count, _, ttl = await pipe.execute()
    except RedisError as e:
        # Refuse rather than allow unlimited guesses
        logger.error(f"Rate limit check failed: {type(e).__name__}")
        raise api_error(503, "Please try again shortly")

    if count > limit:
        raise api_error(
            429,
            "Too many attempts",
            "Please wait a few minutes and try again",
            headers={"Retry-After": str(max(ttl, 1))},
        )
    return count


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


async def limit_auth(request: Request, action: str, email: str | None = None) -> int:
    """Limit attempts per address, and per address and email.

    The email limit includes the address, so a stranger cannot lock the owner out.
    It treats known and unknown emails the same. Returns the attempts for this email.
    """
    ip = client_ip(request)
    await _hit(
        _key("ip", ip),
        settings.AUTH_ATTEMPTS_PER_IP,
        settings.AUTH_IP_WINDOW_MINUTES * 60,
    )
    if email is None:
        return 0
    return await _hit(
        _key(action, ip, email),
        settings.LOGIN_ATTEMPTS,
        settings.LOCKOUT_DURATION_MINUTES * 60,
    )


async def limit_prompts(phone: str) -> None:
    """Stops anyone from sending a stranger prompt after prompt until they pay"""
    await _hit(
        _key("prompt", phone),
        settings.PROMPTS_PER_PHONE,
        settings.PROMPT_WINDOW_MINUTES * 60,
    )


def visitor_id(request: Request) -> str:
    """The same for each visit from one address, without storing the address"""
    ip = f"visitor|{client_ip(request)}".encode()
    return hmac.new(settings.SIGNING_KEY.encode(), ip, hashlib.sha256).hexdigest()


async def limit_checkouts(visitor: str, merchant_id: uuid.UUID) -> None:
    """Counted for each shop, because many phones can share one mobile address"""
    await _hit(
        _key("checkout", visitor, str(merchant_id)),
        settings.CHECKOUTS_PER_VISITOR,
        settings.CHECKOUT_WINDOW_MINUTES * 60,
    )


async def limit_follows(visitor: str, merchant_id: uuid.UUID) -> None:
    """Counted like checkouts"""
    await _hit(
        _key("follow", visitor, str(merchant_id)),
        settings.FOLLOWS_PER_VISITOR,
        settings.CHECKOUT_WINDOW_MINUTES * 60,
    )


async def limit_name_checks(user_id: uuid.UUID) -> None:
    """Or anyone with a shop could find the name behind any number"""
    await _hit(
        _key("name-check", str(user_id)),
        settings.NAME_CHECKS_PER_PERSON,
        settings.PAYOUT_ACCOUNT_WINDOW_MINUTES * 60,
    )


async def limit_payout_codes(user_id: uuid.UUID) -> None:
    """Each code allows a few guesses, so the codes are counted too"""
    await _hit(
        _key("payout-code", str(user_id)),
        settings.PAYOUT_CODES_PER_PERSON,
        settings.PAYOUT_ACCOUNT_WINDOW_MINUTES * 60,
    )


async def limit_staff_codes(user_id: uuid.UUID) -> None:
    """From all addresses together, because each code is right for a minute and a half.

    Only someone with the password gets this far, so a stranger can't lock them out.
    """
    await _hit(
        _key("staff-code", str(user_id)),
        settings.STAFF_CODES_PER_PERSON,
        settings.STAFF_CODE_WINDOW_MINUTES * 60,
    )


async def clear_staff_code_limit(user_id: uuid.UUID) -> None:
    await _clear(_key("staff-code", str(user_id)))


async def clear_auth_limit(request: Request, action: str, email: str) -> None:
    await _clear(_key(action, client_ip(request), email))


async def _clear(key: str) -> None:
    try:
        await redis_client.delete(key)
    except RedisError as e:
        logger.error(f"Could not clear rate limit: {type(e).__name__}")
