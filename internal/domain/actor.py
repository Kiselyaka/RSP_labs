from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from internal.domain.errors import ErrForbidden


@dataclass(frozen=True)
class Actor:
    id: UUID
    role: Literal['user', 'admin']

    def require_admin(self) -> None:
        if self.role != 'admin':
            raise ErrForbidden('Administrator role is required.')

    def require_owner(self, owner_id: UUID) -> None:
        if self.role != 'admin' and self.id != owner_id:
            raise ErrForbidden('This resource belongs to another user.')
