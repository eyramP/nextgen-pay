import io
from urllib.parse import parse_qs, urlparse

import pytest
from alembic import command
from alembic.config import Config
from PIL import Image
from pydantic import ValidationError

from backend.app.auth.schema import SignUp
from backend.app.core.celery_app import celery_app
from backend.app.core.config import Settings
from backend.app.core.db import engine
from backend.app.core.tasks import private_image
from backend.app.core.utils.image import validate_image
from backend.app.core.utils.private_image import image_link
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


def test_task_contents_stay_out_of_events():
    headers = celery_app.amqp.as_task_v2(
        "id", "name", args=(b"DOCUMENT",), kwargs={"html": "code 987654"}
    ).headers
    assert "DOCUMENT" not in headers["argsrepr"]
    assert "987654" not in headers["kwargsrepr"]


def test_documents_upload_privately_and_links_expire(monkeypatch):
    seen = {}

    def upload(data, **options):
        seen.update(options)
        return {"public_id": "merchants/1/doc", "format": "png"}

    monkeypatch.setattr(private_image.cloudinary.uploader, "upload", upload)
    private_image.cloudinary.config(cloud_name="c", api_key="k", api_secret="s")
    saved = private_image.upload_private_image_task.run(b"x", "merchants/1")
    assert seen["type"] == "authenticated"
    assert saved == "private:merchants/1/doc.png"
    query = parse_qs(urlparse(image_link(saved)).query)
    assert {"signature", "expires_at"} <= query.keys()


def test_only_real_images_are_accepted():
    picture = io.BytesIO()
    Image.new("RGB", (10, 10)).save(picture, "PNG")
    assert validate_image(picture.getvalue())[0]
    assert not validate_image(b"<script>alert(1)</script>")[0]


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
