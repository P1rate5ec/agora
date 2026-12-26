"""Stand-ins for the outside world: a timestamp authority with its own CA, and an OpenTimestamps calendar."""
from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from agora.modules.seal import ots
from agora.modules.seal.der import der_int, read, tlv

OID = {"signed": "2a864886f70d010702", "tst": "2a864886f70d0109100104", "sha256": "608648016503040201",
       "ctype": "2a864886f70d010903", "digest": "2a864886f70d010904", "ecdsa": "2a8648ce3d040302", "policy": "2a0304"}


def oid(name: str) -> bytes:
    return tlv(0x06, bytes.fromhex(OID[name]))


def _cert(cn: str, key, issuer: x509.Name | None, signer, ca: bool, eku=None) -> x509.Certificate:
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    now = datetime.now(UTC)
    b = (x509.CertificateBuilder().subject_name(name).issuer_name(issuer or name).public_key(key.public_key())
         .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(days=2))
         .not_valid_after(now + timedelta(days=30)).add_extension(x509.BasicConstraints(ca=ca, path_length=None), True))
    if eku:
        b = b.add_extension(x509.ExtendedKeyUsage([eku]), True)
    return b.sign(signer, hashes.SHA256())


class FakeTSA:
    """Signs like a real authority (CMS SignedData over a TSTInfo), so `openssl ts -verify` accepts it too."""

    def __init__(self, eku=ExtendedKeyUsageOID.TIME_STAMPING) -> None:
        self.ca_key, self.key = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
        self.ca = _cert("Test CA", self.ca_key, None, self.ca_key, True)
        self.cert = _cert("Test TSA", self.key, self.ca.subject, self.ca_key, False, eku)

    def ca_pem(self) -> bytes:
        return self.ca.public_bytes(serialization.Encoding.PEM)

    def answer(self, tsq: bytes, at: datetime | None = None, digest: bytes | None = None, nonce: int | None = None,
               break_signature: bool = False) -> bytes:
        req = read(tsq)[0].children()
        imprint = req[1].raw if digest is None else tlv(0x30, tlv(0x30, oid("sha256") + b"\x05\x00") + tlv(0x04, digest))
        when = (at or datetime.now(UTC)).strftime("%Y%m%d%H%M%SZ").encode()
        info = tlv(0x30, der_int(1) + oid("policy") + imprint + der_int(77) + tlv(0x18, when)
                   + (req[2].raw if nonce is None else der_int(nonce)))
        attrs = sorted([tlv(0x30, oid("ctype") + tlv(0x31, oid("tst"))),
                        tlv(0x30, oid("digest") + tlv(0x31, tlv(0x04, hashlib.sha256(info).digest()))),
                        self._ess()])
        body = b"".join(attrs)
        sig = self.key.sign(tlv(0x31, body) + (b"x" if break_signature else b""), ec.ECDSA(hashes.SHA256()))
        alg = tlv(0x30, oid("sha256"))
        signer = tlv(0x30, der_int(1) + tlv(0x30, self.cert.issuer.public_bytes() + der_int(self.cert.serial_number)) + alg
                     + tlv(0xA0, body) + tlv(0x30, oid("ecdsa")) + tlv(0x04, sig))
        signed = tlv(0x30, der_int(3) + tlv(0x31, alg) + tlv(0x30, oid("tst") + tlv(0xA0, tlv(0x04, info)))
                     + tlv(0xA0, self.cert.public_bytes(serialization.Encoding.DER)) + tlv(0x31, signer))
        return tlv(0x30, tlv(0x30, der_int(0)) + tlv(0x30, oid("signed") + tlv(0xA0, signed)))

    def _ess(self) -> bytes:
        """signingCertificateV2 (required by openssl)."""
        cert_hash = tlv(0x04, self.cert.fingerprint(hashes.SHA256()))
        value = tlv(0x30, tlv(0x30, tlv(0x30, cert_hash)))
        return tlv(0x30, tlv(0x06, bytes.fromhex("2a864886f70d010910022f")) + tlv(0x31, value))


REFUSED = tlv(0x30, tlv(0x30, der_int(2)))


class FakeCalendar:
    """Answers POST /digest with a pending commitment and, once `mined`, GET /timestamp/<commitment> with a block."""

    def __init__(self, uri: str = "https://cal.example") -> None:
        self.uri, self.mined, self.asked = uri, False, []  # type: ignore[var-annotated]

    def digest(self, digest: bytes) -> bytes:
        self.commitment = hashlib.sha256(digest + b"salt").digest()
        inner = ots.varint(len(self.uri)) + self.uri.encode()
        return b"\xf0\x04salt\x08\x00" + ots.PENDING + ots.varint(len(inner)) + inner

    def timestamp(self, commitment_hex: str) -> bytes:
        self.asked.append(commitment_hex)
        if not self.mined or commitment_hex != self.commitment.hex():
            raise RuntimeError("404")
        height = ots.varint(840000)
        return b"\xf1\x03abc\x08\x08\x00" + ots.BITCOIN + ots.varint(len(height)) + height
