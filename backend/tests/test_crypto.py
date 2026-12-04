"""Properties of secret encryption that the rest of the app relies on."""

import pytest
from cryptography.fernet import Fernet, InvalidToken

from app.core.crypto import decrypt_secret, encrypt_secret


def test_round_trip():
    assert decrypt_secret(encrypt_secret("s3cr3t-p@ss")) == "s3cr3t-p@ss"


def test_ciphertext_does_not_contain_the_password():
    token = encrypt_secret("s3cr3t-p@ss")
    assert isinstance(token, str)
    assert "s3cr3t" not in token


def test_same_password_encrypts_differently_each_time():
    # Random IV: an attacker can't even tell that two connections share a password.
    assert encrypt_secret("same") != encrypt_secret("same")


def test_tampering_is_detected():
    token = encrypt_secret("s3cr3t-p@ss")
    tampered = token[:20] + ("A" if token[20] != "A" else "B") + token[21:]
    with pytest.raises(InvalidToken):
        decrypt_secret(tampered)


def test_a_different_key_cannot_decrypt():
    stranger = Fernet(Fernet.generate_key())
    with pytest.raises(InvalidToken):
        decrypt_secret(stranger.encrypt(b"s3cr3t-p@ss").decode())
