"""Verify mobile saves with Chromium across empty servers on the same origin."""
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from baseball_lab.web.render_manager import application

KEY=b'MOCK_TEST_ONLY_local_browser_signing_key'


@contextmanager
def service(root, port=0):
    # Render supplies its HTTPS hostname in production. Emulate that origin on
    # loopback here so the browser exercises real redirects, storage and fetch.
    with ThreadingHTTPServer(('127.0.0.1',port),None) as server:
        host=f'127.0.0.1:{server.server_port}'
        origin='http://'+host
        server.RequestHandlerClass=application(root,host=host,origin=origin,secret=KEY)
        thread=Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            yield origin,server.server_port
        finally:
            server.shutdown();thread.join()


def submit(page,button):
    with page.expect_response(lambda r:r.url.endswith('/api/manager') and r.request.method=='POST') as result:
        button.click()
    assert result.value.ok,result.value.text()
    return result.value.json()


def main():
    with TemporaryDirectory(prefix='render-manager-') as directory, sync_playwright() as pw:
        root=Path(directory)
        browser=pw.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
        phone=browser.new_context(viewport={'width':350,'height':800},is_mobile=True)
        page=phone.new_page()
        with service(root/'one') as (url,port):
            page.goto(url+'/manager')
            expect(page.get_by_text('감독 기록 백업',exact=True)).to_be_visible()
            archived=submit(page,page.get_by_role('button',name='커리어 시작'))
            expect(page.get_by_role('button',name='남은 선수 빠르게 선발')).to_be_visible()
            page.goto(url+'/manager')
            state=submit(page,page.get_by_role('button',name='커리어 시작'))
            submit(page,page.get_by_role('button',name='남은 선수 빠르게 선발'))
            played=submit(page,page.locator('#advance-series'))
            page.keyboard.press('Escape')
            expect(page.get_by_role('heading',name=played['name'],exact=True)).to_be_visible()
            games=page.locator('.run-chart button')
            expect(games).to_have_count(2)
            last=played['results'][-1]
            assert int(games.last.locator('strong').inner_text())==last['scored']-last['allowed']
            games.last.click()
            expect(page.locator('#report-eyebrow')).to_contain_text('정규시즌 2경기')
            page.keyboard.press('Escape')
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            page.get_by_text('감독 기록 백업',exact=True).click()
            with page.expect_download() as download:
                page.get_by_role('button',name='백업 파일 받기').click()
            export=root/'phone.json'
            download.value.save_as(export)

        with service(root/'two',port):
            page.reload()
            expect(page.get_by_role('heading',name=played['name'],exact=True)).to_be_visible()
            restored=page.request.get(url+'/api/manager?id='+state['id']).json()
            assert restored['results']==played['results']
            assert restored['revision']==played['revision']
            expect(page.locator('#advance-series')).to_be_enabled()
            assert page.request.get(url+'/api/manager?view=career').json()['runs']==[]
            owned=page.evaluate('window.managerVault.seasonQuery()')
            archive=page.request.get(url+'/api/manager?view=career&'+owned[1:]).json()
            assert {item['id'] for item in archive['runs']}=={archived['id'],state['id']}

        with service(root/'three',port):
            second=browser.new_context(viewport={'width':350,'height':800},is_mobile=True)
            replacement=second.new_page()
            replacement.goto(url+'/manager')
            expect(replacement.locator('#resume-box')).to_be_hidden()
            replacement.get_by_text('감독 기록 백업',exact=True).click()
            replacement.locator('#cloud-save-import').set_input_files(export)
            replacement.wait_for_url('**/manager?season='+state['id'])
            expect(replacement.get_by_role('heading',name=played['name'],exact=True)).to_be_visible()
            assert replacement.request.get(url+'/api/manager?id='+state['id']).json()['day']==2
            assert replacement.request.get(url+'/api/manager?view=career').json()['runs']==[]
            owned=replacement.evaluate('window.managerVault.seasonQuery()')
            archive=replacement.request.get(url+'/api/manager?view=career&'+owned[1:]).json()
            assert {item['id'] for item in archive['runs']}=={archived['id'],state['id']}
            replacement.locator('#manager-tab-lineup').click()
            replacement.locator('[data-follow=hits]').click()
            replacement.locator('#manager-tab-overview').click()
            replacement.locator('[data-pursuit]').click()
            expect(replacement.locator('[data-follow=hits]')).to_have_attribute('aria-pressed','true')
            replacement.locator('#manager-tab-overview').click()
            submit(replacement,replacement.locator('#manage-game'))
            expect(replacement.locator('#send-arm')).to_be_visible()
            replacement.locator('.pitch-sheet input').last.focus()
            replacement.keyboard.press('Space')
            submit(replacement,replacement.locator('#send-arm'))
            expect(replacement.locator('.pitch-log')).to_be_visible()
            assert replacement.evaluate('document.documentElement.scrollWidth<=innerWidth')
            final=submit(replacement,replacement.locator('#finish-game'))
            assert final['day']==3 and final['results'][-1]['calls'][0]['manual']
            replacement.locator('[data-replay-day]').click()
            replacement.locator('#replay-skip').click()
            replacement.keyboard.press('Escape')
            replacement.reload()
            expect(replacement.locator('[data-pursuit]')).to_be_visible()
            expect(replacement.locator('.run-chart button')).to_have_count(3)
        browser.close()
    print('PASS: mobile guest access, game, IndexedDB restore after ephemeral disk loss, file export/import')


if __name__=='__main__':
    main()
