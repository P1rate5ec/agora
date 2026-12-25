"""RFC 3161 timestamps: the request, and a real check of the answer.

`verify_response` accepts an answer only when it was granted, covers our hash and nonce, and its signature is valid under
a timestamping certificate that was in force. Whether that certificate belongs to an authority you trust is a separate
question: `trusted` is True only when it chains to a certificate in AGORA_SEAL_TSA_CA_FILE (PEM), else False.
"""
from __future__ import annotations

import base64
import hashlib
import os
from datetime import UTC, datetime, timedelta
from typing import Any

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa

from .der import DerError, Node, der_int, read, tlv

SHA256_OID = bytes.fromhex("0609608648016503040201")  # 2.16.840.1.101.3.4.2.1
HASHES: dict[str, Any] = {"2.16.840.1.101.3.4.2.1": hashes.SHA256, "2.16.840.1.101.3.4.2.2": hashes.SHA384,
                          "2.16.840.1.101.3.4.2.3": hashes.SHA512}
SIGNED_DATA, TST_INFO = "1.2.840.113549.1.7.2", "1.2.840.113549.1.9.16.1.4"
ATTR_CONTENT_TYPE, ATTR_DIGEST = "1.2.840.113549.1.9.3", "1.2.840.113549.1.9.4"
CLOCK_SKEW = timedelta(minutes=10)


class BadTimestamp(ValueError):
    """The authority's answer does not prove what was asked."""


def build_tsq(sha256_hex: str, nonce: int) -> bytes:
    """DER TimeStampReq: version 1, messageImprint (sha256), nonce, certReq TRUE."""
    imprint = tlv(0x30, tlv(0x30, SHA256_OID + b"\x05\x00") + tlv(0x04, bytes.fromhex(sha256_hex)))
    return tlv(0x30, der_int(1) + imprint + der_int(nonce) + tlv(0x01, b"\xff"))


def _time(node: Node) -> datetime:
    text = node.value.decode("ascii")
    if node.tag != 0x18 or not text.endswith("Z"):
        raise BadTimestamp("unreadable time")
    return datetime.strptime(text[:14], "%Y%m%d%H%M%S").replace(tzinfo=UTC)


def _tst(content: bytes) -> dict[str, Any]:
    parts = read(content)[0].children()
    alg, digest = parts[2].children()
    out: dict[str, Any] = {"policy": parts[1].oid(), "hash_oid": alg.children()[0].oid(), "digest": digest.value,
                           "serial": parts[3].integer(), "time": _time(parts[4]), "nonce": None}
    for extra in parts[5:]:
        if extra.tag == 0x02:
            out["nonce"] = extra.integer()
    return out


def _signer(info: Node, certs: list[x509.Certificate]) -> tuple[x509.Certificate, list[Node]]:
    parts = info.children()
    sid = parts[1]
    for c in certs:
        if sid.tag == 0x30:
            issuer, serial = sid.children()
            if c.serial_number == serial.integer() and c.issuer.public_bytes() == issuer.raw:
                return c, parts
        elif sid.tag == 0x80:
            try:
                ski = c.extensions.get_extension_for_class(x509.SubjectKeyIdentifier).value.digest
            except x509.ExtensionNotFound:
                continue
            if ski == sid.value:
                return c, parts
    raise BadTimestamp("the signing certificate is missing")


def _check_signature(cert: x509.Certificate, signature: bytes, data: bytes, algo: Any) -> None:
    key = cert.public_key()
    try:
        if isinstance(key, rsa.RSAPublicKey):
            key.verify(signature, data, padding.PKCS1v15(), algo())
        elif isinstance(key, ec.EllipticCurvePublicKey):
            key.verify(signature, data, ec.ECDSA(algo()))
        else:
            raise BadTimestamp("unsupported signature type")
    except InvalidSignature as exc:
        raise BadTimestamp("the signature is not valid") from exc


def trust_anchors() -> list[x509.Certificate]:
    path = os.environ.get("AGORA_SEAL_TSA_CA_FILE", "").strip()
    if not path:
        return []
    with open(path, "rb") as fh:
        return x509.load_pem_x509_certificates(fh.read())


