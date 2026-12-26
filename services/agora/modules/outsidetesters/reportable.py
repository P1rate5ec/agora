"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface

from .models import Enrollment, Finding, Programme

SURFACES = [
    Surface("programme", "Testing programme", Programme, text=("title", "model_label", "field", "scope", "rules", "finding_definition"),
            other={"bounty_table": "amounts"}),
    Surface("finding", "Finding", Finding, author="tester_id",
            text=("title", "body", "evidence", "triage_note", "dispute_statement", "arbiter_note"),
            other={"suggested_duplicate_of": "an id", "duplicate_of": "an id", "reminded": "a date"}),
    Surface("application", "Application to test", Enrollment, text=("evidence", "note"), author="tester_id"),
]
