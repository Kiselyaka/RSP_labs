from datetime import datetime, timedelta, timezone
from uuid import UUID

import jwt

from internal.config.config import AuthConfig
from internal.domain.actor import Actor
from internal.domain.errors import ErrUnauthorized


class Tokens:
    def __init__(self, config: AuthConfig) -> None:
        self._secret = config.secret
        self.ttl = config.ttl

    def issue(self, actor: Actor) -> str:
        now = datetime.now(timezone.utc)
        return jwt.encode({'sub': str(actor.id), 'role': actor.role, 'iat': now,
                           'exp': now + timedelta(seconds=self.ttl)}, self._secret, algorithm='HS256')

    def verify(self, token: str) -> Actor:
        try:
            claims = jwt.decode(token, self._secret, algorithms=['HS256'],
                                options={'require': ['sub', 'role', 'iat', 'exp']})
            if claims['role'] not in ('user', 'admin'):
                raise ValueError('Invalid role')
            if not all(type(claims[key]) in (int, float) for key in ('iat', 'exp')):
                raise ValueError('Invalid timestamps')
            if claims['exp'] <= claims['iat']:
                raise ValueError('Invalid lifetime')
            return Actor(UUID(claims['sub']), claims['role'])
        except (jwt.InvalidTokenError, ValueError, TypeError, KeyError) as exc:
            raise ErrUnauthorized('Invalid or expired access token.') from exc
