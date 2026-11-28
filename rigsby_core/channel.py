"""A sealed, two-way RPC channel between a laptop and the Rigsby server, over a WebSocket.

Every frame is AES-256-GCM under the laptop's pairing key, with associated data binding it to this
connection's challenge, its direction and its sequence number (crypto.channel_aad). So even a proxy
that terminates TLS cannot read, forge, replay, reorder or reflect messages.

Messages (the plaintext of each frame):
    {"t": "req", "id": "...", "m": "run.start", "p": {...}}        a request; answered by exactly one res
    {"t": "res", "id": "...", "ok": true, "r": ...}                 success
    {"t": "res", "id": "...", "ok": false, "e": {"kind", "code", "message"}}
    {"t": "ev", "n": "ui.info", "p": {...}}                         a one-way event

Either side may send requests. Incoming requests run on their own thread, because some block for a
long time (the laptop waiting for the user to approve).
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from typing import Any, Callable

from cryptography.exceptions import InvalidTag

from rigsby_core import crypto


class ChannelClosed(Exception):
    pass


class Cancelled(Exception):
    """The caller's cancel event was set while waiting for an answer."""


class RemoteError(Exception):
    """The other side handled the request and reported a failure."""

    def __init__(self, kind: str, message: str, code: str = ""):
        super().__init__(message)
        self.kind = kind
        self.code = code
        self.message = message

    def to_json(self) -> dict[str, str]:
        return {"kind": self.kind, "code": self.code, "message": self.message}


Handler = Callable[[dict[str, Any]], Any]


class Peer:
    def __init__(self, ws, key: bytes, challenge_b64: str, *, sending: str, receiving: str,
                 handlers: dict[str, Handler] | None = None,
                 on_event: Callable[[str, dict[str, Any]], None] | None = None,
                 on_close: Callable[["Peer"], None] | None = None):
        self.ws = ws
        self.key = key
        self.challenge = challenge_b64
        self.sending = sending
        self.receiving = receiving
        self.handlers = handlers or {}
        self.on_event = on_event
        self.on_close = on_close
        self.closed = threading.Event()
        self._send_lock = threading.Lock()
        self._send_seq = 0
        self._recv_seq = 0
        self._pending: dict[str, tuple[threading.Event, list]] = {}
        self._pending_lock = threading.Lock()

    # --- sending --------------------------------------------------------------------------------

    def _send(self, message: dict[str, Any]) -> None:
        if self.closed.is_set():
            raise ChannelClosed("the connection is closed")
        with self._send_lock:
            nonce = crypto.new_nonce()
            ct = crypto.seal(self.key, nonce, json.dumps(message).encode(),
                             crypto.channel_aad(self.sending, self.challenge, self._send_seq))
            self._send_seq += 1
            try:
                self.ws.send(json.dumps({"n": crypto.b64(nonce), "c": crypto.b64(ct)}))
            except Exception as e:  # noqa: BLE001 - any send failure means the connection is gone
                self._closed()
                raise ChannelClosed(str(e)) from e

    def notify(self, name: str, params: dict[str, Any] | None = None) -> None:
        self._send({"t": "ev", "n": name, "p": params or {}})

    def request(self, method: str, params: dict[str, Any] | None = None, timeout: float | None = 60.0,
                cancel: threading.Event | None = None) -> Any:
        """Send a request and wait for its result. Raises RemoteError, ChannelClosed, TimeoutError, or
        Cancelled when `cancel` is set while waiting."""
        request_id = uuid.uuid4().hex[:12]
        done, box = threading.Event(), []
        with self._pending_lock:
            self._pending[request_id] = (done, box)
        try:
            self._send({"t": "req", "id": request_id, "m": method, "p": params or {}})
            deadline = None if timeout is None else time.monotonic() + timeout
            while not done.wait(0.25 if cancel is not None else timeout):
                if cancel is not None and cancel.is_set():
                    raise Cancelled(method)
                if deadline is not None and time.monotonic() >= deadline:
                    raise TimeoutError(f"{method} got no answer within {timeout:g}s")
        finally:
            with self._pending_lock:
                self._pending.pop(request_id, None)
        message = box[0]
        if message is None:
            raise ChannelClosed("the connection closed before an answer arrived")
        if message.get("ok"):
            return message.get("r")
        err = message.get("e") or {}
        raise RemoteError(err.get("kind", "error"), err.get("message", ""), err.get("code", ""))

    # --- receiving ------------------------------------------------------------------------------

    def start(self) -> threading.Thread:
        thread = threading.Thread(target=self.run, name=f"rigsby-channel-{self.receiving}", daemon=True)
        thread.start()
        return thread

    def run(self) -> None:
        """Read frames until the connection closes (call from a dedicated thread)."""
        try:
            while True:
                try:
                    frame = self.ws.recv()
                except Exception:  # noqa: BLE001 - closed, reset, or timed out: all end the channel
                    return
                if isinstance(frame, bytes):
                    return  # this channel carries text frames only
                try:
                    env = json.loads(frame)
                    plaintext = crypto.open_(self.key, crypto.unb64(env["n"]), crypto.unb64(env["c"]),
                                             crypto.channel_aad(self.receiving, self.challenge, self._recv_seq))
                    message = json.loads(plaintext)
                except (InvalidTag, ValueError, KeyError, TypeError):
                    return  # forged, replayed or out-of-order: drop the connection
                self._recv_seq += 1
                self._dispatch(message)
        finally:
            self._closed()
            try:
                self.ws.close()
            except Exception:  # noqa: BLE001
                pass

    def _dispatch(self, message: dict[str, Any]) -> None:
        kind = message.get("t")
        if kind == "res":
            with self._pending_lock:
                waiter = self._pending.get(message.get("id", ""))
            if waiter is not None:
                waiter[1].append(message)
                waiter[0].set()
        elif kind == "ev":
            if self.on_event is not None:
                try:
                    self.on_event(message.get("n", ""), message.get("p") or {})
                except Exception:  # noqa: BLE001 - a bad event handler must not kill the channel
                    pass
        elif kind == "req":
            threading.Thread(target=self._serve, args=(message,), daemon=True).start()

    def _serve(self, message: dict[str, Any]) -> None:
        request_id = message.get("id", "")
        handler = self.handlers.get(message.get("m", ""))
        try:
            if handler is None:
                raise RemoteError("unknown_method", f"unknown method {message.get('m')!r}")
            reply = {"t": "res", "id": request_id, "ok": True, "r": handler(message.get("p") or {})}
        except RemoteError as e:
            reply = {"t": "res", "id": request_id, "ok": False, "e": e.to_json()}
        except Exception as e:  # noqa: BLE001 - report, never crash the reader
            reply = {"t": "res", "id": request_id, "ok": False,
                     "e": {"kind": "internal", "code": type(e).__name__, "message": str(e)}}
        try:
            self._send(reply)
        except ChannelClosed:
            pass

    def _closed(self) -> None:
        if self.closed.is_set():
            return
        self.closed.set()
        with self._pending_lock:
            waiters = list(self._pending.values())
        for done, box in waiters:
            box.append(None)
            done.set()
        if self.on_close is not None:
            try:
                self.on_close(self)
            except Exception:  # noqa: BLE001
                pass

    def close(self) -> None:
        try:
            self.ws.close()
        except Exception:  # noqa: BLE001
            pass
        self._closed()
