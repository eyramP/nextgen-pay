"""The steps of signing in that only staff have. See auth/routes.py for the password"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Response

from backend.app.auth.deps import DbSession
from backend.app.auth.models import User
from backend.app.auth.routes import sign_in_browser
from backend.app.auth.schema import Message
from backend.app.auth.service import SignInStep, get_step_user
from backend.app.auth.utils import STEP_COOKIE, delete_step_cookie
from backend.app.staff import service
from backend.app.staff.schema import BackupCodes, Code, Setup

router = APIRouter(prefix="/auth", tags=["staff"])

StepCookie = Annotated[str | None, Cookie(alias=STEP_COOKIE)]


def at_step(step: SignInStep):
    """Lets in only someone who got this far, and locks their account until the commit"""

    async def check(session: DbSession, token: StepCookie = None) -> User:
        return await get_step_user(token, step, session)

    return Depends(check)


GavePassword = Annotated[User, at_step(SignInStep.PASSWORD)]
# And the emailed code
MaySetUp = Annotated[User, at_step(SignInStep.SET_UP)]


def _finish(response: Response, user: User, session_id: uuid.UUID) -> None:
    sign_in_browser(response, user.id, session_id)
    delete_step_cookie(response)


def never_keep(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


@router.post("/login/authenticator")
async def login_with_authenticator(
    data: Code, user: GavePassword, response: Response, session: DbSession
) -> Message:
    _finish(response, user, await service.sign_in(user, data.code, session))
    return Message(message="Signed in")


@router.post("/authenticator", dependencies=[Depends(never_keep)])
async def set_up_authenticator(user: MaySetUp, session: DbSession) -> Setup:
    key, link = await service.new_authenticator(user, session)
    return Setup(key=key, link=link)


@router.post("/authenticator/confirm", dependencies=[Depends(never_keep)])
async def confirm_authenticator(
    data: Code, user: MaySetUp, response: Response, session: DbSession
) -> BackupCodes:
    session_id, codes = await service.confirm_authenticator(user, data.code, session)
    _finish(response, user, session_id)
    return BackupCodes(backup_codes=codes)
