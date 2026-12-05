from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
from unittest.mock import Mock
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient

from test_http import app
from internal.config.config import AuthConfig, load_auth_config
from internal.controller.auth_controller import auth_service
from internal.controller.resource_controller import user_service, survey_service
from internal.domain.actor import Actor
from internal.domain.errors import ErrAlreadyExists, ErrForbidden, ErrNotFound
from internal.domain.models import User, Survey
from internal.security.passwords import Passwords
from internal.security.tokens import Tokens
from internal.service.auth_service import AuthService
from internal.service.survey_service import SurveyService
from internal.service.survey_session import SurveySession
from internal.service.user_service import UserService

SECRET = 'unit-test-only-secret-never-used-in-runtime-123456'
PASSWORD = 'DemoPassword123'


class MemoryUsers:
    def __init__(self):
        self.rows = {}

    def create(self, email, password_hash, display_name):
        if any(u.email == email for u in self.rows.values()):
            raise ErrAlreadyExists('Email already exists.')
        user = User(id=uuid4(), email=email, password_hash=password_hash,
                    display_name=display_name, created_at=datetime.now(timezone.utc))
        self.rows[user.id] = user
        return user

    def get_by_id(self, user_id):
        if user_id not in self.rows:
            raise ErrNotFound('Missing user.')
        return self.rows[user_id]

    def get_by_email(self, email):
        for user in self.rows.values():
            if user.email == email:
                return user
        raise ErrNotFound('Missing user.')

    def list(self, limit, offset):
        return list(self.rows.values())[offset:offset + limit]

    def update_password_hash(self, user_id, previous, replacement):
        assert self.rows[user_id].password_hash == previous
        self.rows[user_id].password_hash = replacement


@pytest.fixture(scope='module')
def passwords():
    return Passwords()


@pytest.fixture
def auth_http(passwords):
    repo = MemoryUsers()
    users = UserService(repo, passwords)
    tokens = Tokens(AuthConfig(SECRET, 3600))
    auth = AuthService(repo, users, passwords, tokens)
    # Real service ownership checks, mocked storage only.
    session = SurveySession(repo, Mock(), Mock(), Mock())
    session.questions.for_survey.return_value = []

    @contextmanager
    def sessions():
        yield session

    surveys = SurveyService(sessions)
    app.dependency_overrides[auth_service] = lambda: auth
    app.dependency_overrides[user_service] = lambda: users
    app.dependency_overrides[survey_service] = lambda: surveys
    http = TestClient(app, raise_server_exceptions=False)
    try:
        yield http, repo, auth, tokens, session
    finally:
        http.close()
        app.dependency_overrides.clear()


def register(http, email='alice@example.test'):
    response = http.post('/api/v1/auth/register', json={
        'email': email, 'password': PASSWORD, 'displayName': 'Student',
    })
    assert response.status_code == 201, response.text
    return response.json()


def authorization(http, email='alice@example.test'):
    response = http.post('/api/v1/auth/login', json={'email': email, 'password': PASSWORD})
    assert response.status_code == 200, response.text
    return {'Authorization': 'Bearer ' + response.json()['accessToken']}


def test_registration_login_and_hash_are_safe(auth_http, passwords):
    http, repo, _, _, _ = auth_http
    user = register(http)
    assert user['role'] == 'user'
    assert 'password' not in str(user)
    stored = repo.get_by_email(user['email'])
    assert stored.password_hash.startswith('$argon2id$')
    assert passwords.verify(stored.password_hash, PASSWORD)
    headers = authorization(http)
    assert http.get('/api/v1/users/' + user['id'], headers=headers).status_code == 200


def test_duplicate_registration_and_role_injection(auth_http):
    http, *_ = auth_http
    register(http)
    response = http.post('/api/v1/auth/register', json={
        'email': 'alice@example.test', 'password': PASSWORD, 'displayName': 'Duplicate',
    })
    assert response.status_code == 409 and response.json()['error']['code'] == 'CONFLICT'
    response = http.post('/api/v1/auth/register', json={
        'email': 'admin@example.test', 'password': PASSWORD, 'displayName': 'Admin', 'role': 'admin',
    })
    assert response.status_code == 400


def test_login_has_same_error_for_unknown_email_and_bad_password(auth_http):
    http, *_ = auth_http
    register(http)
    results = [http.post('/api/v1/auth/login', json={'email': email, 'password': 'wrong'})
               for email in ('alice@example.test', 'missing@example.test')]
    for response in results:
        assert response.status_code == 401
        assert response.headers['www-authenticate'] == 'Bearer'
        assert response.json()['error']['message'] == 'Invalid email or password.'
        assert 'wrong' not in response.text


@pytest.mark.parametrize('path,method', [
    ('/api/v1/users', 'get'), ('/api/v1/users', 'post'),
    (f'/api/v1/users/{uuid4()}', 'get'), (f'/api/v1/users/{uuid4()}', 'put'),
    (f'/api/v1/users/{uuid4()}', 'delete'), ('/api/v1/surveys', 'post'),
    (f'/api/v1/surveys/{uuid4()}', 'get'), (f'/api/v1/surveys/{uuid4()}/publish', 'post'),
    (f'/api/v1/surveys/{uuid4()}', 'delete'),
])
def test_every_resource_requires_token(auth_http, path, method):
    http, *_ = auth_http
    response = http.request(method, path)
    assert response.status_code == 401
    assert response.json()['error']['code'] == 'UNAUTHORIZED'


