import hashlib
import hmac

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError


class Passwords:
    def __init__(self) -> None:
        self._hasher = PasswordHasher()
        self._dummy = self.hash('Timing-only dummy password')

    def hash(self, password: str) -> str:
        return self._hasher.hash(password)

    def verify(self, digest: str, password: str) -> bool:
        # Compatibility with accounts created in labs 7/8. Upgrade after login.
        if digest.startswith('scrypt$'):
            try:
                algorithm, n, r, p, salt, expected = digest.split('$')
                if (n, r, p) != ('16384', '8', '1') or len(salt) != 32 or len(expected) != 128:
                    return False
                actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1)
                return hmac.compare_digest(actual, bytes.fromhex(expected))
            except ValueError:
                return False
        try:
            return self._hasher.verify(digest, password)
        except (VerificationError, InvalidHashError):
            return False

    def needs_rehash(self, digest: str) -> bool:
        return digest.startswith('scrypt$') or self._hasher.check_needs_rehash(digest)

    def dummy_verify(self, password: str) -> None:
        self.verify(self._dummy, password)
