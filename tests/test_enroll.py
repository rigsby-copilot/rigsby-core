"""Signing in with an emailed code. The vectors are shared with the Android tests (EnrollmentTest.kt)."""
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from rigsby_core import crypto, enroll

DEVICE_SCALAR = 0x1111111111111111111111111111111111111111111111111111111111111111
SERVER_SCALAR = 0x2222222222222222222222222222222222222222222222222222222222222222
DEVICE_PUB = "BAIX5hfwtkQ5KCePlpmeaaI6TywVK99tbN9m5bgCgtTtGUp968uXcS0t2jyoWqh2Wlb0X8dYWZZS8ol8ZTBuV5Q="
SERVER_PUB = "BNZak5d8qj0bCBhS/1ennkZfFmBXcwS66tUF3TpIWJzzUBheiVNy32Ih6joTdVfkc/3bZ1XwW9UHw8Uz/OnJEoU="
KEY = "h9FIjGV0GRm00LDbUvLGYBc63iDTU4vkNAdtNqY2eDU="
CONFIRM_DEVICE = "rHuTTq/UVb4OIQS/RZdkwA5syG5NhCIkQVo3Fhu+Oas="
CONFIRM_SERVER = "5x0Lg72FjeoOuHfpx6u3YXm7o+4ur/DYJl2k4f5uIH8="


def keys():
    return (ec.derive_private_key(DEVICE_SCALAR, ec.SECP256R1()), ec.derive_private_key(SERVER_SCALAR, ec.SECP256R1()))


def test_vectors():
    device, server = keys()
    assert crypto.b64(enroll.public_bytes(device)) == DEVICE_PUB
    assert crypto.b64(enroll.public_bytes(server)) == SERVER_PUB
    dp, sp = crypto.unb64(DEVICE_PUB), crypto.unb64(SERVER_PUB)
    from_device = enroll.derive_key(device, sp, email="You@Example.com ", code="123 456", device_pub=dp, server_pub=sp)
    from_server = enroll.derive_key(server, dp, email="you@example.com", code="123456", device_pub=dp, server_pub=sp)
    assert crypto.b64(from_device) == crypto.b64(from_server) == KEY
    assert enroll.confirm(from_device, "device") == CONFIRM_DEVICE
    assert enroll.confirm(from_device, "server") == CONFIRM_SERVER


def test_the_key_depends_on_the_code_the_email_and_both_public_keys():
    device, server = keys()
    dp, sp = crypto.unb64(DEVICE_PUB), crypto.unb64(SERVER_PUB)
    base = dict(email="you@example.com", code="123456", device_pub=dp, server_pub=sp)
    key = crypto.b64(enroll.derive_key(device, sp, **base))
    for change in ({"code": "123457"}, {"email": "other@example.com"}, {"device_pub": sp}, {"server_pub": dp}):
        assert crypto.b64(enroll.derive_key(device, sp, **{**base, **change})) != key


def test_codes_and_emails_are_checked():
    assert len(enroll.new_code()) == 6 and enroll.new_code().isdigit()
    assert enroll.normalize_code(" 123-456 ") == "123456"
    with pytest.raises(enroll.EnrollError):
        enroll.normalize_code("12345")
    assert enroll.normalize_email(" You@Example.COM ") == "you@example.com"
    for bad in ("nope", "a@b", "a b@c.d", ""):
        with pytest.raises(enroll.EnrollError):
            enroll.normalize_email(bad)
