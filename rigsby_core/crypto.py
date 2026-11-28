"""Wire-level cryptography. Must stay byte-for-byte compatible with
android/.../security/RigsbyCrypto.kt (shared test vectors live in both test suites)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

PROTOCOL = "rigsby-v1"
KDF_ITERATIONS = 200_000
KDF_SALT = b"rigsby-pairing-v1"
NONCE_LEN = 12
CODE_LEN = 12
CODE_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"

_CONFUSABLE = str.maketrans({"O": "0", "I": "1", "L": "1"})


class PairingCodeError(ValueError):
    pass


def generate_code() -> str:
    """A pairing code like ABCD-EFGH-JKMN (same format as the phone's)."""
    chars = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LEN))
    return "-".join(chars[i:i + 4] for i in range(0, CODE_LEN, 4))


def normalize_code(code: str) -> str:
    return "".join(c for c in code.upper() if c.isalnum()).translate(_CONFUSABLE)


def derive_key(code: str) -> bytes:
    normalized = normalize_code(code)
    if len(normalized) != CODE_LEN or any(c not in CODE_ALPHABET for c in normalized):
        raise PairingCodeError(f"Pairing code must be {CODE_LEN} characters like ABCD-EFGH-JKMN")
    return hashlib.pbkdf2_hmac("sha256", normalized.encode(), KDF_SALT, KDF_ITERATIONS, dklen=32)


def key_id(key: bytes) -> str:
    return hashlib.sha256(key).digest()[:4].hex()


def new_nonce() -> bytes:
    return os.urandom(NONCE_LEN)


def seal(key: bytes, nonce: bytes, plaintext: bytes, aad: bytes) -> bytes:
    return AESGCM(key).encrypt(nonce, plaintext, aad)


def open_(key: bytes, nonce: bytes, ciphertext: bytes, aad: bytes) -> bytes:
    """Raises cryptography.exceptions.InvalidTag on tampering or a wrong key."""
    return AESGCM(key).decrypt(nonce, ciphertext, aad)


def request_aad(method: str, path: str, timestamp_ms: int) -> bytes:
    return f"{PROTOCOL}\nREQ\n{method}\n{path}\n{timestamp_ms}".encode()


def response_aad(request_nonce_b64: str) -> bytes:
    return f"{PROTOCOL}\nRES\n{request_nonce_b64}".encode()


def binary_response_aad(request_nonce_b64: str) -> bytes:
    return f"{PROTOCOL}\nRESBIN\n{request_nonce_b64}".encode()


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def unb64(text: str) -> bytes:
    return base64.b64decode(text)


# --- Connecting to the Rigsby server ------------------------------------------------------------
# A device (the phone or a laptop) proves it holds its pairing key by answering the server's random
# challenge with an HMAC; the server answers back the same way, so both sides are authenticated
# before anything else is sent.

def hello_proof(key: bytes, role: str, challenge_b64: str) -> str:
    return b64(hmac.new(key, f"{PROTOCOL}\nHELLO\n{role}\n{challenge_b64}".encode(), hashlib.sha256).digest())


def welcome_proof(key: bytes, role: str, challenge_b64: str) -> str:
    return b64(hmac.new(key, f"{PROTOCOL}\nWELCOME\n{role}\n{challenge_b64}".encode(), hashlib.sha256).digest())


def proofs_equal(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def channel_aad(direction: str, challenge_b64: str, seq: int) -> bytes:
    """Laptop <-> server messages: bound to the connection (challenge), direction ("up" from the
    laptop, "down" from the server) and position, so they cannot be replayed, reordered or reflected."""
    return f"{PROTOCOL}\nCHAN\n{direction}\n{challenge_b64}\n{seq}".encode()
