"""Exercise scouting, draft, lineup, block play, transfer and resume."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright
from check_incremental_browser import local_server


def submit(page, button):
    with page.expect_response(lambda response:response.request.method=='POST' and response.url.endswith('/api/manager')) as pending:
        button.click()
    response=pending.value
    assert response.ok,response.text()
    return response.json()


def no_overflow(page):
    width,document=page.evaluate('[innerWidth,document.documentElement.scrollWidth]')
    assert document<=width,(width,document)


with TemporaryDirectory(prefix='baseball-manager-') as directory, local_server(Path(directory)) as (base,_), sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
    page=browser.new_page(viewport={'width':1280,'height':860})
    errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto(base)
    page.get_by_role('link',name='구단 만들기').click()
    expect(page.locator('#replace-team input')).to_have_count(10)
    page.get_by_role('radio',name='타이거즈').check()
    page.locator('#club-name').fill('연습 구단')
    with patch('baseball_lab.experiments.manager.store.secrets.randbits',return_value=6):
        state=submit(page,page.get_by_role('button',name='선수 선발 시작'))
    # All three cards fit on mobile with names and letter grades only.
    page.set_viewport_size({'width':390,'height':844})
    expect(page.locator('#draft-cards .player-card')).to_have_count(3)
    expect(page.locator('#draft-cards .grade')).to_have_count(15)
    expect(page.locator('#draft-cards .player-role').first).to_contain_text('세')
    assert page.locator('.field-board [data-draft-slot]').count()==9
    state=submit(page,page.locator('.field-board [data-draft-slot="지명타자"]'))
    assert state['draft']=='지명타자'
    assert len({p['position'] for p in state['choices']})==3
    expect(page.locator('[data-draft-slot="지명타자"]')).to_have_attribute('aria-pressed','true')
    expect(page.locator('#draft-cards [data-pick]').first).to_be_focused()
    assert '%' not in page.locator('#draft-cards').inner_text()
    no_overflow(page)
    page.set_viewport_size({'width':1280,'height':860})
    draft_requests=[]
    page.on('request',lambda request:draft_requests.append(request.post_data_json)
            if request.method=='POST' and request.url.endswith('/api/manager') else None)
    for i in range(16):
        expect(page.locator('#draft-cards .player-card')).to_have_count(3)
        card=state['choices'][0]
        assert card['name'] and (card['classic_year'] or not any(c.isdigit() for c in card['name']))
        slot=state['draft']
        state=submit(page,page.get_by_role('button',name=card['name']+' 영입',exact=True))
        assert card['name']==state['roster'][slot]['name']
        if i<15:
            expect(page.locator('.club-banner strong')).to_contain_text(f'{i+1} / 16명')
            expect(page.locator('#draft-cards [data-pick]').first).to_be_focused()
    assert [r['action'] for r in draft_requests]==['draft']*16
    assert state['focus_used']==0 and len(state['roster'])==16
    page.get_by_role('tab',name='라인업').click()
    trainee=next(p for p in state['roster'].values() if p['role']=='batter' and p['training'])
    page.locator(f'[data-field-slot="{trainee["assignment"]}"]').click()
    training=page.locator(f'[data-focus-choice="{trainee["training"][0]["id"]}"]')
    expect(training).to_be_enabled()
    state=submit(page,training)
    assert state['focus_used']==1
    expect(training).to_be_focused()
    expect(page.locator('#inspector-name')).to_have_text(trainee['name'])
    expect(page.locator('#lineup-inspector')).to_contain_text('훈련 중')
    expect(page.get_by_role('dialog')).not_to_be_visible()
    page.get_by_role('tab',name='시즌',exact=True).click()
    expect(page.locator('#advance-season')).to_have_text('다음 30경기 진행')
    state=submit(page,page.locator('#advance-season'))
    assert state['day']==30 and len(state['standings'])==10
    dialog=page.get_by_role('dialog')
    expect(dialog).to_be_visible()
    expect(dialog).to_contain_text('리그 순위')
    expect(dialog).to_contain_text('마지막 경기')
    assert '득실' not in dialog.inner_text()
    page.keyboard.press('Escape')
    expect(dialog).not_to_be_visible()
    expect(page.locator('#season .club-banner')).to_contain_text('30 / 144경기')
    page.get_by_role('tab',name='시즌',exact=True).focus()
    page.keyboard.press('ArrowRight')
    expect(page.get_by_role('tab',name='라인업')).to_be_focused()
    expect(page.locator('#lineup-field')).to_be_visible()
    expect(page.locator('#lineup-batting')).to_be_visible()
    utility=next(p for p in state['roster'].values() if p['secondary'] and p['secondary'][0]!=p['assignment'])
    page.locator(f'[data-field-slot="{utility["assignment"]}"]').click()
    alternate=page.locator(f'[data-field-slot="{utility["secondary"][0]}"]')
    expect(alternate).to_have_attribute('data-target','utility')
    expect(alternate).to_contain_text('겸업')
    page.keyboard.press('Escape')
    expect(page.locator('.field-card[data-target]')).to_have_count(0)
    catch=page.locator('[data-field-slot="포수"]')
    short=page.locator('[data-field-slot="유격수"]')
    previous=state['roster']['포수']
    old_order=[state['roster'][s]['id'] for s in state['batting']]
    catch.press('Enter')
    expect(short).to_have_attribute('data-target','penalty')
    expect(short).to_contain_text('수비 하락')
    expect(short).to_contain_text('교환 선수')
    state=submit(page,short)
    assert state['roster']['유격수']['id']==previous['id']
    assert [state['roster'][s]['id'] for s in state['batting']]==old_order
    expect(short).to_contain_text('낯선 자리')
    expect(page.locator('#inspector-name')).to_have_text(previous['name'])
    defense={slot:p['id'] for slot,p in state['roster'].items()}
    calls=len(draft_requests)
    page.locator('[data-order-choice="0"]').focus()
    page.keyboard.press('Tab')
    expect(page.locator('[data-order-choice="1"]')).to_be_focused()
    assert len(draft_requests)==calls
    state=submit(page,page.locator('[data-order-choice="8"]'))
    assert (state['batting'][0],state['batting'][-1])==('지명타자','유격수')
    assert {slot:p['id'] for slot,p in state['roster'].items()}==defense
    expect(page.locator('#batter-list .bat-row').first).to_contain_text('타율')
    expect(page.locator('#batter-list .bat-row').first).to_contain_text('안타')
    expect(page.locator('#batter-list .bat-row').first).to_contain_text('홈런')
    expect(page.locator('#lineup-inspector')).to_contain_text('주력')
    page.locator(f'#batter-list [data-inspect="{previous["id"]}"]').click()
    expect(catch).to_have_attribute('data-target','primary')
    page.get_by_role('button',name='취소',exact=True).click()
    expect(page.locator('.field-card[data-target]')).to_have_count(0)
    page.locator('#lineup-inspector [data-profile]').click()
    expect(dialog).to_contain_text('수비력')
    page.keyboard.press('Escape')
    page.get_by_role('tab',name='선수 운영').click()
    expect(page.locator('#reserve-cards .player-card')).to_have_count(3)
    state=submit(page,page.locator('#accept-trade'))
    expect(page.get_by_text('트레이드 완료')).to_be_visible()
    callup=page.locator('#reserve-cards button[data-callup]').first
    slot=callup.get_attribute('data-callup-slot')
    candidate=next(p for p in state['roster_event']['reserves'] if p['id']==callup.get_attribute('data-callup'))
    assert candidate['slots']==[slot]
    previous=state['roster'][slot]['id']
    state=submit(page,callup)
    assert state['roster'][slot]['id']!=previous
    expect(page.get_by_text('콜업 완료',exact=False)).to_be_visible()
    page.goto(base+'/manager')
    page.get_by_role('link',name='이어하기').click()
    expect(page.locator('#season .club-banner')).to_contain_text('30 / 144경기')
    expect(page.locator('#reserve-cards')).to_have_count(0)
    page.set_viewport_size({'width':390,'height':844})
    assert submit(page,page.locator('#advance-season'))['day']==60
    expect(page.locator('#season .club-banner')).to_contain_text('60 / 144경기')
    expect(dialog).to_be_visible()
    dialog.get_by_role('button',name='확인',exact=True).click()
    for name in ('선수 기록','경기 기록','라인업','시즌'):
        page.get_by_role('tab',name=name,exact=True).click()
        no_overflow(page)
        if name=='선수 기록':
            page.locator('#record-sort').select_option('sb')
            expect(page.get_by_role('columnheader',name='도루')).to_be_visible()
            expect(page.locator('#record-team option')).to_have_count(11)
            page.locator('#record-team').select_option('KIA')
            expect(page.locator('#league-record-table tr.mine').first).to_be_visible()
            page.locator('#league-record-table [data-league-player]').first.click()
            expect(dialog).to_contain_text('정규시즌 선수 기록')
            expect(dialog).to_contain_text('세')
            page.keyboard.press('Escape')
        if name=='라인업':
            expect(page.locator('#lineup-batting')).to_be_visible()
            page.locator('#pitchers-panel summary').click()
            pitcher=page.locator('#pitchers-panel [data-inspect]').first
            pitcher.click()
            expect(page.locator('#lineup-inspector')).to_contain_text('선발 순서')
            no_overflow(page)
    for day in (90,120,144):
        state=submit(page,page.locator('#advance-season'))
        assert state['day']==day
        expect(dialog).to_be_visible()
        if day<144:dialog.get_by_role('button',name='확인',exact=True).click()
        if day==120:
            page.get_by_role('tab',name='선수 운영').click()
            expect(page.get_by_text('트레이드 기간이 끝났습니다.')).to_be_visible()
            expect(page.locator('#reserve-cards .player-card')).to_have_count(3)
            page.get_by_role('tab',name='시즌',exact=True).click()
    if state['postseason']['next']:
        dialog.get_by_role('button',name='포스트시즌 대진').click()
        while next_game:=state['postseason']['next']:
            assert state['team'] in next_game['teams']
            state=submit(page,page.locator('#advance-playoff'))
            expect(dialog).to_contain_text(f"{next_game['number']}차전")
            no_overflow(page)
            if not state['season_report']:page.keyboard.press('Escape')
    expect(dialog.get_by_role('heading',name='시즌 성적표')).to_be_visible()
    expect(dialog.get_by_role('button',name='성적표 자세히 보기')).to_be_visible()
    page.keyboard.press('Escape')
    expect(page.get_by_role('heading',name='시즌 성적표')).to_be_visible()
    expect(page.locator('.award-mvp')).to_contain_text('MVP')
    recap=page.locator('#manager-panel-report')
    expect(recap.get_by_text('도루왕',exact=False).first).to_be_visible()
    recap.get_by_text('골든글러브 · 10명').click()
    expect(recap.get_by_text('외야수',exact=True)).to_have_count(3)
    expect(recap.get_by_text('지명타자',exact=True)).to_be_visible()
    no_overflow(page)
    page.reload()
    expect(page.get_by_role('heading',name='시즌 성적표')).to_be_visible()
    page.get_by_role('tab',name='포스트시즌').click()
    expect(page.locator('.post-path')).to_contain_text('한국시리즈')
    expect(page.locator('[data-series="0"][data-playoff-game="0"]')).to_be_visible()
    before=state['id']
    page.get_by_role('tab',name='시즌 성적표').click()
    with patch('baseball_lab.experiments.manager.store.secrets.randbits',return_value=41):
        state=submit(page,page.get_by_role('button',name='같은 구단으로 새 시즌'))
    assert state['id']!=before and state['name']=='연습 구단' and not state['roster']
    state=submit(page,page.get_by_role('button',name='남은 선수 빠르게 선발'))
    assert len(state['roster'])==16 and state['day']==0
    page.get_by_role('tab',name='라인업').click()
    trainable=[p for p in state['roster'].values() if p['role']=='batter' and p['training']]

    def inspect_training(player):
        page.locator(f'#batter-list [data-inspect="{player["id"]}"]').click()
        return page.locator(f'[data-focus-choice="{player["training"][0]["id"]}"]')

    for count,player in enumerate(trainable[:3],1):
        state=submit(page,inspect_training(player))
        assert state['focus_used']==count
    expect(inspect_training(trainable[3])).to_be_disabled()
    expect(page.locator('#training-hint')).to_contain_text('해제')
    expect(inspect_training(trainable[0])).to_be_enabled()
    state=submit(page,page.locator('[data-focus-choice=""]'))
    assert state['focus_used']==2
    expect(inspect_training(trainable[3])).to_be_enabled()
    no_overflow(page)
    page.go_back()
    expect(page.get_by_role('heading',name='시즌 성적표')).to_be_visible()
    assert not errors,errors
    browser.close()
    print('PASS: one-click recruiting, field and batting controls, training capacity, postseason and saved game, keyboard/mobile')
