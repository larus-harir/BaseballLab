"""Play two current manager seasons and inspect the preserved career record."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from check_incremental_browser import local_server

DECISIONS = {'mentor':'field','position':'convert','injury':'rest','awakening':'push',
             'record':'chase','rival':'attack','training':'work','club':'invest',
             'veteran':'rebuild','slump':'patient'}


def submit(page, button):
    with page.expect_response(lambda response: response.request.method == 'POST'
                              and response.url.endswith('/api/manager')) as awaited:
        button.click()
    response = awaited.value
    assert response.ok, response.text()
    return response.json()


def open_club(page, seed, team, name):
    page.get_by_role('radio',name=team).check()
    page.locator('#club-name').fill(name)
    with patch('baseball_lab.experiments.manager.store.secrets.randbits',return_value=seed):
        submit(page,page.get_by_role('button',name='선수 선발 시작'))
    return submit(page,page.get_by_role('button',name='남은 선수 빠르게 선발'))


def play(page, seed, team, name, pick):
    state = open_club(page,seed,team,name)
    page.get_by_role('button',name='덕아웃 · 육성 선수 영입').click()
    player = state['dugout']['choices'][pick]
    dugout = page.get_by_role('tabpanel',name='덕아웃')
    if player['path']['rare']:
        expect(dugout.locator('.scout-card[data-rare=true]')).to_contain_text('특급')
    state = submit(page,dugout.get_by_role('button',name=player['name']+' 영입'))
    assert state['dugout']['prospect']['path']['gift'] is None
    form = dugout.locator('#dugout-form')
    form.get_by_label('출전 자리').select_option('지명타자')
    form.get_by_label('출전 빈도').select_option('daily')
    submit(page,form.get_by_role('button',name='기용 계획 적용'))
    page.get_by_role('tab',name='시즌',exact=True).click()
    dialog = page.get_by_role('dialog')
    selected = []
    for day in (30,60,90,120,144):
        state = submit(page,page.locator('#advance-season'))
        assert state['day']==day
        if day==30 and player['path']['rare']:
            reveal = dialog.locator('.talent-reveal')
            expect(reveal).to_contain_text('승부사')
            assert reveal.evaluate('(el) => getComputedStyle(el).animationName')=='none'
        if event:=next((item for item in state['season_events'] if item['status']=='offered'),None):
            kind = event['kind']
            selected.append(kind)
            offer = dialog.locator(f'.season-event[data-kind="{kind}"]')
            button = offer.locator(f'[data-season-choice="{DECISIONS[kind]}"]')
            assert offer.evaluate('(el) => el.scrollWidth <= el.clientWidth')
            state = submit(page,button)
            expect(offer).to_be_focused()
        if day<144:
            dialog.get_by_role('button',name='확인',exact=True).click()
        if day==60:
            page.reload()
            if event and event['kind']=='injury':
                expect(page.get_by_role('region',name='타박상으로 인한 기용 결정')).to_contain_text('선발 휴식')
            page.get_by_role('tab',name='덕아웃').click()
            state = submit(page,dugout.get_by_role('button',name='지명타자 주전으로 승격'))
            page.get_by_role('tab',name='시즌',exact=True).click()
    if state['postseason']['next']:
        dialog.get_by_role('button',name='포스트시즌 대진').click()
        state=submit(page,page.locator('#advance-playoff'))
        while state['postseason']['next']:
            state=submit(page,dialog.get_by_role('button',name='다음 경기 진행',exact=True))
    expect(dialog.locator('.medal-rail')).to_be_visible()
    page.reload()
    recap = page.get_by_role('tabpanel',name='시즌 성적표')
    expect(recap.get_by_text('원석을 발견하다',exact=True)).to_be_visible()
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    return state, selected


with TemporaryDirectory(prefix='manager-career-') as directory, local_server(Path(directory)) as (base,_), sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path='/usr/bin/chromium', headless=True, args=['--no-sandbox'])
    page=browser.new_page(viewport={'width':320,'height':780}, reduced_motion='reduce')
    errors=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto(base+'/manager')
    page.get_by_role('button',name='감독 기록',exact=True).click()
    expect(page.get_by_role('dialog')).to_contain_text('첫 시즌을 마치면')
    page.keyboard.press('Escape')
    first, first_events = play(page,14,'라이온즈','첫 번째 도전',2)
    assert first_events==['mentor','position','rival','awakening']
    expect(page.get_by_role('tabpanel',name='시즌 성적표').get_by_text('한계를 넘어서',exact=True)).to_be_visible()
    page.get_by_role('button',name='감독 기록',exact=True).click()
    archive = page.get_by_role('dialog')
    expect(archive).to_contain_text('완료한 시즌 1')
    expect(archive).to_contain_text('천재 유망주')
    page.keyboard.press('Escape')

    page.get_by_role('link',name='다른 구단 선택').click()
    page.set_viewport_size({'width':1180,'height':850})
    second, second_events = play(page,41,'타이거즈','두 번째 도전',0)
    assert second_events==['mentor','injury','record','awakening']
    injury = next(item for item in second['season_events'] if item['kind']=='injury')
    assert injury['result']['rested']==6 and injury['result']['n']==0

    page.get_by_role('button',name='감독 기록',exact=True).click()
    expect(archive).to_contain_text('완료한 시즌 2')
    assert archive.locator('.medal-rail').get_by_text('원석을 발견하다',exact=True).count()==1
    links=archive.locator('.career-seasons')
    expect(links.get_by_role('link',name='첫 번째 도전',exact=False)).to_have_attribute('href','/manager?season='+first['id'])
    links.get_by_role('link',name='첫 번째 도전',exact=False).click()
    expect(page.get_by_role('tabpanel',name='시즌 성적표').get_by_text('한계를 넘어서',exact=True)).to_be_visible()
    response = page.request.get(base+'/api/manager?view=career').json()
    assert len(response['seasons'])==2 and len({item['id'] for item in response['seasons']})==2
    assert not errors, errors
    browser.close()
    print('PASS: two complete seasons, hidden talent, position trial, breakthrough, injury, awards and reopening a prior career season')
