from internal.domain.actor import Actor
from internal.domain.errors import ErrNotFound, ErrUnauthorized
from internal.repository.contracts import UserRepository
from internal.security.passwords import Passwords
from internal.security.tokens import Tokens
from internal.service.user_service import UserService


class AuthService:
    def __init__(self, users: UserRepository, user_service: UserService,
                 passwords: Passwords, tokens: Tokens) -> None:
        self._users, self._user_service = users, user_service
        self._passwords, self._tokens = passwords, tokens

    def register(self, email: str, password: str, display_name: str):
        return self._user_service.create(email, password, display_name)

    def login(self, email: str, password: str) -> dict:
        try:
            user = self._users.get_by_email(email.strip().lower())
        except ErrNotFound:
            self._passwords.dummy_verify(password)
            raise ErrUnauthorized('Invalid email or password.') from None
        if not self._passwords.verify(user.password_hash, password):
            raise ErrUnauthorized('Invalid email or password.')
        if self._passwords.needs_rehash(user.password_hash):
            self._users.update_password_hash(user.id, user.password_hash, self._passwords.hash(password))
        return {'accessToken': self._tokens.issue(Actor(user.id, user.role)),
                'tokenType': 'Bearer', 'expiresIn': self._tokens.ttl}

    def authenticate(self, token: str) -> Actor:
        actor = self._tokens.verify(token)
        try:
            user = self._users.get_by_id(actor.id)
        except ErrNotFound:
            raise ErrUnauthorized('Invalid or expired access token.') from None
        if user.role != actor.role:
            raise ErrUnauthorized('Role changed. Please log in again.')
        return actor
