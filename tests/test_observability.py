import json
import logging

import pytest
import yaml
from openapi_spec_validator import validate

from test_http import app, application, client
from test_auth import auth_http, passwords, register, authorization, PASSWORD
from internal.controller.request_context import RequestLogFormatter


@pytest.mark.parametrize('available,status,name', [(True, 200, 'UP'), (False, 503, 'DOWN')])
def test_health_checks_database_and_reports_readiness(client, monkeypatch, available, status, name):
    http, *_ = client
    calls = []
    def check():
        calls.append(True)
        return available
    monkeypatch.setattr(application.health_service._database, 'is_available', check)
    response = http.get('/api/v1/health')
    assert response.status_code == status
    assert response.json()['status'] == response.json()['db'] == name
    assert calls == [True]
    if not available:
        assert response.json()['error']['code'] == 'SERVICE_UNAVAILABLE'
        assert response.json()['error']['requestId'] == response.headers['x-request-id']


def test_access_log_is_structured_correlated_and_contains_no_credentials(auth_http, caplog):
    http, *_ = auth_http
    user = register(http)
    headers = authorization(http)
    with caplog.at_level(logging.INFO):
        response = http.get('/api/v1/users/' + user['id'], headers=headers)
    records = [r for r in caplog.records if r.getMessage() == 'http_request']
    assert len(records) == 1
    body = json.loads(RequestLogFormatter().format(records[0]))
    assert body['requestId'] == response.headers['x-request-id']
    assert body['method'] == 'GET' and body['status'] == 200
    assert body['path'] == '/api/v1/users/' + user['id']
    assert body['userId'] == user['id']
    assert isinstance(body['duration_ms'], (int, float)) and body['duration_ms'] >= 0
    assert PASSWORD not in str(body) and headers['Authorization'] not in str(body)
    assert 'Authorization' not in body and 'password' not in body


def test_anonymous_failure_is_logged_without_query_or_authorization(client, caplog):
    http, users, _ = client
    users.get.side_effect = RuntimeError('Test failure')
    with caplog.at_level(logging.INFO):
        response = http.get('/missing?password=DO-NOT-LOG-ME', headers={'Authorization': 'Bearer DO-NOT-LOG-ME'})
    record = next(r for r in caplog.records if r.getMessage() == 'http_request')
    body = json.loads(RequestLogFormatter().format(record))
    assert body['status'] == 404 and body['path'] == '/missing'
    assert body['userId'] is None
    assert 'DO-NOT-LOG-ME' not in json.dumps(body)
    assert body['requestId'] == response.headers['x-request-id']


def test_openapi_is_valid_and_protects_every_resource():
    validate(app.openapi())
    for path, operations in app.openapi()['paths'].items():
        for operation in operations.values():
            if path.startswith(('/api/v1/users', '/api/v1/surveys')):
                assert operation['security'] == [{'bearerAuth': []}]
                assert {'400', '401', '403', '404', '409', '500'} <= operation['responses'].keys()
