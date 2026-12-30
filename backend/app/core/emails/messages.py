from datetime import datetime, timedelta

from jinja2 import Environment, FileSystemLoader, select_autoescape

from backend.app.core.config import settings
from backend.app.core.emails.config import TEMPLATES_DIR
from backend.app.core.logging import get_logger
from backend.app.core.money import cedis
from backend.app.core.tasks.email import send_email_task

logger = get_logger()

email_env = Environment(
    loader=FileSystemLoader(TEMPLATES_DIR),
    # Not the plain text ones, where & would become &amp;
    autoescape=select_autoescape(["html"]),
)


def queue_email(template: str, subject: str, to: str, **context) -> None:
    context |= {
        "site_name": settings.SITE_NAME,
        "support_email": settings.SUPPORT_EMAIL,
    }
    task = send_email_task.delay(
        recipients=[to],
        subject=subject,
        html_content=email_env.get_template(f"{template}.html").render(**context),
        plain_content=email_env.get_template(f"{template}.txt").render(**context),
    )
    logger.info(f"Email task {task.id} queued: {template}")


def web_link(path: str, token: str) -> str:
    # After the #, so the token never reaches server logs or other sites
    return f"{settings.WEB_BASE_URL}{path}#token={token}"


def send_activation_email(email: str, token: str) -> None:
    queue_email(
        "activation",
        "Activate your account",
        email,
        activation_url=web_link("/activate", token),
        expiry_hours=settings.ACTIVATION_TOKEN_EXPIRATION_MINUTES // 60,
    )


def send_account_exists_email(email: str) -> None:
    queue_email(
        "account_exists",
        "You already have an account",
        email,
        login_url=f"{settings.WEB_BASE_URL}/login",
        reset_url=f"{settings.WEB_BASE_URL}/forgot-password",
    )


def send_login_otp_email(email: str, otp: str) -> None:
    queue_email(
        "login_otp",
        "Your sign-in code",
        email,
        otp=otp,
        expiry_time=settings.OTP_EXPIRATION_MINUTES,
    )


def send_payout_account_code_email(
    email: str, code: str, business_name: str, account: str, holder_name: str
) -> None:
    queue_email(
        "payout_account_code",
        "Confirm your payout account",
        email,
        code=code,
        business_name=business_name,
        account=account,
        holder_name=holder_name,
        expiry_time=settings.OTP_EXPIRATION_MINUTES,
    )


def send_payout_account_changed_email(
    email: str,
    *,
    business_name: str,
    old_account: str,
    new_account: str,
    holder_name: str,
    starts_at: datetime,
) -> None:
    queue_email(
        "payout_account_changed",
        "Your payout account is changing",
        email,
        business_name=business_name,
        old_account=old_account,
        new_account=new_account,
        holder_name=holder_name,
        starts_at=f"{starts_at:%A} {starts_at.day} {starts_at:%B at %H:%M}",
        payouts_url=f"{settings.WEB_BASE_URL}/dashboard/payouts",
    )


def send_payout_problem_email(
    email: str,
    *,
    failed: bool,
    business_name: str,
    amount: str,
    account: str,
    reason: str,
    what_next: str,
    simulated: bool,
) -> None:
    queue_email(
        "payout_problem",
        "A payout didn't go through" if failed else "A payout is waiting for a check",
        email,
        failed=failed,
        business_name=business_name,
        amount=amount,
        account=account,
        reason=reason,
        what_next=what_next,
        simulated=simulated,
        payouts_url=f"{settings.WEB_BASE_URL}/dashboard/payouts",
    )


def send_shop_paused_email(
    email: str, business_name: str, *, payments_too: bool, reason: str | None
) -> None:
    queue_email(
        "shop_paused",
        "Your shop is paused",
        email,
        business_name=business_name,
        payments_too=payments_too,
        reason=reason,
        home_url=f"{settings.WEB_BASE_URL}/dashboard",
    )


def send_shop_continues_email(email: str, business_name: str) -> None:
    queue_email(
        "shop_continues",
        "Your shop can continue",
        email,
        business_name=business_name,
        home_url=f"{settings.WEB_BASE_URL}/dashboard",
    )


def send_terms_changed_email(
    email: str, business_name: str, title: str, lines: list[str]
) -> None:
    queue_email(
        "terms_changed",
        title,
        email,
        business_name=business_name,
        title=title,
        lines=lines,
    )


def send_business_approved_email(
    email: str, business_name: str, payment_limit: int, daily_limit: int
) -> None:
    queue_email(
        "business_approved",
        "Your business is approved",
        email,
        business_name=business_name,
        payment_limit=cedis(payment_limit),
        daily_limit=cedis(daily_limit),
        home_url=f"{settings.WEB_BASE_URL}/dashboard",
    )


def send_business_refused_email(email: str, business_name: str, reason: str) -> None:
    queue_email(
        "business_refused",
        "We couldn't approve your business",
        email,
        business_name=business_name,
        reason=reason,
        papers_url=f"{settings.WEB_BASE_URL}/dashboard/papers",
    )


def send_authenticator_reset_email(email: str, admin: str | None) -> None:
    queue_email(
        "authenticator_reset",
        "Your authenticator app was reset",
        email,
        admin=admin,
        login_url=f"{settings.WEB_BASE_URL}/login",
    )


def send_welcome_email(
    email: str, first_name: str, role: str, token: str, hours: int
) -> None:
    queue_email(
        "welcome",
        f"You now work at {settings.SITE_NAME}",
        email,
        first_name=first_name,
        role=role,
        password_url=web_link("/reset-password", token),
        hours=hours,
        forgot_url=f"{settings.WEB_BASE_URL}/forgot-password",
    )


def send_to_do_email(email: str, count: int) -> None:
    """Only the number, because an email can be read by others"""
    what = "1 thing is" if count == 1 else f"{count} things are"
    queue_email(
        "to_do",
        f"{what} waiting for you",
        email,
        what=what,
        to_do_url=f"{settings.WEB_BASE_URL}/staff",
    )


def send_password_reset_email(email: str, token: str) -> None:
    queue_email(
        "password_reset",
        "Reset your password",
        email,
        reset_url=web_link("/reset-password", token),
        expiry_time=settings.PASSWORD_RESET_TOKEN_EXPIRATION_MINUTES,
    )


def send_account_lockout_email(email: str, lockout_time: datetime) -> None:
    pause = timedelta(minutes=settings.LOCKOUT_DURATION_MINUTES)
    queue_email(
        "account_lockout",
        "Security alert: failed sign-in attempts",
        email,
        lockout_duration=settings.LOCKOUT_DURATION_MINUTES,
        lockout_time=lockout_time.strftime("%Y-%m-%d %H:%M:%S UTC"),
        unlock_time=(lockout_time + pause).strftime("%Y-%m-%d %H:%M:%S UTC"),
    )
