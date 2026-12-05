"""Real HTTP -> controller -> service -> PostgreSQL, enabled for disposable Compose only."""
import os
from uuid import uuid4

import httpx
import pytest

pytestmark = pytest.mark.skipif(os.getenv('RUN_E2E_TESTS') != '1',
                                reason='Requires the isolated check-all Compose project.')


def test_survey_lifecycle_through_real_http():
    password = 'E2E-DemoPassword123'
    email = f'e2e-{uuid4().hex}@example.test'
    user_id = survey_id = None
    with httpx.Client(base_url=os.environ['TEST_API_BASE'], timeout=15) as http:
        try:
            registration = http.post('/auth/register', json={
                'email': email, 'password': password, 'displayName': 'E2E Student',
            })
            assert registration.status_code == 201
            user_id = registration.json()['id']
            assert 'password' not in registration.text
            login = http.post('/auth/login', json={'email': email, 'password': password})
            assert login.status_code == 200
            http.headers['Authorization'] = 'Bearer ' + login.json()['accessToken']
            created = http.post('/surveys', json={
                'title': 'E2E lifecycle', 'questions': [
                    {'text': 'Your opinion?', 'type': 'text', 'position': 1},
                ],
            })
            assert created.status_code == 201
            survey_id = created.json()['id']
            fetched = http.get('/surveys/' + survey_id)
            assert fetched.status_code == 200
            assert fetched.json()['creatorId'] == user_id
            assert fetched.json()['questionCount'] == 1
            assert fetched.json()['questions'][0]['text'] == 'Your opinion?'
            # Deleting an author with an existing survey violates a real FK.
            conflict = http.delete('/users/' + user_id)
            assert conflict.status_code == 409
            assert conflict.json()['error']['code'] == 'CONFLICT'
            assert conflict.json()['error']['requestId'] == conflict.headers['x-request-id']
            deleted = http.delete('/surveys/' + survey_id)
            assert deleted.status_code == 204 and deleted.content == b''
            assert http.get('/surveys/' + survey_id).status_code == 404
            survey_id = None
        finally:
            if survey_id is not None:
                http.delete('/surveys/' + survey_id)
            if user_id is not None and 'Authorization' in http.headers:
                assert http.delete('/users/' + user_id).status_code == 204


def test_e2e_health_and_missing_token():
    with httpx.Client(base_url=os.environ['TEST_API_BASE'], timeout=10) as http:
        health = http.get('/health')
        assert health.status_code == 200
        assert health.json()['status'] == health.json()['db'] == 'UP'
        assert http.get('/users').status_code == 401