def _chains_to(cert: x509.Certificate, pool: list[x509.Certificate], anchors: list[x509.Certificate], at: datetime) -> bool:
    cur = cert
    for _ in range(6):
        if any(cur == a for a in anchors):
            return True
        parent = None
        for c in [*anchors, *pool]:
            if c == cur or c.subject != cur.issuer or not c.not_valid_before_utc <= at <= c.not_valid_after_utc:
                continue
            try:
                if not c.extensions.get_extension_for_class(x509.BasicConstraints).value.ca:
                    continue
                cur.verify_directly_issued_by(c)
            except (InvalidSignature, ValueError, TypeError, x509.ExtensionNotFound):
                continue
            parent = c
            break
        if parent is None:
            return False
        cur = parent
    return False


def verify_response(tsr: bytes, sha256_hex: str, nonce: int | None, now: datetime | None = None) -> dict[str, Any]:
    """Facts about a valid answer; BadTimestamp for anything else."""
    try:
        return _verify(tsr, sha256_hex, nonce, now or datetime.now(UTC))
    except BadTimestamp:
        raise
    except (DerError, ValueError, IndexError, TypeError, OverflowError) as exc:
        raise BadTimestamp("unreadable answer") from exc


def _verify(tsr: bytes, sha256_hex: str, nonce: int | None, now: datetime) -> dict[str, Any]:
    outer, end = read(tsr)
    if end != len(tsr):
        raise BadTimestamp("unexpected bytes after the answer")
    top = outer.children()
    if top[0].children()[0].integer() not in (0, 1) or len(top) < 2:
        raise BadTimestamp("the authority refused the request")
    ctype, wrapped = top[1].children()
    if ctype.oid() != SIGNED_DATA:
        raise BadTimestamp("not signed data")
    signed = read(wrapped.value)[0].children()
    econtent = signed[2].children()
    if econtent[0].oid() != TST_INFO:
        raise BadTimestamp("not a timestamp token")
    content = read(econtent[1].value)[0].value
    tst = _tst(content)
    if tst["hash_oid"] != "2.16.840.1.101.3.4.2.1" or tst["digest"].hex() != sha256_hex:
        raise BadTimestamp("the timestamp is for another file")
    if nonce is not None and tst["nonce"] != nonce:
        raise BadTimestamp("the timestamp answers another request")
    if tst["time"] > now + CLOCK_SKEW:
        raise BadTimestamp("the timestamp is in the future")
    certs = [x509.load_der_x509_certificate(c.raw) for n in signed[3:-1] if n.tag == 0xA0 for c in n.children() if c.tag == 0x30]
    infos = signed[-1].children()
    if len(infos) != 1:
        raise BadTimestamp("expected one signature")
    cert, parts = _signer(infos[0], certs)
    algo = HASHES.get(parts[2].children()[0].oid())
    if algo is None or parts[3].tag != 0xA0:
        raise BadTimestamp("unsupported signature form")
    attrs = {a.children()[0].oid(): a.children()[1].children()[0] for a in parts[3].children()}
    digest = hashlib.new(algo().name, content).digest()
    if ATTR_DIGEST not in attrs or attrs[ATTR_DIGEST].value != digest or ATTR_CONTENT_TYPE not in attrs \
            or attrs[ATTR_CONTENT_TYPE].oid() != TST_INFO:
        raise BadTimestamp("the signature covers something else")
    _check_signature(cert, parts[5].value, tlv(0x31, parts[3].value), algo)
    try:
        eku = cert.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
    except x509.ExtensionNotFound:
        eku = []  # type: ignore[assignment]
    if x509.ExtendedKeyUsageOID.TIME_STAMPING not in list(eku):
        raise BadTimestamp("the certificate is not for timestamping")
    if not cert.not_valid_before_utc <= tst["time"] <= cert.not_valid_after_utc:
        raise BadTimestamp("the certificate was not valid at that time")
    anchors = trust_anchors()
    return {"time": tst["time"].isoformat(), "authority": cert.subject.rfc4514_string()[:300], "serial": str(tst["serial"]),
            "policy": tst["policy"], "certificate_sha256": cert.fingerprint(hashes.SHA256()).hex(),
            "trusted": bool(anchors) and _chains_to(cert, certs, anchors, tst["time"])}


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()
