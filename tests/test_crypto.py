import pytest
from cryptography.exceptions import InvalidTag

from rigsby_core import crypto

# Shared with android/app/src/test/.../RigsbyCryptoTest.kt
CODE = "7K2M-9QXR-4HTB"
KEY_HEX = "9cc49e00b6d5a9a2479daea44866dc0a0b1470a3bbe54b2b1b5428fcb7aa79cd"
KEY_ID = "2f6692f4"
CT_HEX = "1ed0d0ca54b8f3da96f351d45ec464ca0c98df53f76c18319d44519889ad439abc81d45e6e6aa3dc9ace8c0825e655a44241194dacf13e0a87"
PLAINTEXT = b'{"request_id":"req_001","x":540,"y":1200}'
NONCE = bytes(range(12))
AAD = crypto.request_aad("POST", "/input/tap", 1700000000000)


def test_key_derivation_matches_vector():
    key = crypto.derive_key(CODE)
    assert key.hex() == KEY_HEX
    assert crypto.key_id(key) == KEY_ID


def test_code_normalization():
    assert crypto.derive_key("7k2m 9qxr 4htb").hex() == KEY_HEX


def test_seal_matches_vector():
    key = bytes.fromhex(KEY_HEX)
    assert crypto.seal(key, NONCE, PLAINTEXT, AAD).hex() == CT_HEX
    assert crypto.open_(key, NONCE, bytes.fromhex(CT_HEX), AAD) == PLAINTEXT


def test_aad_binds_endpoint():
    key = bytes.fromhex(KEY_HEX)
    with pytest.raises(InvalidTag):
        crypto.open_(key, NONCE, bytes.fromhex(CT_HEX), crypto.request_aad("POST", "/input/swipe", 1700000000000))


@pytest.mark.parametrize("bad", ["", "ABC", "7K2M-9QXR-4HTU", "7K2M-9QXR-4HTB-0"])
def test_rejects_malformed_codes(bad):
    with pytest.raises(crypto.PairingCodeError):
        crypto.derive_key(bad)


# Connecting to the Rigsby server; shared with RigsbyCryptoTest.kt.
CHALLENGE = "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8="  # base64 of bytes 0..31
HELLO_PHONE = "roKmCNUPxluAK3DFB2z1zp626pwgK1y3ilZ9pyaNKFY="
WELCOME_PHONE = "6UBIvPKPalLDfErDwHARyKTiBfi77ZLjthQ3iN27VWM="


def test_connect_proofs_match_vectors():
    key = bytes.fromhex(KEY_HEX)
    assert crypto.hello_proof(key, "phone", CHALLENGE) == HELLO_PHONE
    assert crypto.welcome_proof(key, "phone", CHALLENGE) == WELCOME_PHONE
    assert crypto.hello_proof(key, "laptop", CHALLENGE) != HELLO_PHONE  # bound to the role


def test_generated_codes_derive_keys():
    code = crypto.generate_code()
    assert len(code) == 14 and code.count("-") == 2
    assert len(crypto.derive_key(code)) == 32
