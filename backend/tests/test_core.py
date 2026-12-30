import subprocess
import sys

import pytest
from alembic import command
from alembic.config import Config
from pydantic import ValidationError

from backend.app.auth.schema import SignUp
from backend.app.core.celery_app import celery_app
from backend.app.core.config import Settings
from backend.app.core.db import engine
from backend.app.main import app
from backend.tests.conftest import client


@pytest.fixture
async def new_connections():
    """Open ones remember the old tables, so the next test would fail"""
    yield
    await engine.dispose()


def test_migrations_match_the_models_and_can_be_undone(new_connections):
    config = Config("alembic.ini")
    command.check(config)
    command.downgrade(config, "base")
    command.upgrade(config, "head")


@pytest.mark.parametrize("key", ["", "short"])
def test_weak_keys_are_refused(key):
    with pytest.raises(ValidationError):
        Settings(SIGNING_KEY=key)


@pytest.mark.parametrize(
    "module",
    [
        "main",
        "core.celery_app",
        "scripts.add_staff",
        "scripts.holidays",
        "scripts.pay_now",
        "scripts.reset_authenticator",
        "scripts.show_ledger",
        "scripts.practice_shop",
    ],
)
def test_it_starts_by_itself(module):
    """Here the whole app is loaded already, which hides imports that go in a circle"""
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-c", f"import backend.app.{module}"],
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr[-500:]


def test_task_contents_stay_out_of_events():
    headers = celery_app.amqp.as_task_v2(
        "id", "name", args=(b"DOCUMENT",), kwargs={"html": "code 987654"}
    ).headers
    assert "DOCUMENT" not in headers["argsrepr"]
    assert "987654" not in headers["kwargsrepr"]


def test_passwords_do_not_appear_when_printed():
    data = SignUp(
        email="a@example.com",
        password="my-secret-password",
        first_name="A",
        last_name="B",
        business_name="Shop",
        kind="individual",
    )
    assert "my-secret-password" not in repr(data)


async def test_unexpected_errors_hide_the_details():
    @app.get("/test/crash")
    async def crash():
        raise RuntimeError("database password is hunter2")

    r = await client().get("/test/crash")
    assert r.status_code == 500 and "hunter2" not in r.text
    assert r.json()["detail"]["message"] == "Something went wrong"
