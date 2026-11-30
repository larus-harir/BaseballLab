"""Personal Render entry point with signed, browser-owned manager saves."""
import base64
from dataclasses import dataclass
import hashlib
import hmac
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
from types import SimpleNamespace
import zlib

from baseball_lab.data.lineage import write_json
from baseball_lab.experiments.manager.store import FORMAT, ManagerStore

from .server import make_handler

MAX_STATE = 8 * 1024 * 1024
MAX_BACKUP = 4 * MAX_STATE // 3 + 4096
_ID = re.compile(r'[a-f0-9]{24}')


@dataclass(frozen=True)
class RenderAccess:
    host: str
    origin: str
    credentials: bytes
    script: str

    def authenticated(self, header):
        try:
            scheme, token = header.split(' ', 1)
            if scheme.lower() != 'basic' or len(token) > 512:
                return False
            offered = base64.b64decode(token, validate=True)
        except ValueError:
            return False
        return hmac.compare_digest(hashlib.sha256(offered).digest(), self.credentials)


class BrowserBackedStore(ManagerStore):
    """Keep Render's working files replaceable and sign a copy in each game response."""

    def __init__(self, root, secret):
        super().__init__(root)
        self.secret = secret

    def _tag(self, payload):
        return hmac.new(self.secret, b'baseball-manager-save-v1:' + payload, 'sha256').hexdigest()

    def _view(self, state):
        view = super()._view(state)
        raw = json.dumps(state, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()
        if len(raw) > MAX_STATE:
            raise ValueError('이 시즌은 모바일 백업 크기 한도를 넘었습니다.')
        payload = base64.b64encode(zlib.compress(raw)).decode('ascii')
        view['browser_save'] = {'id': state['id'], 'revision': state['revision'],
                                'payload': payload, 'tag': self._tag(payload.encode('ascii'))}
        return view

    def revisions(self):
        with self.lock:
            result = {}
            if self.directory.is_symlink():
                return result
            for path in self.directory.glob('*.json'):
                if _ID.fullmatch(path.stem):
                    try:
                        if path.is_symlink():
                            continue
                        state = json.loads(path.read_bytes())
                        result[path.stem] = state['revision']
                    except (OSError, ValueError, KeyError, TypeError):
                        continue
            return result

    def restore(self, backup):
        if not isinstance(backup, dict) or type(backup.get('revision')) is not int:
            raise ValueError('백업 형식을 확인해 주세요.')
        token, tag = backup.get('payload'), backup.get('tag')
        if (not isinstance(token, str) or len(token) > MAX_BACKUP or not token.isascii()
                or not isinstance(tag, str) or not re.fullmatch(r'[a-f0-9]{64}', tag)
                or not hmac.compare_digest(self._tag(token.encode('ascii')), tag)):
            raise ValueError('이 서비스에서 만든 백업인지 확인해 주세요.')
        try:
            stream = zlib.decompressobj()
            data = stream.decompress(base64.b64decode(token, validate=True), MAX_STATE + 1)
            if len(data) > MAX_STATE or not stream.eof or stream.unused_data:
                raise ValueError()
            state = json.loads(data)
            session, revision = state['id'], state['revision']
            if (not _ID.fullmatch(session) or type(revision) is not int or revision < 0
                    or state['schema'] != FORMAT
                    or session != backup.get('id') or revision != backup.get('revision')):
                raise ValueError()
        except (KeyError, TypeError, ValueError, zlib.error) as exc:
            raise ValueError('올바른 시즌 백업이 아닙니다.') from exc

        with self.lock:
            path = self._file(session)
            if path.is_file():
                saved = json.loads(path.read_bytes())
                if saved['revision'] >= revision:
                    return {'id': session, 'revision': saved['revision']}
            write_json(path, state, compact=True)
        return {'id': session, 'revision': revision}


def application(root, *, host, origin, password, secret):
    script = Path(__file__).with_name('manager-vault.js').read_text(encoding='utf-8')
    credentials = hashlib.sha256(('baseball:' + password).encode('ascii')).digest()
    access = RenderAccess(host, origin, credentials, script)
    app = SimpleNamespace(token=secrets.token_urlsafe(32), manager=BrowserBackedStore(root, secret))
    return make_handler(app, render_access=access)


def main():
    host = os.environ.get('RENDER_EXTERNAL_HOSTNAME', '')
    password = os.environ.get('BASEBALL_LAB_PASSWORD', '')
    secret = os.environ.get('BASEBALL_LAB_SAVE_KEY', '')
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]*\.onrender\.com', host):
        raise SystemExit('Render 외부 호스트를 확인하세요.')
    if not re.fullmatch(r'[!-~]{16,128}', password):
        raise SystemExit('BASEBALL_LAB_PASSWORD에 공백 없는 영문·숫자·기호 16~128자를 설정하세요.')
    if len(secret) < 32:
        raise SystemExit('BASEBALL_LAB_SAVE_KEY가 필요합니다.')
    port = int(os.environ.get('PORT', '10000'))
    handler = application(Path.cwd(), host=host, origin='https://' + host,
                          password=password, secret=secret.encode())
    with ThreadingHTTPServer(('0.0.0.0', port), handler) as server:
        print(f'BaseballLab 감독 모드 준비 · 포트 {port}', flush=True)
        server.serve_forever()


if __name__ == '__main__':
    main()
