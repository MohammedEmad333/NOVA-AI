import base64
import hashlib
import os
import secrets
from pathlib import Path

from argon2 import PasswordHasher
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
dummy = hasher.hash(secrets.token_urlsafe(32))


def setting(name):
    if path := os.getenv(name + "_FILE"):
        return Path(path).read_text().strip()
    return os.environ[name]


def cipher():
    key = base64.b64decode(setting("NOVA_MASTER_KEY"), validate=True)
    if len(key) != 32:
        raise ValueError("Invalid master key length")
    return AESGCM(key)


def seal(raw, owner, provider, ident):
    nonce = os.urandom(12)
    return nonce + cipher().encrypt(nonce, raw.encode(), aad(owner, provider, ident))


def unseal(row):
    value = row.sealed
    return (
        cipher()
        .decrypt(value[:12], value[12:], aad(row.owner, row.provider, row.id))
        .decode()
    )


def aad(*parts):
    return "\0".join(parts).encode()


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()
