# Rigsby core (`core/`, package `rigsby_core`)

What the server and the laptop client both speak: the sealed command protocol and crypto (shared with the Android app), the connect handshake, the sealed RPC channel, the typed phone API, and the plain data models. Neither side imports the other; both import this.

- **Dependencies:** `cryptography`, `pillow`
- **Tests:** `cd core && uv run pytest`

## Layout

```
core/rigsby_core/
├── crypto.py       # PBKDF2, AES-GCM, connect proofs (test vectors shared with Android)
├── connection.py   # the sealed command protocol + the Connection interface + errors
├── handshake.py    # mutual authentication when a device connects
├── channel.py      # sealed two-way RPC between laptop and server
├── phone.py        # typed API, one method per phone command
├── apps.py         # AppCatalog: find installed apps by name
├── config.py       # config and run-log directories
└── models/         # action, observation, task, decision
```

---

## `rigsby_core/config.py`
Local paths.
- `config_dir()`: `$RIGSBY_HOME/config`, or `$XDG_CONFIG_HOME/rigsby` (default `~/.config/rigsby`).
- `runs_dir()`: `$RIGSBY_HOME/runs`, or `$XDG_DATA_HOME/rigsby/runs` (default `~/.local/share/rigsby/runs`).
- On the server: `server/devices.json`, connector setups, `memory.md`, run logs. On a laptop: `server.json`, overlay and trigger settings. Set `RIGSBY_HOME` to run a test server and client side by side.


## `rigsby_core/channel.py`
A sealed two-way RPC over a WebSocket: each frame is AES-GCM under the laptop's key with AAD binding the connection's challenge, the direction (`up`/`down`) and a sequence number, so frames can't be read, forged, replayed, reordered or reflected even by a TLS-terminating proxy. Messages: `req`/`res` (either side; incoming requests run on their own thread) and `ev`. `request(..., timeout, cancel)` raises `RemoteError`, `ChannelClosed`, `TimeoutError` or `Cancelled`.

## `rigsby_core/handshake.py`
`server_side` / `device_side`: challenge → hello (HMAC proof with role and challenge) → welcome (the server's proof). Refused connections close with 4003.


## `rigsby_core/`

### `crypto.py`
Wire crypto that must match `RigsbyCrypto.kt` byte for byte.
- `PROTOCOL="rigsby-v1"`, PBKDF2-HMAC-SHA256 with 200,000 iterations, salt `rigsby-pairing-v1`, 12-byte nonce.
- 12-character code in Crockford base32. `normalize_code()` maps O→0 and I/L→1 and strips separators.
- `derive_key()`, `key_id()` (the first 4 bytes of SHA-256, as hex), `new_nonce()`, `seal()`/`open_()` (AES-GCM).
- AAD builders: `request_aad(method, path, ts)`, `response_aad(nonce)`, `binary_response_aad(nonce)`, `channel_aad(direction, challenge, seq)`.
- Connecting: `hello_proof` / `welcome_proof` (HMAC-SHA256 over role and challenge), `proofs_equal`, and the older pairing-code helpers (`generate_code()`, `derive_key()`), kept for devices paired before email sign-in.

### `enroll.py`
Signing a device in with an emailed code: the `/ws/enroll` messages, fresh P-256 key pairs, `derive_key` (HKDF over the ECDH secret, salted with the code, bound to the email and both public keys), the `confirm` proofs, input checks, and `device_side()` (used by `rigsby connect`). Vectors shared with the Android tests in `test_enroll.py`.

### `connection.py`
The sealed command protocol, independent of transport.
- Errors: `OperatorError` (transport), with subclasses `OperatorUnreachable` and `OperatorAuthError`, and `CommandError(code, message)` (the phone reported a failure).
- `Connection` protocol: `call(path, payload, binary, retries, timeout)`, `health()`, `close()`. Only read-only calls pass `retries > 0`.
- `seal_command(key, path, payload)` seals `{request_id, …}` into `{v, ts, nonce, ct}`; `open_json_reply` and `open_binary_reply` (`nonce || AES-GCM(u32 meta_len || meta || bytes)`) check the request id and raise the errors above.

### `phone.py`
`Phone(connection)` is a typed wrapper with one method per phone command, over `PhoneLink` on the server or `RemotePhoneConnection` on a laptop.
- Reads (retried twice): `health`, `device_info` (`/device/info`), `screenshot` (`/screen/capture`, binary), `ui_tree` (`/ui/tree`), `lock_state` (`/device/lock_state`), `list_apps` (`/app/list`).
- Actions (never retried): `tap`, `swipe`, `back`, `home`, `type_text`, `unlock(target)` (`/device/unlock`), `launch_app`.


### `apps.py`
`AppCatalog`: resolves app names to packages from the phone's launcher list (fetched lazily). Used by the agent's `find_app` and by `rigsby apps`.

## `rigsby_core/models/`

### `action.py`
- `ACTION_FIELDS` maps each action type to its required and optional fields: `tap`, `long_press`, `tap_element`, `swipe`, `scroll`, `type_text`, `back`, `home`, `launch_app`, `find_app`, `wait`, `ask_user`, `wait_for_user`, `done`, `fail`.
- `TERMINAL_ACTIONS` and `PHONE_ACTIONS` sets.
- `Action(type, params)` with `__getitem__`, `get` and `describe()` (a readable summary).
- `parse_action()` validates input: it drops unknown fields, coerces non-negative ints, limits `duration_ms` to 1–10000, checks the scroll direction, limits `wait` to (0, 30] s with a default of 1.5, and rejects empty strings. Failures raise `ActionValidationError`.

### `observation.py`
- `MAX_LONG_EDGE=1568` and `MAX_PIXELS=1.15M` keep model images exact (no rescaling by Claude).
- `DeviceInfo.from_json`, `Screenshot`.
- `UiElement`: bounds and flags, with `center`, `label` (text / desc / hint), `contains` and `area`.
- `UiTree`: `get(index)`, `element_at(x,y)` (the smallest hit, preferring labelled elements) and `focused_input()`.
- `Observation` holds device size, image size, tree and errors, with `scale`, `to_device()` (clamped) and `to_image()`.
- `fit_dimensions()` and `resize_for_model()` (Pillow, LANCZOS, PNG).

### `task.py`
- `TaskStatus`: `running`, `completed`, `failed`, `cancelled`, `step_limit_reached`.
- `StepResult(ok, message)`, `Step` (index, summary, progress, action, sensitive, result, foreground package, time) and `Task` (objective, steps, notes, summary, timestamps) with `finish()` and `to_json()`.

---


### `decision.py`
`Decision` (screen summary, progress, action, sensitivity, whether to look at the screen next) and its JSON form. The server's planner parses Claude's output into it; laptops get it in `ui.decision` events to show each step.

## `tests/`

| File | Covers |
|---|---|
| `test_connection.py` | The sealed command protocol: path binding, JSON and binary round trips, command errors, wrong key, replies to another request, plain pre-auth errors. |
| `test_crypto.py` | Shared test vectors with the Android tests (including the connect proofs), code normalisation and generation, AAD binding, bad codes. |
| `test_enroll.py` | Email sign-in: vectors shared with Android, the key depends on the code, the email and both public keys, code and email checks. |
