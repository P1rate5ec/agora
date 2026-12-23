"""Static check: every request-model text or list field has an upper bound.

A field with no `max_length` accepts a string or a list of any size. The bounds live in `agora.fieldlimits` and are
generous (well above the web and phone forms), so a new field should simply use one of them:

    note: str = Field("", max_length=LINE)
    topics: list[Text] = Field(default_factory=list, max_length=ITEMS)

A `Literal` (or enum) field needs nothing: its values are already the bound. Settings classes are configuration read
from the environment, not request bodies, so they are out of scope.
"""
from __future__ import annotations

import enum
import importlib
import pathlib
import typing

import pydantic
import pytest
from pydantic_settings import BaseSettings

MODULES = pathlib.Path(__file__).resolve().parents[2] / "agora" / "modules"
PACKAGE = "agora.modules"

# Fields that are bounded elsewhere, with the reason. Keep this list empty if you can.
ALLOWED: dict[str, str] = {}


def _import_every_module() -> None:
    for path in sorted(MODULES.rglob("*.py")):
        if path.name == "__init__.py":
            continue
        name = f"{PACKAGE}." + str(path.relative_to(MODULES).with_suffix("")).replace("/", ".")
        try:
            importlib.import_module(name)
        except Exception:  # noqa: BLE001, S112 - optional dependency; its models are checked when it imports
            continue


def _models() -> list[type[pydantic.BaseModel]]:
    out: list[type[pydantic.BaseModel]] = []

    def walk(cls: type) -> None:
        for sub in cls.__subclasses__():
            if sub.__module__.startswith(PACKAGE) and not issubclass(sub, BaseSettings):
                out.append(sub)
            walk(sub)

    walk(pydantic.BaseModel)
    return out


def _text_or_list(annotation: object) -> bool:
    """True for a field whose size a caller controls: text, or a list of anything."""
    origin = typing.get_origin(annotation)
    if origin is typing.Literal:
        return False  # the allowed values are the bound
    if isinstance(annotation, type) and issubclass(annotation, enum.Enum):
        return False
    if origin is dict:
        # A mapping's own size is not what this check is about: `max_length` would bound the number of keys and say
        # nothing about the values. Free-JSON request fields are tracked separately (see the lane report).
        return False
    if annotation is str or origin in (list, set, tuple, frozenset):
        return True
    if origin is not None:  # Optional[...] / unions / Annotated
        return any(_text_or_list(a) for a in typing.get_args(annotation) if a is not type(None))
    return False


def _bounded(field: pydantic.fields.FieldInfo) -> bool:
    return "max_length" in repr(field) or "MaxLen" in repr(field)


@pytest.fixture(scope="module")
def unbounded() -> list[str]:
    _import_every_module()
    out = []
    for model in _models():
        for name, field in model.model_fields.items():
            if _text_or_list(field.annotation) and not _bounded(field):
                out.append(f"{model.__module__}.{model.__name__}.{name}")
    return sorted(set(out))


def test_every_request_field_is_bounded(unbounded):
    new = [f for f in unbounded if f not in ALLOWED]
    assert not new, ("these request fields accept text or lists of any size; give them a bound from "
                     f"agora.fieldlimits (ID, CODE, NAME, URL, HASH, LINE, TEXT, BLOB, ITEMS): {new}")


def test_the_allow_list_has_no_stale_entries(unbounded):
    assert sorted(set(ALLOWED) - set(unbounded)) == []


def test_the_shared_bounds_are_generous_enough_for_real_use():
    """Guard against someone tightening a shared bound below what the forms and columns already allow."""
    from agora import fieldlimits as fl

    assert fl.ID >= 64 and fl.CODE >= 32 and fl.NAME >= 200 and fl.URL >= 1000
    assert fl.LINE >= 2_000 and fl.TEXT >= 10_000 and fl.BLOB >= 1_000_000 and fl.ITEMS >= 100


def test_lists_that_are_long_in_real_research_are_not_cut_short():
    """Data rows, references, author lists and embedding vectors run past the everyday list limit."""
    from agora.modules.anomaly import router as anomaly
    from agora.modules.manyhands import router as manyhands

    assert len(manyhands.SubmitIn(data=[{"x": i} for i in range(5_000)], protocol_version=1, deviations=[]).data) == 5_000
    bound = [m.max_length for m in anomaly.EntryIn.model_fields["vector"].metadata if hasattr(m, "max_length")]
    assert bound and bound[0] >= 4_096
