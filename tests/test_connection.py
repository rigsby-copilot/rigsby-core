"""The operator command protocol (seal a command, open the phone's reply), independent of transport."""

import json
import struct
import time

import pytest

from rigsby_core import crypto
from rigsby_core.connection import (CommandError, OperatorAuthError, OperatorError, open_binary_reply, open_json_reply, seal_command)

KEY = crypto.derive_key("7K2M-9QXR-4HTB")


def phone_opens(command, path, key=KEY):
    env = command.envelope
    return json.loads(crypto.open_(key, crypto.unb64(env["nonce"]), crypto.unb64(env["ct"]),
                                   crypto.request_aad("POST", path, env["ts"])))


def json_reply(command, response, key=KEY, request_id=None):
    nonce = crypto.new_nonce()
    body = {"request_id": request_id or command.request_id, **response}
    ct = crypto.seal(key, nonce, json.dumps(body).encode(), crypto.response_aad(command.nonce_b64))
    return {"id": command.request_id, "v": 1, "nonce": crypto.b64(nonce), "ct": crypto.b64(ct)}


def test_command_is_sealed_for_its_endpoint():
    command = seal_command(KEY, "/input/tap", {"x": 5, "y": 6})
    body = phone_opens(command, "/input/tap")
    assert body == {"request_id": command.request_id, "x": 5, "y": 6}
    assert abs(command.envelope["ts"] - time.time() * 1000) < 5000
    with pytest.raises(Exception):
        phone_opens(command, "/input/swipe")  # bound to the path


def test_json_round_trip():
    command = seal_command(KEY, "/input/tap", {"x": 5, "y": 6})
    reply = json_reply(command, {"success": True, "data": {"x": 5}, "error": None})
    assert open_json_reply(KEY, command, reply, "/input/tap") == {"x": 5}


def test_binary_round_trip():
    command = seal_command(KEY, "/screen/capture", {})
    meta = json.dumps({"width": 2, "height": 3, "request_id": command.request_id}).encode()
    nonce = crypto.new_nonce()
    raw = nonce + crypto.seal(KEY, nonce, struct.pack(">I", len(meta)) + meta + b"PNGDATA",
                              crypto.binary_response_aad(command.nonce_b64))
    meta_out, data = open_binary_reply(KEY, command, raw, "/screen/capture")
    assert data == b"PNGDATA" and meta_out["width"] == 2


def test_command_error_surfaces():
    command = seal_command(KEY, "/input/tap", {"x": 1, "y": 1})
    reply = json_reply(command, {"success": False, "data": {}, "error": {"code": "invalid_coordinates", "message": "no"}})
    with pytest.raises(CommandError) as e:
        open_json_reply(KEY, command, reply, "/input/tap")
    assert e.value.code == "invalid_coordinates"


def test_wrong_key_cannot_forge_a_reply():
    command = seal_command(KEY, "/device/info", {})
    reply = json_reply(command, {"success": True, "data": {}}, key=crypto.derive_key("0000-0000-0000"))
    with pytest.raises(OperatorAuthError):
        open_json_reply(KEY, command, reply, "/device/info")


def test_reply_to_another_request_is_rejected():
    command = seal_command(KEY, "/device/info", {})
    reply = json_reply(command, {"success": True, "data": {}}, request_id="req_someone_else")
    with pytest.raises(OperatorAuthError):
        open_json_reply(KEY, command, reply, "/device/info")


def test_plain_errors_before_authentication():
    command = seal_command(KEY, "/device/info", {})
    with pytest.raises(OperatorAuthError):
        open_json_reply(KEY, command, {"id": command.request_id, "error": {"code": "replay", "message": "stale"}}, "/x")
    with pytest.raises(OperatorError):
        open_json_reply(KEY, command, {"id": command.request_id, "error": {"code": "bad_envelope", "message": "?"}}, "/x")
