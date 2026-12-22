# pydantic-core stands in for orjson for now; see the TODO in pyproject.toml.

from decimal import Decimal
from typing import Any

from pydantic import HttpUrl
from pydantic_core import from_json, to_json
from ulid import ULID


def default(obj: Any) -> Any:
    """Serialize non-standard type."""
    match obj:
        case ULID() | HttpUrl() | Decimal():
            return str(obj)
        case _:  # pragma: no cover
            raise TypeError(f"Object of type {type(obj).__name__} is not serializable.")


class ORJSONSerializer:
    @classmethod
    def dumps(cls, obj: Any) -> bytes:
        return to_json(obj, inf_nan_mode="null", fallback=default)

    @classmethod
    def loads(cls, data: bytes) -> Any:
        return from_json(data, allow_inf_nan=False)


serializer = ORJSONSerializer()
