import base64
from contextlib import contextmanager
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
import re
from threading import Thread

from baseball_lab.web.render_manager import application

HOST = 'baseball-test.onrender.com'
ORIGIN = 'https://' + HOST
PASSWORD = 'MOCK_TEST_ONLY_password'
KEY = b'MOCK_TEST_ONLY_signing_key_for_local_regression'


@contextmanager
def hosted(root):
    handler = application(root, host=HOST, origin=ORIGIN, password=PASSWORD, secret=KEY)
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server:
        runner = Thread(target=server.serve_forever, daemon=True)
        runner.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            runner.join()


def call(port, path, *, data=None, origin=ORIGIN, token=None, auth=True, host=HOST):
    headers = {'Host': host}
    if auth:
        credential = base64.b64encode(('baseball:' + PASSWORD).encode()).decode()
        headers['Authorization'] = 'Basic ' + credential
    if token:
        headers['X-Lab-Token'] = token
    if data is not None:
        headers['Content-Type'] = 'application/json'
        if origin is not None:
            headers['Origin'] = origin
    conn = HTTPConnection('127.0.0.1', port, timeout=10)
    try:
        conn.request('GET' if data is None else 'POST', path,
                     body=None if data is None else json.dumps(data), headers=headers)
        response = conn.getresponse()
        body = response.read().decode()
        if response.getheader('Content-Type', '').startswith('application/json'):
            body = json.loads(body)
        return response.status, dict(response.getheaders()), body
    finally:
        conn.close()


def session_token(port):
    status, _, html = call(port, '/')
    assert status == 200 and 'managerVault' in html
    return re.search(r"const token='([^']+)'", html)[1]


def test_render_auth_uses_fixed_host_and_scope(tmp_path):
    with hosted(tmp_path) as port:
        assert call(port, '/healthz', auth=False)[0] == 200
        for path in ('/', '/manager', '/api/manager', '/api/manager/saves'):
            status, headers, _ = call(port, path, auth=False)
            assert status == 401 and headers['WWW-Authenticate'].startswith('Basic ')
        assert call(port, '/api/manager', host='wrong.onrender.com')[0] == 403
        assert call(port, '/match')[0] == call(port, '/api/storage')[0] == 404
        data = {'action': 'create_career', 'team': 'KT', 'name': 'MOCK_TEST_ONLY'}
        token = session_token(port)
        assert call(port, '/api/manager', data=data, token=token, auth=False)[0] == 401
        assert call(port, '/api/start', data=data, token=token)[0] == 404
        assert call(port, '/api/manager', data=data, token=token, origin=None)[0] == 403
        assert call(port, '/api/manager', data=data, token=token, origin='https://other.onrender.com')[0] == 403
        assert call(port, '/api/manager', data=data)[0] == 403


def test_signed_snapshots_restore_to_a_fresh_instance(tmp_path):
    with hosted(tmp_path / 'first') as port:
        token = session_token(port)
        status, _, before = call(port, '/api/manager', token=token,
                                 data={'action': 'create_career', 'team': 'KT', 'name': 'MOCK_TEST_ONLY'})
        assert status == 200
        status, _, drafted = call(port, '/api/manager', token=token,
                                  data={'action': 'quick_draft', 'id': before['id'], 'revision': before['revision']})
        assert status == 200 and len(drafted['roster']) == 17
        status, _, played = call(port, '/api/manager', token=token,
                                 data={'action': 'series', 'id': before['id'], 'revision': drafted['revision']})
        assert status == 200 and played['day'] == 2
        snapshot = played['browser_save']
    with hosted(tmp_path / 'after-redeploy') as port:
        token = session_token(port)
        assert call(port, '/api/manager/saves')[2] == {}
        assert call(port, '/api/manager/saves', data=snapshot, token=token, auth=False)[0] == 401
        assert call(port, '/api/manager/saves', data={**snapshot, 'payload': snapshot['payload'] + 'A'},
                    token=token)[0] == 400
        assert call(port, '/api/manager/saves', data={**snapshot, 'revision': snapshot['revision'] + 1},
                    token=token)[0] == 400
        assert call(port, '/api/manager/saves', data=snapshot, token=token)[0] == 200
        assert call(port, '/api/manager/saves', data=before['browser_save'], token=token)[0] == 200
        assert call(port, '/api/manager/saves')[2] == {before['id']: played['revision']}
        status, _, recovered = call(port, '/api/manager?id=' + before['id'])
        assert status == 200 and recovered['results'] == played['results']
        assert recovered['dynasty']['farm'] == played['dynasty']['farm']
        assert call(port, '/api/manager?view=career')[2]['runs'][0]['id'] == recovered['id']
