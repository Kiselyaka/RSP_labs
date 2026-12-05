import re
from uuid import UUID

from internal.domain.errors import ErrInvalidInput
from internal.domain.models import User
from internal.domain.actor import Actor
from internal.security.passwords import Passwords
from internal.repository.contracts import UserRepository


class UserService:
    def __init__(self, users: UserRepository, passwords: Passwords | None = None) -> None:
        self._users = users
        self._passwords = passwords or Passwords()

    @staticmethod
    def _validate(email: str, display_name: str) -> tuple[str, str]:
        email, display_name = email.strip().lower(), display_name.strip()
        if len(email) > 255 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
            raise ErrInvalidInput("Email must have a valid format and at most 255 characters.")
        if not 2 <= len(display_name) <= 100:
            raise ErrInvalidInput("Display name must contain 2 to 100 characters.")
        return email, display_name

    def create(self, email: str, password: str, display_name: str) -> User:
        email, display_name = self._validate(email, display_name)
        if not 8 <= len(password) <= 128:
            raise ErrInvalidInput("Password must contain 8 to 128 characters.")
        password_hash = self._passwords.hash(password)
        return self._users.create(email, password_hash, display_name)

    def get(self, user_id: UUID, *, actor: Actor) -> User:
        actor.require_owner(user_id)
        return self._users.get_by_id(user_id)

    def list(self, limit: int, offset: int, *, actor: Actor) -> list[User]:
        actor.require_admin()
        if not 1 <= limit <= 100 or offset < 0:
            raise ErrInvalidInput("Limit must be 1 to 100 and offset must be non-negative.")
        return self._users.list(limit, offset)

    def update(self, user_id: UUID, email: str, display_name: str, *, actor: Actor) -> User:
        actor.require_owner(user_id)
        email, display_name = self._validate(email, display_name)
        return self._users.update(user_id, email, display_name)

    def delete(self, user_id: UUID, *, actor: Actor) -> None:
        actor.require_owner(user_id)
        self._users.delete(user_id)
