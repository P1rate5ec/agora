"""Check a Bitcoin address without a node or any library: network, checksum, and the output script it stands for.

Base58Check (P2PKH, P2SH) and segwit addresses (BIP-173 bech32 for version 0, BIP-350 bech32m for version 1 and up).
Testnet and regtest share their base58 version bytes, so those two cannot be told apart there; bech32 can."""
from __future__ import annotations

import hashlib

from .bitcoin import _CHARSET, HRP, _hrp_expand, _polymod

_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_VERSIONS = {"mainnet": (0x00, 0x05), "testnet": (0x6F, 0xC4), "regtest": (0x6F, 0xC4)}
_BECH32M = 0x2BC830A3


class InvalidAddress(ValueError):
    """Not an address of the expected network, or mistyped (its checksum does not match)."""


def _base58_payload(text: str) -> bytes:
    num = 0
    for ch in text:
        pos = _B58.find(ch)
        if pos < 0:
            raise InvalidAddress("not a Bitcoin address")
        num = num * 58 + pos
    raw = num.to_bytes((num.bit_length() + 7) // 8, "big")
    raw = b"\0" * (len(text) - len(text.lstrip("1"))) + raw
    body, check = raw[:-4], raw[-4:]
    if len(raw) != 25 or hashlib.sha256(hashlib.sha256(body).digest()).digest()[:4] != check:
        raise InvalidAddress("this address has a typing mistake (its checksum does not match)")
    return body


def _segwit_program(text: str, network: str) -> tuple[int, bytes]:
    if text != text.lower() and text != text.upper():
        raise InvalidAddress("not a Bitcoin address")
    text = text.lower()
    hrp, _, data = text.rpartition("1")
    if hrp != HRP[network]:
        raise InvalidAddress(f"this address is not for {network}")
    values = [_CHARSET.find(c) for c in data]
    if len(text) > 90 or len(values) < 8 or -1 in values:
        raise InvalidAddress("not a Bitcoin address")
    version, const = values[0], _polymod(_hrp_expand(hrp) + values)
    if const != (1 if version == 0 else _BECH32M):
        raise InvalidAddress("this address has a typing mistake (its checksum does not match)")
    acc = bits = 0
    out = bytearray()
    for v in values[1:-6]:
        acc, bits = (acc << 5) | v, bits + 5
        if bits >= 8:
            bits -= 8
            out.append((acc >> bits) & 0xFF)
            acc &= (1 << bits) - 1
    sizes = (20, 32) if version == 0 else (32,) if version == 1 else tuple(range(2, 41))
    if version > 16 or bits >= 5 or acc or len(out) not in sizes:
        raise InvalidAddress("not a Bitcoin address")
    return version, bytes(out)


def output_script(address: str, network: str) -> bytes:
    """The scriptPubKey `address` pays to; InvalidAddress when it is mistyped or belongs to another network."""
    if network not in HRP:
        raise InvalidAddress("unknown network")
    a = (address or "").strip()
    if a.lower().startswith(tuple(f"{h}1" for h in HRP.values())):
        version, program = _segwit_program(a, network)
        return bytes([0x50 + version if version else 0, len(program)]) + program
    if not a:
        raise InvalidAddress("not a Bitcoin address")
    body = _base58_payload(a)
    p2pkh, p2sh = _VERSIONS[network]
    if body[0] == p2pkh:
        return b"\x76\xa9\x14" + body[1:] + b"\x88\xac"
    if body[0] == p2sh:
        return b"\xa9\x14" + body[1:] + b"\x87"
    raise InvalidAddress(f"this address is not for {network}")
