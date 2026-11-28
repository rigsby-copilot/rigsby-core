"""Signing a device in with an emailed code (replaces pairing codes).

    WS /ws/enroll
    device -> {"type": "start", "role": "laptop"|"phone", "email", "name", "device_pub", "version"}
    server -> {"type": "code_sent", "server_pub", "expires_in"}        (a 6-digit code is emailed)
    device -> {"type": "verify", "confirm": HMAC(K, "device")}          (as often as the user retries)
    server -> {"type": "enrolled", "confirm": HMAC(K, "server"), "key_id"}
           or {"type": "error", "code", "message", "attempts_left"?}

Both sides make a fresh P-256 key pair; the device key K is derived from their ECDH secret *and* the
emailed code (`derive_key`), so K never crosses the wire, the code never crosses the wire (only proofs
of it do), and someone who reads the traffic still cannot compute K without the code. The server only
answers `code_sent` for an allow-listed email, but says the same thing for any other email so it does
not reveal which emails are allowed (no mail is sent then).

All of this runs inside TLS (wss://). The phone implements the device side in Kotlin
(server/Enrollment.kt) against the vectors in core/tests/test_enroll.py.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
from typing import Any, Callable

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from . import crypto

CODE_DIGITS = 6
CODE_TTL_S = 600
MAX_ATTEMPTS = 5
LABEL = "rigsby-v1 enroll"
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class EnrollError(Exception):
    def __init__(self, code: str, message: str, attempts_left: int | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.attempts_left = attempts_left


def normalize_email(email: str) -> str:
    email = email.strip().lower()
    if len(email) > 254 or not EMAIL_RE.match(email):
        raise EnrollError("invalid", "That doesn't look like an email address.")
    return email


def normalize_code(code: str) -> str:
    digits = re.sub(r"\D", "", code)
    if len(digits) != CODE_DIGITS:
        raise EnrollError("invalid", f"The code has {CODE_DIGITS} digits.")
    return digits


def new_code() -> str:
    return f"{secrets.randbelow(10 ** CODE_DIGITS):0{CODE_DIGITS}d}"


def new_keypair() -> tuple[ec.EllipticCurvePrivateKey, bytes]:
    private = ec.generate_private_key(ec.SECP256R1())
    return private, public_bytes(private)


def public_bytes(private: ec.EllipticCurvePrivateKey) -> bytes:
    """Uncompressed SEC1 point (65 bytes), the format Android's KeyFactory produces too."""
    return private.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def derive_key(private: ec.EllipticCurvePrivateKey, peer_pub: bytes, *, email: str, code: str,
               device_pub: bytes, server_pub: bytes) -> bytes:
    """K = HKDF-SHA256(ECDH(private, peer_pub), salt = SHA256(label|code), info = label|email|device_pub|server_pub)."""
    try:
        peer = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), peer_pub)
    except ValueError as e:
        raise EnrollError("invalid", "malformed public key") from e
    shared = private.exchange(ec.ECDH(), peer)
    salt = hashlib.sha256(f"{LABEL}\ncode\n{normalize_code(code)}".encode()).digest()
    info = "\n".join([LABEL, "key", normalize_email(email), crypto.b64(device_pub), crypto.b64(server_pub)]).encode()
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=info).derive(shared)


def confirm(key: bytes, side: str) -> str:
    """The proof each side sends that it derived the same K ("device" first, then "server")."""
    return crypto.b64(hmac.new(key, f"{LABEL}\nconfirm\n{side}".encode(), hashlib.sha256).digest())


def device_side(ws, *, role: str, email: str, name: str, version: str,
                ask_code: Callable[[str | None], str]) -> bytes:
    """Runs the device's side on an open /ws/enroll connection; returns K. `ask_code(error)` prompts the
    user for the emailed code (error is None the first time, else why the last one failed)."""
    email = normalize_email(email)
    private, device_pub = new_keypair()
    ws.send(json.dumps({"type": "start", "role": role, "email": email, "name": name,
                        "device_pub": crypto.b64(device_pub), "version": version}))
    reply = _recv(ws)
    server_pub = crypto.unb64(str(reply["server_pub"]))
    error = None
    while True:
        code = ask_code(error)
        try:
            key = derive_key(private, server_pub, email=email, code=code, device_pub=device_pub, server_pub=server_pub)
        except EnrollError as e:
            error = e.message
            continue
        ws.send(json.dumps({"type": "verify", "confirm": confirm(key, "device")}))
        try:
            reply = _recv(ws)
        except EnrollError as e:
            if e.code == "wrong_code":
                error = e.message
                continue
            raise
        if not crypto.proofs_equal(str(reply.get("confirm", "")), confirm(key, "server")):
            raise EnrollError("server_proof", "The server could not prove it derived the same key.")
        return key


def _recv(ws) -> dict[str, Any]:
    try:
        message = json.loads(ws.recv(timeout=CODE_TTL_S + 60))
    except TimeoutError as e:
        raise EnrollError("timeout", "The server stopped answering.") from e
    except (ValueError, TypeError) as e:
        raise EnrollError("protocol", "Malformed reply from the server.") from e
    except Exception as e:  # noqa: BLE001 - closed
        raise EnrollError("closed", f"The server closed the connection ({e}).") from e
    if message.get("type") == "error":
        raise EnrollError(str(message.get("code", "error")), str(message.get("message", "Sign-in failed.")),
                          message.get("attempts_left"))
    return message
