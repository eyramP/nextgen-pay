from typing import Literal

import cloudinary
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Easier values for development. Used only when ENVIRONMENT is "local"
LOCAL_DEFAULTS = {
    "LOCKOUT_DURATION_MINUTES": 2,
    "COOKIE_SECURE": False,
    # The local web app sends every request from one address
    "AUTH_ATTEMPTS_PER_IP": 300,
    # So one test number can be used again and again
    "PROMPTS_PER_PHONE": 100,
    "CHECKOUTS_PER_VISITOR": 300,
    "FOLLOWS_PER_VISITOR": 300,
    "NAME_CHECKS_PER_PERSON": 100,
    "PAYOUT_CODES_PER_PERSON": 100,
    "STAFF_CODE_WINDOW_MINUTES": 2,
}


class Settings(BaseSettings):
    ENVIRONMENT: Literal["local", "staging", "production"] = "local"

    model_config = SettingsConfigDict(
        env_file="../../.envs/.env.production", env_ignore_empty=True, extra="ignore"
    )
    API_V1_STR: str = "/api/v1"
    # The product name, used everywhere it appears
    SITE_NAME: str = "NextGen Pay"
    DATABASE_URL: str = ""
    MAIL_FROM: str = ""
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
    RABBITMQ_PASSWORD: str = "guest"  # noqa: S105

    OTP_EXPIRATION_MINUTES: int = 5
    LOGIN_ATTEMPTS: int = 3
    LOCKOUT_DURATION_MINUTES: int = 5
    ACTIVATION_TOKEN_EXPIRATION_MINUTES: int = 24 * 60
    # Where people open the web app. Links in emails start with this
    WEB_BASE_URL: str = "http://localhost:3000"
    SUPPORT_EMAIL: str = ""
    JWT_SECRET_KEY: str = Field(min_length=32)
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRATION_MINUTES: int = 15
    JWT_REFRESH_TOKEN_EXPIRATION_DAYS: int = 30
    COOKIE_SECURE: bool = True
    COOKIE_ACCESS_NAME: str = "access_token"
    COOKIE_REFRESH_NAME: str = "refresh_token"
    COOKIE_SAMESITE: Literal["lax", "strict"] = "lax"
    COOKIE_PATH: str = "/"
    SIGNING_KEY: str = Field(min_length=32)
    PASSWORD_RESET_TOKEN_EXPIRATION_MINUTES: int = 30
    # For what must stay unreadable in the database, like authenticator secrets. Staff
    # can't sign in without it. When it changes, they must set up their app again
    ENCRYPTION_KEY: str = Field(default="", repr=False)
    # How long staff have between their password and their code, and to set up the app
    STAFF_SIGN_IN_MINUTES: int = 10
    STAFF_SET_UP_MINUTES: int = 30
    # Tries at the code for one person, from all addresses together
    STAFF_CODES_PER_PERSON: int = 5
    STAFF_CODE_WINDOW_MINUTES: int = 15
    # Staff are signed out after this long without doing anything, and after this long
    # in any case
    STAFF_IDLE_MINUTES: int = 30
    STAFF_SESSION_HOURS: int = 12

    CLOUDINARY_CLOUD_NAME: str = ""
    CLOUDINARY_API_KEY: str = ""
    CLOUDINARY_API_SECRET: str = ""

    # Push notifications. Without all of these they are not offered. See docs/notifications.md
    FIREBASE_PROJECT_ID: str = ""
    FIREBASE_API_KEY: str = ""
    FIREBASE_APP_ID: str = ""
    FIREBASE_SENDER_ID: str = ""
    FIREBASE_VAPID_KEY: str = ""
    FIREBASE_CLIENT_EMAIL: str = ""
    FIREBASE_PRIVATE_KEY: str = Field(default="", repr=False)
    # How long the list of notifications in the app goes back
    KEEP_NEWS_DAYS: int = 90

    MAX_FILE_SIZE: int = 5 * 1024 * 1024
    MAX_DIMENSION: int = 4096

    # Sign-in attempts allowed from one address, across all accounts
    AUTH_ATTEMPTS_PER_IP: int = 30
    AUTH_IP_WINDOW_MINUTES: int = 15
    # Payment prompts one phone number can get, from all merchants together
    PROMPTS_PER_PHONE: int = 5
    PROMPT_WINDOW_MINUTES: int = 10
    # Payments one address can start at one shop
    CHECKOUTS_PER_VISITOR: int = 20
    CHECKOUT_WINDOW_MINUTES: int = 10
    # Times one address can ask to hear about payments at one shop
    FOLLOWS_PER_VISITOR: int = 20
    # Account holders' names one person can look up, and codes they can ask for
    NAME_CHECKS_PER_PERSON: int = 10
    PAYOUT_CODES_PER_PERSON: int = 5
    PAYOUT_ACCOUNT_WINDOW_MINUTES: int = 60
    # When payouts go out, in Ghana time, and the least that is sent, in pesewas
    PAYOUT_HOUR: int = 7
    SMALLEST_PAYOUT: int = 10_00
    # From when providers are asked each day how much they hold. An hour before payouts
    MONEY_CHECK_HOUR: int = 6
    # Larger payouts wait until one of our staff has checked them
    CHECK_PAYOUTS_ABOVE: int = 20_000_00
    # And above this, two of them
    TWO_CHECKS_ABOVE: int = 100_000_00
    # In a new shop's first days this share of each payment is held for a while, in case
    # customers want their money back
    HOLD_PERCENT: int = 10
    HOLD_NEW_SHOP_DAYS: int = 30
    HOLD_DAYS: int = 7
    # How long a link to a private document works
    PRIVATE_IMAGE_LINK_MINUTES: int = 5

    @field_validator("ENCRYPTION_KEY")
    @classmethod
    def long_enough(cls, key: str) -> str:
        if key and len(key) < 32:
            raise ValueError("must have at least 32 characters")
        return key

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
