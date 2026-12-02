"""Encryption helpers for SSH credentials stored at rest.

A Fernet key is generated on first run and saved to instance/secret.key
(0600 permissions where the OS supports it). That file is what makes the
encrypted passwords/keys in the database readable -- back it up together
with the database, and keep it out of version control.
"""
import os

from cryptography.fernet import Fernet

_fernet = None


def init_crypto(key_path: str):
    global _fernet
    os.makedirs(os.path.dirname(key_path), exist_ok=True)
    if not os.path.exists(key_path):
        key = Fernet.generate_key()
        with open(key_path, "wb") as f:
            f.write(key)
        try:
            os.chmod(key_path, 0o600)
        except OSError:
            pass  # not supported on all filesystems (e.g. some Windows setups)
    with open(key_path, "rb") as f:
        key = f.read()
    _fernet = Fernet(key)
    return _fernet


def encrypt(value: str) -> str:
    if value is None:
        return None
    if _fernet is None:
        raise RuntimeError("Crypto not initialized -- call init_crypto() first")
    return _fernet.encrypt(value.encode("utf-8")).decode("utf-8")


def decrypt(token: str) -> str:
    if token is None:
        return None
    if _fernet is None:
        raise RuntimeError("Crypto not initialized -- call init_crypto() first")
    return _fernet.decrypt(token.encode("utf-8")).decode("utf-8")
