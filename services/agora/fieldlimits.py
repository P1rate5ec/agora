"""Shared upper bounds for request fields (every module's request models use these).

Why: a request model field with no `max_length` accepts a string or list of any size, so one request can make the
server build, validate, log and store megabytes of text. These bounds are deliberately generous - every one of them
is well above what the web and phone forms allow and above the matching database column - so they never get in the
way of real use; they only stop the absurd. A field with a tighter rule of its own keeps it: these are the default
ceilings, not the product's rules.

Rules of thumb:
- `ID` for an id Agora or a payment provider assigns (database columns are 64 or 128 characters).
- `CODE` for a short machine value: a kind, status, role, currency, visibility, locale.
- `NAME` for something a person names: a title, label, handle, display or pen name (web forms allow 100-200).
- `LINE` for a short piece of writing: a note, reason, teaser, one-line summary (web forms allow up to 2000).
- `TEXT` for free text: a body, description, abstract, answer, message (web forms allow up to 6000).
- `URL` for a link, DOI, handle or path; `HASH` for a hash, signature, token or key.
- `BLOB` for base64 or file-shaped content sent inside JSON.
- `ITEMS` for how many entries a list may hold; list items of plain text use `Text`, `Line`, `Name` or `Id`.
"""
from __future__ import annotations

from typing import Annotated

from pydantic import Field

ID = 128
CODE = 64
NAME = 300
URL = 2_000
HASH = 512
LINE = 4_000
TEXT = 20_000
BLOB = 5_000_000
ITEMS = 200
ROWS = 10_000  # lists that are long in real research: data rows, reference and author lists, file hashes, vectors

# Bounded item types for lists (`list[Text]`), and for fields that want the ceiling without their own Field(...).
Id = Annotated[str, Field(max_length=ID)]
Code = Annotated[str, Field(max_length=CODE)]
Name = Annotated[str, Field(max_length=NAME)]
Url = Annotated[str, Field(max_length=URL)]
Hash = Annotated[str, Field(max_length=HASH)]
Line = Annotated[str, Field(max_length=LINE)]
Text = Annotated[str, Field(max_length=TEXT)]
Blob = Annotated[str, Field(max_length=BLOB)]
