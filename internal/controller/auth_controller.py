from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from internal.controller.dto import CreateUserRequest, LoginRequest, TokenResponse, UserResponse, Error
from internal.domain.actor import Actor
from internal.domain.errors import ErrUnauthorized
from internal.service.auth_service import AuthService


def auth_service(request: Request) -> AuthService:
    return request.app.state.auth_service


bearer = HTTPBearer(auto_error=False, scheme_name='bearerAuth')


def current_actor(request: Request,
                  credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
                  service: Annotated[AuthService, Depends(auth_service)]) -> Actor:
    if credentials is None:
        raise ErrUnauthorized('Bearer access token is required.')
    actor = service.authenticate(credentials.credentials)
    request.state.actor = actor
    return actor


def admin_actor(actor: Annotated[Actor, Depends(current_actor)]) -> Actor:
    actor.require_admin()
    return actor


CurrentActor = Annotated[Actor, Depends(current_actor)]
AdminActor = Annotated[Actor, Depends(admin_actor)]
Auth = Annotated[AuthService, Depends(auth_service)]
router = APIRouter(prefix='/api/v1/auth', tags=['Authentication'], responses={
    code: {'model': Error} for code in (400, 401, 409, 500)
})


@router.post('/register', response_model=UserResponse, status_code=201)
def register(body: CreateUserRequest, response: Response, service: Auth):
    user = service.register(body.email, body.password, body.display_name)
    response.headers['Location'] = f'/api/v1/users/{user.id}'
    return UserResponse.from_domain(user)


@router.post('/login', response_model=TokenResponse)
def login(body: LoginRequest, service: Auth):
    return service.login(body.email, body.password)
