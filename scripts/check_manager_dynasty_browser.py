"""Exercise two consecutive seasons, an enforced decision and the rookie draft."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from check_incremental_browser import local_server


CHOICES={'mentor':'field','record':'chase','slump':'patient','awakening':'push','position':'convert',
         'veteran':'rebuild','rival':'discipline','training':'work','club':'invest','strain':'recover',
         'usage':'audition','board':'play_youth','future':'lift'}


def submit(page, locator):
    with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/api/manager')) as hit:
        locator.click()
    assert hit.value.ok,hit.value.text()
    return hit.value.json()


def no_overflow(page):
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')


def finish(page, initial):
    dialog=page.get_by_role('dialog')
    handled=[]
    state=initial
    while state['day']<144:
        previous=state['day']
        state=submit(page,page.locator('#advance-season'))
        assert previous<state['day']
        offer=next((item for item in state['season_events'] if item['status']=='offered'),None)
        if offer:
            handled.append(offer['kind'])
            expect(dialog.locator('.season-event')).to_be_visible()
            expect(dialog.locator('.report-spotlight')).to_have_count(0)
            if len(handled)==1:
                page.keyboard.press('Escape')
                page.reload()
                expect(page.locator('#advance-season')).to_be_disabled()
                nav=page.get_by_role('button',name='이벤트 확인',exact=True).first
                nav.click()
                expect(dialog.locator('.season-event')).to_be_visible()
            state=submit(page,dialog.locator(f'[data-season-choice="{CHOICES[offer["kind"]]}"]'))
            expect(dialog.get_by_role('heading',name='결정 완료')).to_be_visible()
        elif state['day']<144:
            expect(dialog.get_by_text('구간 상세',exact=True)).to_be_visible()
            expect(dialog.locator('.season-event')).to_have_count(0)
        if state['day']<144:
            page.keyboard.press('Escape')
            no_overflow(page)
    if state['postseason']['next']:
        dialog.get_by_role('button',name='포스트시즌 대진').click()
        state=submit(page,page.locator('#advance-playoff'))
        while state['postseason']['next']:
            state=submit(page,dialog.get_by_role('button',name='다음 경기 진행',exact=True))
    page.reload()
    expect(page.get_by_role('tabpanel',name='시즌 성적표')).to_be_visible()
    no_overflow(page)
    return state,handled


with TemporaryDirectory(prefix='kbo-dynasty-') as directory, local_server(Path(directory)) as (base,_), sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
    page=browser.new_page(viewport={'width':350,'height':800},reduced_motion='reduce')
    errors=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto(base+'/manager')
    page.get_by_role('radio',name='위즈').check()
    page.locator('#club-name').fill('연속 시즌 검증')
    with patch('baseball_lab.experiments.manager.store.secrets.randbits',return_value=22):
        submit(page,page.get_by_role('button',name='커리어 시작'))
    state=submit(page,page.get_by_role('button',name='남은 선수 빠르게 선발'))
    assert state['dynasty']['number']==1 and len(state['dynasty']['bench'])==5
    state,first=finish(page,state)
    assert 'strain' in first and state['dynasty']['offseason']
    first_id=state['id']
    page.get_by_role('button',name='오프시즌으로').click()
    panel=page.get_by_role('tabpanel',name='오프시즌')
    winters=set()
    military=[]
    while offer:=state['dynasty']['life']['winter']['pending']:
        expect(panel.get_by_role('heading',name='신인 드래프트')).to_have_count(0)
        if not winters:
            page.reload()
            page.get_by_role('tab',name='오프시즌').click()
        winters.add(offer['kind'])
        if not page.get_by_role('dialog').is_visible():
            panel.get_by_role('button',name='진로 결정',exact=True).click()
        if offer['kind']=='military':
            military.append(offer['player'])
        decision={'military':'support','fa':'retain','posting':'approve','farewell':'respect'}[offer['kind']]
        state=submit(page,page.get_by_role('dialog').locator(f'[data-life-choice="{decision}"]'))
    assert {'military','fa','posting'}<=winters
    expect(panel.get_by_role('heading',name='신인 드래프트')).to_be_visible()
    winter=state['dynasty']['life']['winter']
    if winter['market'] and len(winter['releases'])>=2:
        panel.get_by_text('FA 시장',exact=False).click()
        market=panel.locator('#life-market')
        expect(panel.locator('#fa-preview')).to_contain_text('성적')
        market.get_by_label('내줄 후보 자리').select_option(winter['releases'][0]['id'])
        state=submit(page,market.get_by_role('button',name='2년 계약 제안'))
        assert state['dynasty']['life']['winter']['attempted']
    roster={player['id']:player for player in state['roster'].values()}
    off=state['dynasty']['offseason']
    chosen=next(player for player in off['choices'] if player['role']=='pitcher')
    panel.get_by_role('radio',name=chosen['name']+' 지명 후보').check()
    release=state['dynasty']['life']['winter']['releases'][0]['id']
    panel.get_by_label('후보 자리 정리').select_option(release)
    state=submit(page,panel.get_by_role('button',name='신인 지명 확정'))
    assert state['dynasty']['offseason']['pick']==chosen['id']
    page.reload()
    page.get_by_role('tab',name='오프시즌').click()
    state=submit(page,panel.get_by_role('button',name='다음 시즌 개막 준비'))
    assert state['id']!=first_id and state['dynasty']['number']==2 and state['day']==0
    returning=next(player for player in state['roster'].values() if player['id'] in roster)
    assert returning['age']==roster[returning['id']]['age']+1
    assert returning['career']['seasons'][0]['stats']['n']>0
    assert returning['stats']['n']==0 and returning['career']['lifetime']['n']>0
    assert {item['id'] for item in state['dynasty']['life']['service']}>=set(military)
    rookie=next(player for player in state['dynasty']['bench'] if player['id']==chosen['id'])
    assert rookie['career']['entry']==2 and rookie['age']==chosen['age']
    page.get_by_role('tab',name='덕아웃').click()
    dugout=page.get_by_role('tabpanel',name='덕아웃')
    trainee=dugout.locator('.depth-player').filter(has=page.get_by_role('button',name=rookie['name'],exact=True))
    submit(page,trainee.get_by_role('button',name='집중 육성',exact=True))
    form=trainee.locator('form')
    form.get_by_label('기용').select_option('starter')
    state=submit(page,form.get_by_role('button',name='적용'))
    assert any(player['id']==chosen['id'] for player in state['roster'].values())
    page.get_by_role('tab',name='시즌',exact=True).click()
    page.set_viewport_size({'width':1190,'height':860})
    state,second=finish(page,state)
    pitcher=next(player for player in state['season_report']['players'] if player['id']==chosen['id'])
    assert pitcher['stats']['n']>0 and pitcher['career']['seasons'][0]['year']==2
    assert pitcher['career']['experience']>0
    for player_id in military:
        profile=page.request.get(base+'/api/manager?view=player&id='+state['id']+'&player='+player_id).json()
        assert profile['life']['registered']==0 and profile['stats']['n']==0
    assert first!=second
    page.get_by_role('button',name='감독 기록',exact=True).click()
    archive=page.get_by_role('dialog')
    expect(archive.get_by_role('heading',name='감독 커리어')).to_be_visible()
    data=page.request.get(base+'/api/manager?view=career').json()
    assert len(data['runs'])==1 and len(data['seasons'])==2
    assert data['runs'][0]['id']==state['id']
    previous=page.request.get(base+'/api/manager?id='+first_id).json()
    assert previous['dynasty']['following']==state['id']
    assert not errors,errors
    print('PASS: mandatory offseason decisions, FA market, military inactive year, successor, draft and pitching development')
    browser.close()
