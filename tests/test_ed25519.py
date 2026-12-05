"""Direct tests for the pure-Python Ed25519 module.

The World-level signing tests exercise this module only through
``sign_tip_ed25519`` with well-formed keys. Here the module is
checked against the RFC 8032 test vector and its own documented
contract: ``checkvalid`` returns False, never raises, on malformed
input, and key derivation rejects wrong-length secrets.
"""

import pytest

from world import ed25519

# RFC 8032 section 7.1, TEST 1 (empty message).
SEED = bytes.fromhex("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
PUBLIC = bytes.fromhex(
    "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a"
)
SIGNATURE_EMPTY = bytes.fromhex(
    "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
    "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"
)


def test_rfc8032_test_vector_1():
    assert ed25519.publickey(SEED) == PUBLIC
    assert ed25519.signature(b"", SEED, PUBLIC) == SIGNATURE_EMPTY
    assert ed25519.checkvalid(SIGNATURE_EMPTY, b"", PUBLIC)


def test_create_keypair_is_deterministic_from_seed():
    sk, pk = ed25519.create_keypair(SEED)
    assert sk == SEED
    assert pk == PUBLIC


def test_key_functions_reject_wrong_length_secrets():
    with pytest.raises(ValueError, match="secret key must be 32 bytes"):
        ed25519.publickey(b"short")
    with pytest.raises(ValueError, match="secret key must be 32 bytes"):
        ed25519.signature(b"msg", b"short", PUBLIC)
    with pytest.raises(ValueError, match="seed must be 32 bytes"):
        ed25519.create_keypair(b"short")


def test_checkvalid_rejects_tampering():
    sig = ed25519.signature(b"hello", SEED, PUBLIC)
    assert ed25519.checkvalid(sig, b"hello", PUBLIC)
    assert not ed25519.checkvalid(sig, b"hellp", PUBLIC)
    other_pk = ed25519.publickey(b"x" * 32)
    assert not ed25519.checkvalid(sig, b"hello", other_pk)
    tampered = bytearray(sig)
    tampered[10] ^= 0xFF
    assert not ed25519.checkvalid(bytes(tampered), b"hello", PUBLIC)


def test_checkvalid_returns_false_never_raises_on_malformed_input():
    sig = ed25519.signature(b"hello", SEED, PUBLIC)
    assert not ed25519.checkvalid(sig[:63], b"hello", PUBLIC)
    assert not ed25519.checkvalid(sig, b"hello", PUBLIC[:31])
    assert not ed25519.checkvalid(b"\xff" * 64, b"hello", PUBLIC)
    assert not ed25519.checkvalid(sig, b"hello", b"\xff" * 32)
    # S component out of range (S >= group order) is rejected.
    big_s = sig[:32] + (2**255 - 1).to_bytes(32, "little")
    assert not ed25519.checkvalid(big_s, b"hello", PUBLIC)
