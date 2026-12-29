import uuid
from typing import TypedDict

import cloudinary
import cloudinary.uploader

from backend.app.core.celery_app import celery_app
from backend.app.core.config import settings
from backend.app.core.logging import get_logger
from backend.app.core.utils.private_image import private_reference
from backend.app.user_profile.enums import ImageTypeEnum

logger = get_logger()

PRIVATE_IMAGES = {ImageTypeEnum.ID_PHOTO.value, ImageTypeEnum.SIGNATURE_PHOTO.value}


class UploadResponse(TypedDict):
    url: str
    image_type: str
    public_id: str
    thumbnail_url: str | None
    user_id: str


@celery_app.task(
    name="upload_profile_image_task",
    bind=True,
    max_retries=3,
    soft_time_limit=10,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=60,
)
def upload_profile_image_task(
    self, file_data: bytes, image_type: str, user_id: str, content_type: str
) -> UploadResponse:
    try:
        logger.info(f"Starting image upload for user {user_id}, type: {image_type}")

        if content_type not in settings.ALLOWED_MIME_TYPES:
            error_msg = f"Invalid file type: {content_type}. Allowed types: {', '.join(settings.ALLOWED_MIME_TYPES)}"
            logger.error(error_msg)
            raise ValueError(error_msg)

        file_size_mb = len(file_data) / (1024 * 1024)
        max_size_mb = settings.MAX_FILE_SIZE / (1024 * 1024)

        if file_size_mb > max_size_mb:
            # :.2f rounds the value to 2 decimal places
            error_msg = f"File too large: {file_size_mb:.2f}MB. Maximum allowed: {max_size_mb}MB"
            logger.error(error_msg)
            raise ValueError(error_msg)

        is_private = image_type in PRIVATE_IMAGES

        upload_options = {
            "resource_type": "image",
            "type": "authenticated" if is_private else "upload",
            "folder": f"{settings.CLOUDINARY_CLOUD_NAME}/profiles/{user_id}",
            "public_id": f"{image_type}_{uuid.uuid4()}",
            "overwrite": True,
            "allowed_formats": ["jpg", "jpeg", "png"],
            "eager": [
                {"width": 800, "height": 800, "crop": "limit"},
                {"width": 200, "height": 200, "crop": "fill"},
            ],
            "tags": [f"user_{user_id}", image_type],
            "quality": "auto:good",
            "fetch_format": "auto",
        }

        logger.debug(f"Uploading image with options: {upload_options}")

        result = cloudinary.uploader.upload(
            file_data,
            **upload_options,
        )

        if not result.get("secure_url"):
            raise Exception(
                "Upload successful but secure URL not received from Cloudinary"
            )

        response: UploadResponse = {
            "url": (
                private_reference(result["public_id"], result["format"])
                if is_private
                else result["secure_url"]
            ),
            "image_type": image_type,
            "public_id": result["public_id"],
            "thumbnail_url": (
                result.get("eager", [{}])[1].get("secure_url")
                if not is_private and len(result.get("eager", [])) > 1
                else None
            ),
            "user_id": user_id,
        }

        for key in ["url", "image_type", "public_id"]:
            if not response.get(key):
                raise Exception(f"Required field {key} missiong in upload response")

        logger.info(
            f"Successfully uploaded {image_type} image for user {user_id}"
        )
        return response
    except ValueError as e:
        logger.error(f"Validation error in profile image upload: {str(e)}")
        raise
    except Exception as e:
        attempt = self.request.retries + 1
        logger.error(
            f"Error uploading profile image (attempt {attempt}/{self.max_retries + 1}): {str(e)}"
        )

        if attempt > self.max_retries:
            logger.error(
                f"Final upload attempt failed for the user {user_id}, "
                f"image_type {image_type}: {str(e)}"
            )
        raise self.retry(exc=e)