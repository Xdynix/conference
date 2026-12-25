from collections.abc import Iterator
from contextlib import suppress
from functools import partial
from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from django.apps import apps
from django.conf import LazySettings
from django.core.files.storage import FileSystemStorage
from django.db import models
from django.test import Client
from django.utils import timezone
from faker import Faker
from loguru import logger
from post_office.models import Attachment  # noqa: TID251
from pytest_mock import MockerFixture

from app.ninja.core import AppNinjaAPI


@pytest.fixture(autouse=True, scope="session")
def editable_auto_now_add_field() -> None:
    model: type[models.Model]
    for model in apps.get_models():
        for field in model._meta.fields:
            if not isinstance(field, models.DateTimeField):
                continue
            if not field.auto_now_add:
                continue
            field.auto_now_add = False
            field.default = timezone.now


@pytest.fixture(autouse=True, scope="session")
def patch_asyncio_self_pipe_for_codex_sandbox() -> Iterator[None]:
    import asyncio.selector_events as se
    import os
    import socket

    reader, writer = socket.socketpair()
    try:
        try:
            writer.send(b"\0")
        except PermissionError:
            # The Codex sandbox denies sendto() even on AF_UNIX socketpairs, so
            # socketpair.send() raises PermissionError, asyncio selector-loop
            # wakeups never fire, and valid async tests hang. os.write() is not
            # denied. TODO: Remove this workaround once the sandbox is fixed, see
            # https://github.com/openai/codex/issues/24933
            def patched_write_to_self(self):  # type: ignore[no-untyped-def]
                csock = self._csock
                if csock is None:
                    return
                with suppress(OSError):
                    os.write(csock.fileno(), b"\0")

            original = se.BaseSelectorEventLoop._write_to_self  # type: ignore[attr-defined]
            se.BaseSelectorEventLoop._write_to_self = patched_write_to_self  # type: ignore[attr-defined]
            try:
                yield
            finally:
                se.BaseSelectorEventLoop._write_to_self = original  # type: ignore[attr-defined]
            return
    finally:
        reader.close()
        writer.close()

    yield


@pytest.fixture(autouse=True)
def weak_password_hasher(settings: LazySettings) -> None:
    # Use weak password hasher in testing to increase speed.
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture(autouse=True)
def disable_serve_static(settings: LazySettings) -> None:
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
        },
    }
    settings.MIDDLEWARE = [
        middleware
        for middleware in settings.MIDDLEWARE
        if middleware != "servestatic.middleware.ServeStaticMiddleware"
    ]


@pytest.fixture(autouse=True)
def media_root(tmp_path: Path, settings: LazySettings) -> Path:
    settings.MEDIA_ROOT = tmp_path
    return tmp_path


@pytest.fixture
def faker(faker: Faker, mocker: MockerFixture) -> Faker:
    """Keep usernames and emails unique within a test, as the database requires."""
    mocker.patch.object(faker, "user_name", faker.unique.user_name)
    mocker.patch.object(faker, "email", faker.unique.email)
    return faker


@pytest.fixture
def api() -> AppNinjaAPI:
    """``AppNinjaAPI`` instance for testing.

    Creates an API instance with the same configuration as production but uses a unique
    URL namespace to avoid conflicts when registering test routes alongside the main
    application routes.
    """
    return AppNinjaAPI.build(urls_namespace=f"test-{uuid4().hex}")


@pytest.fixture
def api_client(client: Client) -> Client:
    for method in ("post", "put", "patch", "delete"):
        func = getattr(client, method)
        setattr(client, method, partial(func, content_type="application/json"))
    return client


@pytest.fixture
def mock_cf_turnstile(mocker: MockerFixture) -> MagicMock:
    return mocker.patch(
        "app.utils.cf_turnstile.decorators.check_cf_turnstile_response",
        return_value=None,
    )


@pytest.fixture
def test_data_dir() -> Path:
    return Path(__file__).parent / "data"


@pytest.fixture(autouse=True)
def fail_on_audit_errors(request: pytest.FixtureRequest) -> Iterator[None]:
    """Fail the test if the audit module logs an error.

    The audit service swallows exceptions to avoid breaking business responses. This
    fixture ensures those silent failures surface during testing. Mark a test with
    ``@pytest.mark.expect_audit_error`` to opt out (e.g. when testing the error path
    itself).
    """
    errors: list[str] = []
    sink_id = logger.add(
        lambda msg: errors.append(str(msg)),
        level="ERROR",
        filter="app.audit.services",
    )
    yield
    logger.remove(sink_id)
    if not request.node.get_closest_marker("expect_audit_error"):
        assert not errors, f"Unexpected audit error logged: {errors[0]}"


@pytest.fixture
def queue(settings: LazySettings, tmp_path: Path, mocker: MockerFixture) -> Path:
    """Route the default mailer through the queue and deliver into ``mailoutbox``."""
    settings.MAILERS = {
        "default": {"BACKEND": "app.infra.mail.EmailBackend"},
        "delivery": {"BACKEND": "django.core.mail.backends.locmem.EmailBackend"},
    }
    mocker.patch.object(
        Attachment._meta.get_field("file"),
        "storage",
        FileSystemStorage(location=tmp_path),
    )
    return tmp_path
