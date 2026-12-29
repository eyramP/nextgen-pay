import uuid

import cloudinary.uploader

from backend.app.core.celery_app import celery_app
from backend.app.core.logging import get_logger
from backend.app.core.utils.private_image import private_reference

logger = get_logger()


@celery_app.task(
    name="upload_private_image_task",
    max_retries=3,
    soft_time_limit=30,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=60,
)
def upload_private_image_task(file_data: bytes, folder: str) -> str:
    """Store an identity or business document. Returns the reference to save.

    Check the file with validate_image before queueing this.
    """
    result = cloudinary.uploader.upload(
        file_data,
        resource_type="image",
        type="authenticated",
        folder=folder,
        public_id=str(uuid.uuid4()),
        allowed_formats=["jpg", "jpeg", "png"],
    )
    logger.info(f"Private image uploaded to {folder}")
    return private_reference(result["public_id"], result["format"])
