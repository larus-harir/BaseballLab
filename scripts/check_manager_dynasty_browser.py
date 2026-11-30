"""Exercise two consecutive seasons, an enforced decision and the rookie draft."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from check_incremental_browser import local_server


CHOICES={'mentor':'field','record':'chase','slump':'patient','awakening':'push','position':'convert',
         'veteran':'rebuild','rival':'discipline','training':'work','club':'invest','strain':'recover',
         'usage':'audition','board':'play_youth','future':'lift','farm_outlook':'refine'}


def submit(page, locator):
    with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/api/manager')) as hit:
        locator.click()
    assert hit.value.ok,hit.value.text()
    return hit.value.json()


def no_overflow(page):
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')


def finish(page, initial, *, inspect_players=False):
    dialog=page.locator('#game-report')
    handled=[]
    state=initial
    while state['day']<144:
        previous=state['day']
        state=submit(page,page.locator('#advance-season'))
        assert previous<state['day']
        offer=next((item for item in state['season_events'] if item['status']=='offered'),None)
        if offer:
            handled.append(offer['kind'])
            if not dialog.locator('.season-event').count():
                dialog.get_by_role('button',name='결정하기',exact=True).click()
            expect(dialog.locator('.season-event')).to_be_visible()
            expect(dialog.locator('[data-effect="now"]').first).to_be_visible()
            expect(dialog.locator('.report-spotlight')).to_have_count(0)
            if len(handled)==1:
                page.keyboard.press('Escape')
                page.reload()
                expect(page.locator('#advance-season')).to_have_count(0)
                nav=page.get_by_role('button',name='결정하기',exact=True)
                nav.click()
                expect(dialog.locator('.season-event')).to_be_visible()
                if inspect_players:
                    opener=dialog.get_by_role('button',name='선수 상세').first
                    opener.click()
                    expect(page.locator('#player-profile')).to_be_visible()
                    page.keyboard.press('Escape')
                    expect(opener).to_be_focused()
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
    expect(page.get_by_role('tabpanel',name='기록').get_by_role('heading',name='시즌 성적표')).to_be_visible()
    no_overflow(page)
    return state,handled


def verify_military_return(page,state,military):
    page.keyboard.press('Escape')
    page.get_by_role('tab',name='오프시즌').click()
    panel=page.get_by_role('tabpanel',name='오프시즌')
    while offer:=state['dynasty']['life']['winter']['pending']:
        dialog=page.locator('#game-report')
        if not dialog.is_visible():
            panel.get_by_role('button',name='결정하기').click()
        decision={'military':'support','fa':'retain','posting':'approve','farewell':'respect'}[offer['kind']]
        state=submit(page,dialog.locator(f'[data-life-choice="{decision}"]'))
    nav=panel.get_by_role('button',name='신인 드래프트',exact=True)
    if nav.count():
        nav.click()
    state=submit(page,panel.get_by_role('button',name='지명 건너뛰기'))
    state=submit(page,panel.get_by_role('button',name='다음 시즌 개막 준비'))
    page.get_by_role('tab',name='시즌',exact=True).click()
    while state['day']<60:
        state=submit(page,page.locator('#advance-season'))
        offer=next((item for item in state['season_events'] if item['status']=='offered'),None)
        if offer:
            dialog=page.locator('#game-report')
            if not dialog.locator('.season-event').count():
                dialog.get_by_role('button',name='결정하기',exact=True).click()
            state=submit(page,dialog.locator(f'[data-season-choice="{CHOICES[offer["kind"]]}"]'))
        page.keyboard.press('Escape')
    waiting=state['dynasty']['life']['waiting']
    returned=next(p for p in waiting if p['id'] in military and p['military']=='군필')
    page.get_by_role('tab',name='선수단').click()
    page.get_by_role('button',name='군 복무·복귀').click()
    register=page.locator('#registration-form')
    register.get_by_label('등록할 선수').select_option(returned['id'])
    comparison=page.locator('#registration-comparison')
    expect(comparison).to_contain_text(returned['name'])
    expect(comparison).to_contain_text('등록에서 뺄 선수')
    outgoing=register.locator('select[name="release"]').input_value()
    state=submit(page,register.get_by_role('button',name='선수 등록',exact=True))
    assert returned['id'] in {p['id'] for p in state['dynasty']['bench']}
    assert outgoing in {p['id'] for p in state['dynasty']['life']['waiting']}
    expect(page.locator('#squad-selection-title')).to_contain_text(returned['name'])
    print('PASS: actual military return, inline comparison and roster registration in year three')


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
    draft=page.locator('#draft-cards')
    expect(draft).to_contain_text('잠재력')
    first_profile=draft.get_by_role('button',name='선수 상세',exact=False).first
    first_profile.click()
    expect(page.locator('#player-profile')).to_contain_text('잠재력')
    page.keyboard.press('Escape')
    expect(first_profile).to_be_focused()
    state=submit(page,page.get_by_role('button',name='남은 선수 빠르게 선발'))
    assert state['dynasty']['number']==1 and len(state['dynasty']['bench'])==5
    assert len(state['roster'])==17 and len(state['dynasty']['farm']['players'])==4
    trainee=next(player for player in state['dynasty']['farm']['players'] if player['role']=='pitcher')
    page.get_by_role('tab',name='선수단').click()
    page.get_by_role('button',name='육성 선수',exact=True).click()
    page.locator(f'[data-farm-player="{trainee["id"]}"]').click()
    form=page.locator('[data-farm-train]')
    form.locator('select').select_option('control')
    state=submit(page,form.get_by_role('button',name='훈련 설정'))
    expect(page.get_by_text('제구 집중 육성',exact=True)).to_be_visible()
    page.get_by_role('tab',name='시즌',exact=True).click()
    expect(page.get_by_role('tab')).to_have_text(['시즌','선수단','기록'])
    state,first=finish(page,state,inspect_players=True)
    assert 'strain' in first and state['dynasty']['offseason']
    first_id=state['id']
    trained=next(player for player in state['dynasty']['farm']['players'] if player['id']==trainee['id'])
    assert 'control' in trained['gains'] and trained['stats']['n']==0 and trained['life']['registered']==0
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
        dialog=page.locator('#game-report')
        if not dialog.is_visible():
            panel.get_by_role('button',name='결정하기').click()
        expect(dialog.locator('#winter-comparison .grade-list').first).to_be_visible()
        if offer['kind']=='military':
            military.append(offer['player'])
            opener=dialog.get_by_role('button',name='선수 상세').first
            opener.click()
            expect(page.locator('#player-profile')).to_contain_text('FA')
            page.get_by_role('button',name='선수 상세 닫기').click()
            expect(dialog.get_by_role('button',name='입영 지원')).to_be_visible()
        decision={'military':'support','fa':'retain','posting':'approve','farewell':'respect'}[offer['kind']]
        state=submit(page,dialog.locator(f'[data-life-choice="{decision}"]'))
    assert {'military','fa','posting'}<=winters
    winter=state['dynasty']['life']['winter']
    if winter['market'] and len(winter['releases'])>=2:
        market=panel.locator('#life-market')
        comparison=panel.locator('#market-comparison')
        expect(comparison).to_contain_text('같은 포지션')
        expect(comparison.locator('.grade-list').first).to_be_visible()
        market.get_by_label('영입 시 방출할 백업').select_option(winter['releases'][0]['id'])
        release=panel.locator('#market-release-preview')
        expect(release).to_contain_text(winter['releases'][0]['name'])
        release.get_by_role('button',name='선수 상세').click()
        expect(page.locator('#player-profile')).to_be_visible()
        page.keyboard.press('Escape')
        expect(market.get_by_label('영입 시 방출할 백업')).to_have_value(winter['releases'][0]['id'])
        panel.get_by_role('button',name='신인 드래프트',exact=True).click()
        expect(panel.get_by_label('방출할 육성 선수')).to_have_value('')
        panel.get_by_role('button',name='FA 시장',exact=True).click()
        expect(market.get_by_label('영입 시 방출할 백업')).to_have_value(winter['releases'][0]['id'])
        state=submit(page,market.get_by_role('button',name='2년 계약 제안'))
        assert state['dynasty']['life']['winter']['attempted']
        expect(panel.get_by_role('status')).to_contain_text('영입 제안' if state['dynasty']['life']['winter']['results'][-1]['label'].startswith('영입') else 'FA 2년 계약')
    elif panel.get_by_role('button',name='신인 드래프트',exact=True).count():
        panel.get_by_role('button',name='신인 드래프트',exact=True).click()
    expect(panel.get_by_role('heading',name='신인 드래프트')).to_be_visible()
    roster={player['id']:player for player in state['roster'].values()}
    off=state['dynasty']['offseason']
    chosen=next(player for player in off['choices'] if player['role']=='pitcher')
    panel.get_by_role('radio',name=chosen['name']+' 지명 후보').check()
    if len(off['farm_releases'])>=state['dynasty']['farm']['limit']:
        panel.get_by_label('방출할 육성 선수').select_option(off['farm_releases'][0])
        expect(panel.locator('#draft-release-preview .grade-list')).to_be_visible()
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
    rookie=next(player for player in state['dynasty']['farm']['players'] if player['id']==chosen['id'])
    assert rookie['career']['entry']==2 and rookie['age']==chosen['age']
    page.get_by_role('tab',name='선수단').click()
    dugout=page.get_by_role('tabpanel',name='선수단')
    dugout.get_by_role('button',name='육성 선수',exact=True).click()
    dugout.locator(f'[data-farm-player="{rookie["id"]}"]').click()
    state=submit(page,dugout.get_by_role('button',name='1군 콜업',exact=True))
    expect(dugout.locator('#bench-comparison .decision-facts')).to_have_count(2)
    submit(page,dugout.get_by_role('button',name='집중 육성',exact=True))
    form=dugout.locator('[data-bench-form]')
    form.get_by_label('출전 계획',exact=True).select_option('starter')
    state=submit(page,form.get_by_role('button',name='주전 교체'))
    assert any(player['id']==chosen['id'] for player in state['roster'].values())
    expect(dugout.locator('#inspector-name')).to_have_text(rookie['name'])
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
    verify_military_return(page,state,military)
    assert not errors,errors
    print('PASS: two seasons, depth and training, FA and draft, promotion to the real rotation, military')
    browser.close()
