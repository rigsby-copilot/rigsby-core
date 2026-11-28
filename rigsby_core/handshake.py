"""Mutual authentication when a device connects to the Rigsby server.

    server -> {"type": "challenge", "challenge": <b64, 32 random bytes>}
    device -> {"type": "hello", "role": "phone"|"laptop", "key_id": "...", "proof": HMAC(key, HELLO…), "version": "..."}
    server -> {"type": "welcome", "proof": HMAC(key, WELCOME…)}           or closes with 4003

Both proofs bind the role and this connection's challenge (crypto.hello_proof / welcome_proof), so
a recorded handshake is useless on another connection. Nothing else is sent before this succeeds.
The phone implements the device side in Kotlin (server/ServerLink.kt).
"""

from __future__ import annotations

import json
import os
from typing import Any, Callable

from rigsby_core import crypto

HANDSHAKE_TIMEOUT = 10.0
CLOSE_UNAUTHORIZED = 4003
CLOSE_REPLACED = 4001


class HandshakeError(Exception):
    pass


def _recv_json(ws, timeout: float) -> dict[str, Any]:
    try:
        frame = ws.recv(timeout=timeout)
        message = json.loads(frame)
    except TimeoutError as e:
        raise HandshakeError("no handshake message in time") from e
    except (ValueError, TypeError) as e:
        raise HandshakeError("malformed handshake message") from e
    except Exception as e:  # noqa: BLE001 - connection closed
        raise HandshakeError(f"connection closed during the handshake ({e})") from e
    if not isinstance(message, dict):
        raise HandshakeError("malformed handshake message")
    return message


def server_side(ws, role: str, key_for: Callable[[str], bytes | None]) -> tuple[bytes, dict[str, Any], str]:
    """Runs the server's side. Returns (key, hello, challenge). Raises HandshakeError."""
    challenge = crypto.b64(os.urandom(32))
    ws.send(json.dumps({"type": "challenge", "challenge": challenge}))
    hello = _recv_json(ws, HANDSHAKE_TIMEOUT)
    if hello.get("type") != "hello" or hello.get("role") != role:
        raise HandshakeError(f"expected a {role} hello")
    key = key_for(str(hello.get("key_id", "")))
    if key is None:
        raise HandshakeError(f"no paired {role} with that key id")
    if not crypto.proofs_equal(str(hello.get("proof", "")), crypto.hello_proof(key, role, challenge)):
        raise HandshakeError("wrong proof (is the device paired with this server?)")
    ws.send(json.dumps({"type": "welcome", "proof": crypto.welcome_proof(key, role, challenge)}))
    return key, hello, challenge


def device_side(ws, role: str, key: bytes, version: str = "") -> str:
    """Runs a device's side (used by the laptop client). Returns the challenge. Raises HandshakeError."""
    challenge_msg = _recv_json(ws, HANDSHAKE_TIMEOUT)
    challenge = str(challenge_msg.get("challenge", ""))
    if challenge_msg.get("type") != "challenge" or not challenge:
        raise HandshakeError("the server did not send a challenge")
    ws.send(json.dumps({"type": "hello", "role": role, "key_id": crypto.key_id(key),
                        "proof": crypto.hello_proof(key, role, challenge), "version": version}))
    welcome = _recv_json(ws, HANDSHAKE_TIMEOUT)
    if welcome.get("type") != "welcome" or not crypto.proofs_equal(
            str(welcome.get("proof", "")), crypto.welcome_proof(key, role, challenge)):
        raise HandshakeError("the server could not prove it holds the pairing key (wrong server, or re-pair)")
    return challenge
