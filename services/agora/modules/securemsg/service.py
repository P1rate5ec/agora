"""Secure messaging logic: device key directory, small groups and a sealed mailbox. The server cannot read any message.

The parts: `policy` (limits, who may reach whom), `devices` + `history` (keys), `groups`, `mailbox`, `lifecycle` (expiry,
bans, blocks, deletion, export, reports), `pgp` + `pgpkeys` (OpenPGP checks). `protocol` and `envelope` are references for
members' devices. This file is the front door for the router, handlers and api.py."""
from __future__ import annotations

from .devices import (
    approve,
    bundle_fingerprint,
    bundles_for,
    contacts,
    finish_recovery,
    history_for,
    live_devices,
    new_challenge,
    own_view,
    register_device,
    rename,
    renew_key,
    revoke_device,
    rotate_prekey,
    start_recovery,
    statement,
)
from .lifecycle import erase_user, export_user_data, on_banned, purge_expired, report
from .mailbox import ack, drop_between, inbox, send
from .policy import (
    DEFAULT_SUITE,
    MAX_CIPHERTEXT,
    MAX_DELIVERIES,
    MAX_DEVICE_NAME,
    MAX_DEVICES,
    MAX_GROUP_MEMBERS,
    MAX_PGP_KEY,
    PAGE_ITEMS,
    Rejected,
    enabled_suites,
    may_contact,
    new_conv_id,
    pq_enabled,
    recovery_wait_hours,
    retention_days,
)

__all__ = [
    "DEFAULT_SUITE", "MAX_CIPHERTEXT", "MAX_DELIVERIES", "MAX_DEVICES", "MAX_DEVICE_NAME", "MAX_GROUP_MEMBERS",
    "MAX_PGP_KEY", "PAGE_ITEMS", "Rejected", "ack", "approve", "bundle_fingerprint", "bundles_for", "contacts",
    "drop_between", "enabled_suites", "erase_user", "export_user_data", "finish_recovery", "history_for", "inbox",
    "live_devices", "may_contact", "new_challenge", "new_conv_id", "on_banned", "own_view", "pq_enabled", "purge_expired",
    "recovery_wait_hours", "register_device", "rename", "renew_key", "report", "retention_days", "revoke_device",
    "rotate_prekey", "send", "start_recovery", "statement",
]
