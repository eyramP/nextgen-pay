from typing import Literal

import cloudinary
from decimal import Decimal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Literal


# Easier values for development. Used only when ENVIRONMENT is "local"
LOCAL_DEFAULTS = {
    "OTP_EXPIRATION_MINUTES": 2,
    "LOCKOUT_DURATION_MINUTES": 2,
    "ACTIVATION_TOKEN_EXPIRATION_MINUTES": 2,
    "JWT_ACCESS_TOKEN_EXPIRATION_MINUTES": 30,
    "COOKIE_SECURE": False,
    "PASSWORD_RESET_TOKEN_EXPIRATION_MINUTES": 3,
}


class Settings(BaseSettings):
    # TODO: change to production when time comes
    ENVIRONMENT: Literal["local", "staging", "production"] = "local"

    model_config = SettingsConfigDict(
        env_file="../../.envs/.env.production", env_ignore_empty=True, extra="ignore"
    )
    API_V1_STR: str = ""
    PROJECT_NAME: str = ""
    PROJECT_DESCRIPTION: str = ""
    SITE_NAME: str = ""
    DATABASE_URL: str = ""
    MAIL_FROM: str = ""
    MAIL_FROM_NAME: str = ""
    MAILGUN_SMTP_SERVER: str = "smtp.mailgun.org"
    MAILGUN_SMTP_PORT: int = 587
    MAILGUN_SMTP_USERNAME: str = ""
    MAILGUN_SMTP_PASSWORD: str = ""

    SMTP_HOST: str = "mailpit"
    SMTP_PORT: int = 1025
    MAILPIT_UI_PORT: int = 8025

    REDIS_HOST: str = "redis"
    REDIS_PORT: int = 6379
    REDIS_DB: int = 0

    RABBITMQ_HOST: str = "rabbitmq"
    RABBITMQ_PORT: int = 5672
    RABBITMQ_USER: str = "guest"
    RABBITMQ_PASSWORD: str = "guest"

    OTP_EXPIRATION_MINUTES: int = 5
    LOGIN_ATTEMPTS: int = 3
    LOCKOUT_DURATION_MINUTES: int = 5
    ACTIVATION_TOKEN_EXPIRATION_MINUTES: int = 5
    API_BASE_URL: str = ""
    SUPPORT_EMAIL: str = ""
    JWT_SECRET_KEY: str = Field(min_length=32)
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRATION_MINUTES: int = 15
    JWT_REFRESH_TOKEN_EXPIRATION_DAYS: int = 30
    COOKIE_SECURE: bool = True
    COOKIE_ACCESS_NAME: str = "access_token"
    COOKIE_REFRESH_NAME: str = "refresh_token"
    COOKIE_LOGGED_IN_NAME: str = "logged_in"

    COOKIE_HTTP_ONLY: bool = True
    COOKIE_SAMESITE: str = "lax"
    COOKIE_PATH: str = "/"
    SIGNING_KEY: str = Field(min_length=32)
    PASSWORD_RESET_TOKEN_EXPIRATION_MINUTES: int = 5

    CLOUDINARY_CLOUD_NAME: str = ""
    CLOUDINARY_API_KEY: str = ""
    CLOUDINARY_API_SECRET: str = ""

    ALLOWED_MIME_TYPES: list[str] = ["image/jpeg", "image/png", "image/jpg"]
    MAX_FILE_SIZE: int = 5 * 1024 * 1024
    MAX_DIMENSION: int = 4096

    BANK_CODE: str = ""
    BANK_BRANCH_CODE: str = ""
    CURRENCY_CODE_USD: str = "01"
    CURRENCY_CODE_EUR: str = "02"
    CURRENCY_CODE_GBP: str = "03"
    CURRENCY_CODE_GHS: str = "04"
    MAX_BANK_ACCOUNTS: int = 3
    MAX_TELLER_DEPOSIT: Decimal = Decimal("10000.00")

    # Sign-in attempts allowed from one address, across all accounts
    AUTH_ATTEMPTS_PER_IP: int = 30
    AUTH_IP_WINDOW_MINUTES: int = 15
    # How long a link to an ID or signature photo works
    PRIVATE_IMAGE_LINK_MINUTES: int = 5

    @model_validator(mode="after")
    def use_local_defaults(self) -> "Settings":
        if self.ENVIRONMENT == "local":
            for name, value in LOCAL_DEFAULTS.items():
                if name not in self.model_fields_set:
                    setattr(self, name, value)
        return self



settings = Settings()

cloudinary.config(
    cloud_name=settings.CLOUDINARY_CLOUD_NAME,
    api_key=settings.CLOUDINARY_API_KEY,
    api_secret=settings.CLOUDINARY_API_SECRET,
)