@pytest.mark.parametrize('kind', ['garbage', 'expired', 'signature', 'algorithm', 'role', 'missing', 'future'])
def test_invalid_tokens_are_rejected(auth_http, kind):
    http, repo, _, _, _ = auth_http
    user = register(http)
    now = datetime.now(timezone.utc).timestamp()
    claims = {'sub': user['id'], 'role': 'user', 'iat': now - 60, 'exp': now + 60}
    secret, algorithm = SECRET, 'HS256'
    if kind == 'expired':
        claims['exp'] = now - 30
    elif kind == 'signature':
        secret += 'wrong'
    elif kind == 'algorithm':
        algorithm = 'HS384'
    elif kind == 'role':
        claims['role'] = 'superuser'
    elif kind == 'missing':
        del claims['exp']
    elif kind == 'future':
        claims.update(iat=now + 120, exp=now + 240)
    token = 'invalid' if kind == 'garbage' else jwt.encode(claims, secret, algorithm=algorithm)
    response = http.get('/api/v1/users/' + user['id'], headers={'Authorization': 'Bearer ' + token})
    assert response.status_code == 401


def test_admin_method_is_forbidden_to_user_and_allowed_to_admin(auth_http):
    http, repo, *_ = auth_http
    user = register(http)
    headers = authorization(http)
    assert http.get('/api/v1/users', headers=headers).status_code == 403
    assert http.post('/api/v1/users', headers=headers, json={
        'email': 'new@example.test', 'password': PASSWORD, 'displayName': 'New user',
    }).status_code == 403
    repo.get_by_email(user['email']).role = 'admin'
    # Existing token is no longer valid after role changes.
    assert http.get('/api/v1/users', headers=headers).status_code == 401
    admin_headers = authorization(http)
    assert http.get('/api/v1/users', headers=admin_headers).status_code == 200
    assert http.post('/api/v1/users', headers=admin_headers, json={
        'email': 'new@example.test', 'password': PASSWORD, 'displayName': 'New user',
    }).status_code == 201


def test_ownership_for_users_and_surveys_in_service(auth_http):
    http, repo, _, _, session = auth_http
    alice = register(http)
    bob = register(http, 'bob@example.test')
    headers = authorization(http, 'bob@example.test')
    owner = repo.get_by_email(alice['email'])
    survey = Survey(id=uuid4(), creator_id=owner.id, title='Private survey', description=None,
                    status='draft', published_at=None, created_at=datetime.now(timezone.utc))
    session.surveys.get_by_id.return_value = survey
    session.surveys.get_for_update.return_value = survey
    for method, path, body in [
        ('GET', '/api/v1/users/' + alice['id'], None),
        ('PUT', '/api/v1/users/' + alice['id'], {'email': alice['email'], 'displayName': 'Changed'}),
        ('DELETE', '/api/v1/users/' + alice['id'], None),
        ('GET', f'/api/v1/surveys/{survey.id}', None),
        ('POST', f'/api/v1/surveys/{survey.id}/publish', None),
        ('DELETE', f'/api/v1/surveys/{survey.id}', None),
        ('POST', '/api/v1/surveys', {'creatorId': alice['id'], 'title': 'Spoofed owner'}),
    ]:
        response = http.request(method, path, headers=headers, json=body)
        assert response.status_code == 403, response.text
    session.surveys.delete.assert_not_called()
    alice_headers = authorization(http)
    assert http.get(f'/api/v1/surveys/{survey.id}', headers=alice_headers).status_code == 200
    assert http.delete(f'/api/v1/surveys/{survey.id}', headers=alice_headers).status_code == 204
    repo.get_by_email(bob['email']).role = 'admin'
    assert http.get(f'/api/v1/surveys/{survey.id}', headers=authorization(http, bob['email'])).status_code == 200
    with pytest.raises(ErrForbidden):
        UserService(repo).get(owner.id, actor=Actor(uuid4(), 'user'))


def test_deleted_account_token_is_rejected(auth_http):
    http, repo, *_ = auth_http
    user = register(http)
    headers = authorization(http)
    repo.rows.clear()
    assert http.get('/api/v1/users/' + user['id'], headers=headers).status_code == 401


def test_legacy_scrypt_is_upgraded_on_login(auth_http, passwords):
    http, repo, *_ = auth_http
    salt = bytes.fromhex('ab' * 16)
    digest = hashlib.scrypt(PASSWORD.encode(), salt=salt, n=16384, r=8, p=1)
    user = repo.create('legacy@example.test', f'scrypt$16384$8$1${salt.hex()}${digest.hex()}', 'Legacy')
    authorization(http, user.email)
    assert user.password_hash.startswith('$argon2id$')
    assert passwords.verify(user.password_hash, PASSWORD)


def test_configuration_rejects_missing_or_short_secret(monkeypatch):
    monkeypatch.delenv('JWT_SECRET', raising=False)
    with pytest.raises(ValueError, match='JWT_SECRET'):
        load_auth_config()
    monkeypatch.setenv('JWT_SECRET', 'short')
    with pytest.raises(ValueError, match='32 bytes'):
        load_auth_config()
    monkeypatch.setenv('JWT_SECRET', SECRET)
    monkeypatch.setenv('JWT_TTL', '3600')
    assert load_auth_config().ttl == 3600
    assert SECRET not in repr(load_auth_config())


def test_survey_without_creator_uses_authenticated_user(auth_http):
    http, repo, _, _, session = auth_http
    register(http)
    owner = repo.get_by_email('alice@example.test')
    session.surveys.create.return_value = Survey(
        id=uuid4(), creator_id=owner.id, title='Owned survey', description=None,
        status='draft', published_at=None, created_at=datetime.now(timezone.utc),
    )
    response = http.post('/api/v1/surveys', headers=authorization(http), json={'title': 'Owned survey'})
    assert response.status_code == 201
    assert response.json()['creatorId'] == str(owner.id)
    session.surveys.create.assert_called_once_with(owner.id, 'Owned survey', None)
