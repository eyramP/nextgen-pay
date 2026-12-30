import time

import cloudinary.utils

from backend.app.core.config import settings

PRIVATE_PREFIX = "private:"


def private_reference(public_id: str, image_format: str) -> str:
    """What we save for identity and business documents, instead of a link that works for anyone"""
    return f"{PRIVATE_PREFIX}{public_id}.{image_format}"


def image_link(value: str | None) -> str | None:
    """Turn a saved reference into a link that stops working after a few minutes"""
    if not value or not value.startswith(PRIVATE_PREFIX):
        return value
    public_id, _, image_format = value.removeprefix(PRIVATE_PREFIX).rpartition(".")
    return cloudinary.utils.private_download_url(
        public_id,
        image_format,
        resource_type="image",
        type="authenticated",
        expires_at=int(time.time()) + settings.PRIVATE_IMAGE_LINK_MINUTES * 60,
    )
