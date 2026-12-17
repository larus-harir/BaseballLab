"""Bound public jobs and keep ephemeral research separate from manager saves."""
import json
import os
from functools import lru_cache
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from http.cookies import SimpleCookie, CookieError

from .server import Workbench


class Research(Workbench):
    def check_space(self):
        if shutil.disk_usage(self.root).free < 256*1024*1024:
            raise ValueError('서버의 임시 저장 공간이 부족합니다. 잠시 후 다시 시도하세요.')

    def matchup_analyze(self, project, options):
        self.check_space()
        return super().matchup_analyze(project,options)

    def start(self, kind, options):
        self.check_space()
        if (kind!='run' or not isinstance(options,dict) or options.get('pitch_corpus') is not True
                or options.get('study')!='pitch_game' or options.get('source')!='retrosheet'
                or set(options)-{'pitch_corpus','study','source','corpus_leagues','corpus_seasons','episodes','seed'}
                or any(not isinstance(options.get(k),list) or not 1<=len(options[k])<=(3 if k=='corpus_leagues' else 2) for k in ('corpus_leagues','corpus_seasons'))
                or type(options.get('episodes')) is not int or not 20<=options['episodes']<=256):
            raise ValueError('공개 서버에서는 최대 3개 리그와 두 시즌을 골라 20~256경기씩 학습할 수 있습니다.')
        if not self.slot.acquire(False):
            raise ValueError('다른 학습이 진행 중입니다. 잠시 후 다시 실행하세요.')
        try:
            return super().start(kind,options)
        except Exception:
            self.slot.release()
            raise

    def _worker(self, job_id, command, output):
        try:
            command[2:3]=['-m','baseball_lab.web.public_worker',str(self.assets)]
            super()._worker(job_id,command,output)
        finally:
            self.slot.release()

    def inventory(self):
        return json.loads((self.assets/'inventory.json').read_text(encoding='utf-8'))


def build_assets(folder):
    folder.mkdir(parents=True, exist_ok=True)
    for args in ([], ['players']):
        subprocess.run([sys.executable, '-m', 'baseball_lab.web.public_worker',
                        str(folder), *args], check=True)
    (folder/'revision').write_text(os.environ.get('RENDER_GIT_COMMIT', 'local'))


class Sessions:
    def __init__(self):
        self.folder=tempfile.TemporaryDirectory(prefix='baseball-public-')
        self.base=Path(self.folder.name)
        self.slot=threading.BoundedSemaphore(1)
        self.lock=threading.Lock()
        self.sessions={}
        self.ready=False

    def prepare(self):
        with self.lock:
            if not self.ready:
                assets = Path('.render-assets').resolve()
                revision = assets / 'revision'
                if not (revision.is_file() and revision.read_text() == os.environ.get('RENDER_GIT_COMMIT')):
                    # Existing services may still have their original build command.
                    assets = self.base
                    build_assets(assets)
                self.assets = assets
                self.catalog=json.loads((assets/'catalog.json').read_text())
                self.catalog['profiles']=Profiles(assets)
                self.ready=True

    def select(self, handler):
        from baseball_lab.matchup.shared import public_catalog
        self.prepare()
        public_catalog.set(self.catalog)
        cookie=SimpleCookie()
        try:
            cookie.load(handler.headers.get('Cookie',''))
        except CookieError:
            pass
        key=cookie['lab'].value if 'lab' in cookie else None
        with self.lock:
            now=time.monotonic()
            for old,lab in list(self.sessions.items()):
                if now-lab.last>3600 and not lab.process and not lab._operation:
                    del self.sessions[old]
                    lab.folder.cleanup()
            if key not in self.sessions:
                if len(self.sessions)>=128:
                    raise ValueError('연구실이 가득 찼습니다. 잠시 후 다시 방문해 주세요.')
                key=secrets.token_urlsafe(32)
                folder=tempfile.TemporaryDirectory(dir=self.base)
                lab=Research(folder.name)
                lab.folder=folder
                lab.assets=self.assets
                lab.slot=self.slot
                self.sessions[key]=lab
                handler.session_cookie='lab='+key+'; Path=/; HttpOnly; SameSite=Lax'
                if handler.headers.get('Host','').endswith('.onrender.com'):
                    handler.session_cookie+='; Secure'
            lab=self.sessions[key]
            lab.last=now
            return lab


class Profiles:
    """Small index over immutable season files. Decode only requested rows."""
    def __init__(self, folder):
        self.folder=folder
        self.index=json.loads((folder/'index.json').read_text())

    def get(self, key):
        name=self.index.get(key)
        return self.season(name).get(key) if name else None

    @lru_cache(maxsize=3)
    def season(self, name):
        return json.loads((self.folder/name).read_text())

    def values(self):
        for name in dict.fromkeys(self.index.values()):
            yield from self.season(name).values()


if __name__ == '__main__':
    build_assets(Path('.render-assets'))
