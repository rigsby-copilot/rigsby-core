"""The operator command protocol, independent of transport.

Every command to the phone is sealed with AES-256-GCM under the phone's pairing key; the associated
data binds it to the endpoint and a timestamp, and the phone rejects replays. Responses are sealed
and bound to the request that produced them. The phone dials out to the Rigsby server, which sends
these envelopes over that WebSocket (rigsby_server.phone_link); a laptop reaches the phone through
the server (rigsby_client.server_link). Both implement `Connection`.
"""

from __future__ import annotations

import json
import struct
import time
import uuid
from dataclasses import dataclass
from typing import Any, Protocol

from cryptography.exceptions import InvalidTag

from rigsby_core import crypto


class OperatorError(Exception):
    """Transport-level failure: unreachable phone, bad auth, malformed response."""


class OperatorUnreachable(OperatorError):
    pass


class OperatorAuthError(OperatorError):
    pass


class CommandError(Exception):
    """The phone received the command and reported that it failed."""

    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


class Connection(Protocol):
    def call(self, path: str, payload: dict[str, Any] | None = None, *, binary: bool = False,
             retries: int = 0, timeout: float | None = None) -> Any:
        """Send a command. Returns `data` (JSON) or `(meta, bytes)` when binary=True.
        Only pass retries > 0 for read-only commands: a retried tap could tap twice."""
        ...

    def health(self) -> dict[str, Any]: ...

    def close(self) -> None: ...


@dataclass
class SealedCommand:
    request_id: str
    nonce_b64: str
    envelope: dict[str, Any]  # {"v", "ts", "nonce", "ct"}


def seal_command(key: bytes, path: str, payload: dict[str, Any]) -> SealedCommand:
    request_id = f"req_{uuid.uuid4().hex[:12]}"
    body = json.dumps({"request_id": request_id, **payload}).encode()
    ts = int(time.time() * 1000)
    nonce = crypto.new_nonce()
    nonce_b64 = crypto.b64(nonce)
    ct = crypto.seal(key, nonce, body, crypto.request_aad("POST", path, ts))
    return SealedCommand(request_id, nonce_b64, {"v": 1, "ts": ts, "nonce": nonce_b64, "ct": crypto.b64(ct)})


def open_json_reply(key: bytes, command: SealedCommand, env: dict[str, Any], path: str) -> Any:
    """The phone's sealed JSON response -> `data`, or raises CommandError / OperatorAuthError."""
    if "error" in env and "ct" not in env:
        # Errors before authentication are plain.
        err = env.get("error") or {}
        code, message = err.get("code", "error"), err.get("message", "")
        if code in ("unauthorized", "not_paired", "replay"):
            raise OperatorAuthError(f"{code}: {message}")
        raise OperatorError(f"{code}: {message}")
    try:
        plaintext = crypto.open_(key, crypto.unb64(env["nonce"]), crypto.unb64(env["ct"]),
                                 crypto.response_aad(command.nonce_b64))
        result = json.loads(plaintext)
    except InvalidTag as e:
        raise OperatorAuthError("Response failed authentication (wrong pairing key?)") from e
    except (ValueError, KeyError) as e:
        raise OperatorError(f"Malformed response from {path}: {e}") from e
    if result.get("request_id") != command.request_id:
        raise OperatorAuthError("Response does not match the request")
    if not result.get("success"):
        err = result.get("error") or {}
        raise CommandError(err.get("code", "unknown"), err.get("message", ""))
    return result.get("data", {})


def open_binary_reply(key: bytes, command: SealedCommand, raw: bytes, path: str) -> tuple[dict[str, Any], bytes]:
    """nonce(12) || AES-GCM(u32 meta_len || meta JSON || bytes) -> (meta, bytes)."""
    try:
        plaintext = crypto.open_(key, raw[: crypto.NONCE_LEN], raw[crypto.NONCE_LEN:],
                                 crypto.binary_response_aad(command.nonce_b64))
        (meta_len,) = struct.unpack(">I", plaintext[:4])
        meta = json.loads(plaintext[4: 4 + meta_len])
    except InvalidTag as e:
        raise OperatorAuthError("Response failed authentication (wrong pairing key?)") from e
    except (ValueError, struct.error) as e:
        raise OperatorError(f"Malformed response from {path}: {e}") from e
    if meta.get("request_id") != command.request_id:
        raise OperatorAuthError("Response does not match the request")
    return meta, plaintext[4 + meta_len:]
