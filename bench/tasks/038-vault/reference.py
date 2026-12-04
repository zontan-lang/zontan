import hashlib
import os
import sys

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

SALT_SIZE = 16
NONCE_SIZE = 12
ITERATIONS = 100000
AAD = b"vault v1"
MINIMUM = SALT_SIZE + NONCE_SIZE + 16


def fail(code, message):
    print(f"error: {message}", file=sys.stderr)
    sys.exit(code)


def derive(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS, 32)


def lock(password, plain):
    salt = os.urandom(SALT_SIZE)
    nonce = os.urandom(NONCE_SIZE)
    return salt + nonce + AESGCM(derive(password, salt)).encrypt(nonce, plain, AAD)


def unlock(password, locked):
    if len(locked) < MINIMUM:
        return None
    salt = locked[:SALT_SIZE]
    nonce = locked[SALT_SIZE:SALT_SIZE + NONCE_SIZE]
    try:
        return AESGCM(derive(password, salt)).decrypt(nonce, locked[SALT_SIZE + NONCE_SIZE:], AAD)
    except Exception:
        return None


def main():
    argv = sys.argv[1:]
    if len(argv) != 4 or argv[0] not in ("lock", "unlock"):
        fail(2, "usage: vault lock|unlock IN OUT PASSWORD")
    try:
        with open(argv[1], "rb") as source:
            data = source.read()
    except OSError as error:
        fail(2, f"{argv[1]}: {error.strerror}")
    if argv[0] == "lock":
        result = lock(argv[3], data)
    else:
        result = unlock(argv[3], data)
        if result is None:
            fail(1, "wrong password or damaged file")
    try:
        with open(argv[2], "wb") as target:
            target.write(result)
    except OSError as error:
        fail(2, f"{argv[2]}: {error.strerror}")


main()
