from datetime import UTC, datetime
from decimal import Decimal

import pytest
from faker import Faker
from pydantic import HttpUrl
from ulid import ULID

from app.utils.orjson import serializer


def test_datetime(faker: Faker) -> None:
    value = faker.date_time(tzinfo=UTC)
    dumped = serializer.dumps(value)
    loaded = serializer.loads(dumped)
    assert loaded.endswith("Z")
    assert datetime.fromisoformat(loaded) == value


def test_ulid(faker: Faker) -> None:
    value = ULID.from_bytes(faker.binary(length=16))
    dumped = serializer.dumps(value)
    loaded = serializer.loads(dumped)
    assert ULID.from_str(loaded) == value


def test_http_url(faker: Faker) -> None:
    value = HttpUrl(faker.url())
    dumped = serializer.dumps(value)
    loaded = serializer.loads(dumped)
    assert HttpUrl(loaded) == value


def test_decimal(faker: Faker) -> None:
    value = faker.pydecimal()
    dumped = serializer.dumps(value)
    loaded = serializer.loads(dumped)
    assert Decimal(loaded) == value


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_float_dumps_as_null(value: float) -> None:
    assert serializer.dumps({"value": value}) == b'{"value":null}'


@pytest.mark.parametrize("data", [b"NaN", b"Infinity", b"-Infinity"])
def test_non_finite_literal_is_rejected(data: bytes) -> None:
    with pytest.raises(ValueError, match=r".+"):
        serializer.loads(data)
