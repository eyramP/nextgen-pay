import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Cookie, Request, Response, status

from backend.app.auth import service
from backend.app.auth.deps import CurrentUser, DbSession
from backend.app.auth.models import AccountStatus, User, utc_now
from backend.app.auth.schema import (
    EmailOnly,
    Login,
    LoginCode,
    Me,
    Message,
    NextStep,
    PasswordReset,
    SignUp,
    TokenOnly,
)
from backend.app.auth.service import SignInStep
from backend.app.auth.utils import (
    UNKNOWN_USER_HASH,
    delete_auth_cookies,
    set_access_cookie,
    set_refresh_cookie,
    set_step_cookie,
    verify_password,
)
from backend.app.core.config import settings
from backend.app.core.emails.messages import send_account_lockout_email
from backend.app.core.errors import api_error
from backend.app.core.rate_limit import clear_auth_limit, limit_auth
from backend.app.merchants.service import list_memberships
from backend.app.staff import service as staff
from backend.app.staff.activity import record
from backend.app.staff.models import Event

router = APIRouter(prefix="/auth", tags=["auth"])

RefreshCookie = Annotated[str | None, Cookie(alias=settings.COOKIE_REFRESH_NAME)]
AccessCookie = Annotated[str | None, Cookie(alias=settings.COOKIE_ACCESS_NAME)]


@router.post("/sign-up", status_code=status.HTTP_202_ACCEPTED)
async def sign_up(data: SignUp, request: Request, session: DbSession) -> Message:
    await limit_auth(request, "sign-up", data.email)
    await service.sign_up(data, session)
    return Message(message="Check your email to finish signing up")


@router.post("/activate")
async def activate(data: TokenOnly, session: DbSession) -> Message:
    await service.activate(data.token, session)
    return Message(message="Your account is active. You can sign in now")


@router.post("/resend-activation")
async def resend_activation(
    data: EmailOnly, request: Request, session: DbSession, after_reply: BackgroundTasks
) -> Message:
    await limit_auth(request, "activation", data.email)
    user = await service.get_user_by_email(data.email, session)
    if user and user.status == AccountStatus.PENDING:
        # Sent after the reply, so its speed never shows which emails have accounts
        after_reply.add_task(service.email_activation_link, user)
    return Message(message="If that account is waiting, a new link is on its way")


@router.post("/login")
async def login(
    data: Login, request: Request, response: Response, session: DbSession
) -> NextStep:
    attempts = await limit_auth(request, "login", data.email)
    user = await service.get_user_by_email(data.email, session)
    password_ok = verify_password(
        data.password.get_secret_value(),
        user.hashed_password if user else UNKNOWN_USER_HASH,
    )
    if not user or not password_ok:
        if user and attempts == settings.LOGIN_ATTEMPTS:
            send_account_lockout_email(user.email, utc_now())
        if user and user.staff_role:
            record(user.id, Event.PASSWORD_FAILED, session)
            await session.commit()
        # The same reply for a wrong password and an unknown email
        raise api_error(
            401, "Wrong email or password", "Please check them and try again"
        )

    service.check_can_sign_in(user)
    await clear_auth_limit(request, "login", data.email)
    if user.staff_role:
        staff.check_key()
        if await staff.has_authenticator(user.id, session):
            _go_on(response, user, SignInStep.PASSWORD, settings.STAFF_SIGN_IN_MINUTES)
            return NextStep(
                message="Enter the code from your app", next="authenticator"
            )
    await service.send_login_code(user, session)
    return NextStep(message="We emailed you a sign-in code", next="email_code")


def _go_on(response: Response, user: User, step: SignInStep, minutes: int) -> None:
    set_step_cookie(response, service.step_token(user, step, minutes), minutes)


def sign_in_browser(
    response: Response, user_id: uuid.UUID, session_id: uuid.UUID
) -> None:
    set_access_cookie(response, user_id, session_id)
    set_refresh_cookie(response, user_id, session_id)


@router.post("/login/verify")
async def verify_login(
    data: LoginCode, request: Request, response: Response, session: DbSession
) -> NextStep:
    await limit_auth(request, "otp", data.email)
    user = await service.check_login_code(data.email, data.otp, session)
    await clear_auth_limit(request, "otp", data.email)
    if user.staff_role:
        # An emailed code never signs in staff. It only lets them set up their app
        _go_on(response, user, SignInStep.SET_UP, settings.STAFF_SET_UP_MINUTES)
        return NextStep(message="Set up your authenticator app", next="set_up")
    session_id = await service.start_session(user.id, session)
    sign_in_browser(response, user.id, session_id)
    return NextStep(message="Signed in", next="done")


@router.post("/refresh")
async def refresh(
    response: Response, session: DbSession, refresh_token: RefreshCookie = None
) -> Message:
    user, session_id = await service.get_session_user(
        refresh_token, settings.COOKIE_REFRESH_NAME, session
    )
    set_access_cookie(response, user.id, session_id)
    return Message(message="Session refreshed")


@router.post("/logout")
async def logout(
    response: Response,
    session: DbSession,
    refresh_token: RefreshCookie = None,
    access_token: AccessCookie = None,
) -> Message:
    if refresh_token:
        await service.end_session(refresh_token, settings.COOKIE_REFRESH_NAME, session)
    if access_token:
        await service.end_session(access_token, settings.COOKIE_ACCESS_NAME, session)
    delete_auth_cookies(response)
    return Message(message="Signed out")


@router.post("/forgot-password")
async def forgot_password(
    data: EmailOnly, request: Request, session: DbSession, after_reply: BackgroundTasks
) -> Message:
    await limit_auth(request, "password-reset", data.email)
    user = await service.get_user_by_email(data.email, session)
    if user:
        after_reply.add_task(service.email_password_reset_link, user)
    return Message(message="If that account exists, a reset link is on its way")


@router.post("/reset-password")
async def reset_password(data: PasswordReset, session: DbSession) -> Message:
    await service.reset_password(
        data.token, data.new_password.get_secret_value(), session
    )
    return Message(message="Password changed. Please sign in again")


@router.get("/me")
async def me(user: CurrentUser, session: DbSession) -> Me:
    return Me(
        **user.model_dump(
            include={"id", "email", "first_name", "last_name", "staff_role"}
        ),
        merchants=await list_memberships(user.id, session),
    )
