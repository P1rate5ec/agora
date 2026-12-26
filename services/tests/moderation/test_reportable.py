"""Everything a member writes that others can see can be reported, read by staff and taken down (moderation/content.py).

A new table, or a new text column in a listed table, fails here until its module says in `reportable.py` how it is
reported, or why it does not need to be. This is a permanent test: extend `reportable.py`, not the exceptions below."""
from __future__ import annotations

import re

import pytest
from sqlalchemy import JSON, String, Text
from sqlalchemy.types import TypeDecorator

import agora.main  # noqa: F401 - loads every module's tables, so this file says the same alone and in the whole suite
from agora.core.db import Base
from agora.modules.moderation import content

CORE = {
    "users": "the name is reported with the profile", "event_log": "events of the system, ids only", "event_outbox": "events of the system",
    "core_job_runs": "system", "core_side_effects": "system",
    "core_feature_switches": "system", "core_request_stats": "counters",
}
# Columns that hold no words of a member: ids, keys, codes and states of the system.
CODE = re.compile(r"(^id$|_id$|_ids$|_ref$|_enc$|_sig$|_hash$|_sha256$|_key$|_keys?_|^embedder$|^sha256$|^status$|_status$|^state$|_state$|"
                  r"_by$|_by_(user|group)$|_tag$|_pubkey$|_email$|_account$|^user_[ab]$|^kind$|_kind$|^slug$|^model$|_error$|^nonce$|^ciphertext$|envelope$|^wrapped_key$|^region$|^currency$)")
SHORT = 40  # shorter strings are codes, dates and enumerations


def _wordy(col) -> bool:
    kind = col.type.impl_instance if isinstance(col.type, TypeDecorator) else col.type
    if "Embedding" in type(col.type).__name__ or CODE.search(col.name):
        return False
    return isinstance(kind, (Text, JSON)) or (isinstance(kind, String) and (kind.length or 999) > SHORT)


def _module(table: str) -> str:
    head = table.split("_")[0]
    return "groups" if table == "groups" else head


def _tables():
    return {t.name: t for t in Base.metadata.tables.values() if any(_wordy(c) for c in t.columns)}


def test_every_table_with_text_can_be_reported_or_says_why_not():
    covered = {s.model.__tablename__ for s in content.surfaces().values()}
    excused = {t for reasons in content.not_shown().values() for t in reasons} | set(CORE)
    missing = sorted(set(_tables()) - covered - excused)
    assert not missing, ("these tables hold text and no reportable.py mentions them; add a Surface, or NOT_SHOWN with the "
                         f"reason: {missing}")


def test_every_text_column_of_a_reported_table_is_read_by_staff_or_excused():
    named: dict[str, set[str]] = {}
    for s in content.surfaces().values():
        named.setdefault(s.model.__tablename__, set()).update(c.strip("_") for c in (*s.text, *s.other))
    missing = {t: cols for t, known in named.items()
               if (cols := sorted(c.name for c in Base.metadata.tables[t].columns if _wordy(c) and c.name not in known))}
    assert not missing, f"name these columns in `text` or, with a reason, in `other`: {missing}"


def test_exceptions_are_about_real_tables_of_that_module_and_not_also_reported():
    names, covered = set(Base.metadata.tables), {s.model.__tablename__ for s in content.surfaces().values()}
    for module, reasons in content.not_shown().items():
        for table, why in reasons.items():
            assert table in names, f"{module}: {table} does not exist"
            assert _module(table) == module, f"{module} cannot excuse {table}"
            assert table not in covered, f"{table} is both reported and excused"
            assert len(why) > 3, table


@pytest.mark.parametrize("ref", sorted(content.surfaces()))
def test_a_surface_is_complete(ref):
    s = content.surfaces()[ref]
    columns = set(s.model.__mapper__.attrs.keys())
    for name in (*s.text, *s.other, *(w.split(".")[0] for w in s.wipe or ()), *s.keep, s.by, *s.stays):
        assert name in columns, name
    if isinstance(s.author, str):
        assert s.author in columns
    assert s.label and s.label[0].isupper() and "_" not in s.label
    assert len(f"{s.ref}:{'x' * 32}") <= 128
    assert not (s.fixed and (s.hide or s.wipe)), "either it can be taken down or it cannot"
    if s.wipe is None and s.hide is None and not s.fixed:
        dicts = [c for c in s.text if isinstance(getattr(s.model, c).type, TypeDecorator) and _is_dict(s.model, c)]
        assert not dicts, f"say in `wipe` what happens to {dicts}"
    if s.wipe is not None:  # nothing is left standing by oversight
        left = set(s.text) - {w.split(".")[0] for w in s.wipe}
        assert left == set(s.stays), f"clear these columns too, or say in `stays` why they stay: {left ^ set(s.stays)}"
    if s.hide is not None and not s.final:
        assert s.keep or s.unhide, "say how it is put back"


@pytest.mark.parametrize("ref", sorted(r for r, s in content.surfaces().items() if s.within))
def test_a_part_belongs_to_something_that_can_be_reported(ref):
    s = content.surfaces()[ref]
    whole = content.surfaces()[s.within[0]]
    assert whole.within is None, "name the whole itself, not another part"
    if isinstance(s.within[1], str):
        assert s.within[1] in s.model.__mapper__.attrs
        assert (s.within[2] if len(s.within) > 2 else whole.by) in whole.model.__mapper__.attrs
    else:
        str(s.within[1](whole.model(id="x")))  # the condition can be made


def _is_dict(model, name: str) -> bool:
    default = model.__table__.c[getattr(model, name).property.columns[0].name].default
    if default is None or not callable(default.arg):
        return False
    try:
        return isinstance(default.arg(None), dict)
    except TypeError:
        return isinstance(default.arg(), dict)


def test_every_module_describes_itself():
    import pkgutil

    import agora.modules as package

    tables = {_module(t) for t in _tables()}
    for info in pkgutil.iter_modules(package.__path__):
        if info.name in tables:
            assert info.name in content.not_shown(), f"{info.name} has no reportable.py"
