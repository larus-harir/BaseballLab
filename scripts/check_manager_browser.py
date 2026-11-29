"""Exercise scouting, draft, lineup, block play, transfer and resume."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright
from check_incremental_browser import local_server
from baseball_lab.experiments.manager.store import new_season


def legacy_season(team, name):
    return new_season(team, name, version=1)


def submit(page, button):
    with page.expect_response(lambda response:response.request.method=='POST' and response.url.endswith('/api/manager')) as pending:
        button.click()
    response=pending.value
    assert response.ok,response.text()
    return response.json()


def no_overflow(page):
    width,document=page.evaluate('[innerWidth,document.documentElement.scrollWidth]')
    assert document<=width,(width,document)


def scouting_score(card):
    return sum(5-'SABCD'.index(ability['grade']) for ability in card['abilities']
               if ability['id'] not in ('running','fielding'))


with patch('baseball_lab.experiments.manager.store.new_season',legacy_season), TemporaryDirectory(prefix='baseball-manager-') as directory, local_server(Path(directory)) as (base,_), sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
    page=browser.new_page(viewport={'width':1280,'height':860})
    errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto(base)
    page.get_by_role('link',name='구단 만들기').click()
    opening_started=monotonic()
    expect(page.locator('#replace-team input')).to_have_count(10)
    page.get_by_role('radio',name='타이거즈').check()
    page.locator('#club-name').fill('연습 구단')
    with patch('baseball_lab.experiments.manager.store.secrets.randbits',return_value=41):
        state=submit(page,page.get_by_role('button',name='선수 선발 시작'))
    # All three cards fit on mobile with names and letter grades only.
    page.set_viewport_size({'width':390,'height':844})
    expect(page.locator('#draft-cards .player-card')).to_have_count(3)
    expect(page.locator('#draft-cards .grade')).to_have_count(15)
    expect(page.locator('#draft-cards .player-role').first).to_contain_text('세')
    assert page.locator('.field-board [data-draft-slot]').count()==9
    state=submit(page,page.locator('#draft-board').get_by_role('button',name='투수',exact=True))
    assert state['draft']=='선발 1'
    expect(page.locator('.draft-slots [data-draft-slot]')).to_have_count(7)
    state=submit(page,page.locator('#draft-board').get_by_role('button',name='타자',exact=True))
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
        card=max(state['choices'],key=scouting_score)
        assert card['name'] and (card['classic_year'] or not any(c.isdigit() for c in card['name']))
        slot=state['draft']
        state=submit(page,page.get_by_role('button',name=card['name']+' 영입',exact=True))
        assert card['name']==state['roster'][slot]['name']
        if i<15:
            expect(page.locator('.club-banner strong')).to_contain_text(f'{i+1} / 16명')
            expect(page.locator('#draft-cards [data-pick]').first).to_be_focused()
    assert [r['action'] for r in draft_requests]==['draft']*16
    assert state['focus_used']==0 and len(state['roster'])==16
    expect(page.get_by_role('heading',name='개막전')).to_be_visible()
    expect(page.get_by_text('보완점',exact=True)).to_have_count(0)
    manual_opening=monotonic()-opening_started
    assert manual_opening<120
    next_fixture=page.locator('.next-fixture')
    opening=state['upcoming'][0]
    expect(next_fixture.get_by_role('heading')).to_have_text(opening['opponent'])
    expect(next_fixture.locator('time')).to_have_attribute('datetime',opening['date'])
    expect(next_fixture).to_contain_text('홈' if opening['home'] else '원정')
    expect(next_fixture).to_contain_text(opening['starter'])
    expect(next_fixture).to_contain_text('2연전 1차전')
    later=page.get_by_role('list',name='이후 일정').get_by_role('listitem')
    expect(later.first).to_contain_text(opening['opponent'])
    expect(later.first).to_contain_text('홈' if opening['home'] else '원정')
    expect(later.first).to_contain_text('2연전 2차전')
    expect(later.nth(1)).to_contain_text('3연전 1차전')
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
    page.set_viewport_size({'width':390,'height':660})
    advance=page.get_by_role('button',name='개막하기')
    page.route('**/api/manager',lambda route:route.abort(),times=1)
    advance.click()
    expect(page.get_by_role('alert').filter(has_text='다시 시도')).to_be_visible()
    expect(advance).to_be_enabled()
    requests_before=len(draft_requests)
    with page.expect_response(lambda response:response.request.method=='POST' and response.url.endswith('/api/manager')) as pending:
        advance.evaluate('(button) => { button.click(); button.click() }')
    assert pending.value.ok,pending.value.text()
    state=pending.value.json()
    assert len(draft_requests)==requests_before+1
    assert state['day']==30 and len(state['standings'])==10
    assert [(g['opponent'],g['home']) for g in state['results'][:2]]==[(opening['opponent'],opening['home'])]*2
    dialog=page.get_by_role('dialog')
    expect(dialog).to_be_visible()
    first_win=next(game for game in state['results'] if game['scored']>game['allowed'])
    spotlight=dialog.locator('.report-spotlight')
    expect(spotlight.get_by_role('heading')).to_have_text('시즌 첫 승')
    expect(spotlight).to_contain_text(first_win['opponent'])
    expect(spotlight).to_contain_text(f'{first_win["day"]}번째 경기')
    away_runs,home_runs=((first_win['allowed'],first_win['scored']) if first_win['home'] else
                         (first_win['scored'],first_win['allowed']))
    expect(spotlight.locator('.report-score b')).to_have_text(f'{away_runs} : {home_runs}')
    spotlight.get_by_text('이닝별 점수',exact=True).click()
    expect(spotlight.get_by_role('table')).to_be_visible()
    dialog.get_by_text('리그 순위표',exact=True).click()
    assert dialog.get_by_role('table').count()==2
    moves=dialog.get_by_role('button',name='콜업·트레이드')
    expect(moves).to_be_in_viewport(ratio=1)
    expect(dialog.locator('.player-highlights li')).to_have_count(4)
    expect(dialog.get_by_text('이 구간 주요 선수')).to_be_visible()
    assert all(p['name'] in dialog.inner_text() for p in state['event']['highlights'])
    assert '득실' not in dialog.inner_text()
    page.keyboard.press('Escape')
    expect(dialog).not_to_be_visible()
    expect(page.locator('#season .club-banner')).to_contain_text('30 / 144경기')
    expect(page.get_by_role('heading',name='다음 경기')).to_be_visible()
    expect(page.locator('.race-status')).to_contain_text('5강 경쟁')
    expect(page.get_by_role('button',name='콜업 후보 3명 · 트레이드 제안')).to_be_visible()
    no_overflow(page)
    page.set_viewport_size({'width':1280,'height':860})
    page.get_by_role('tab',name='시즌',exact=True).focus()
    page.keyboard.press('ArrowRight')
    expect(page.get_by_role('tab',name='라인업')).to_be_focused()
    expect(page.locator('#lineup-field')).to_be_visible()
    expect(page.locator('#lineup-players [data-inspect]')).to_have_count(9)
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
    player_buttons=page.locator('#lineup-players [data-inspect]')
    order_buttons=page.locator('#lineup-players [data-order-player]')
    first_order=order_buttons.first
    first_order.press('Enter')
    expect(first_order).to_have_attribute('aria-pressed','true')
    expect(page.locator('#lineup-order-help')).to_have_text('교환할 번호')
    expect(player_buttons.last).to_contain_text(state['roster'][state['batting'][-1]]['name'])
    page.keyboard.press('Escape')
    assert len(draft_requests)==calls
    first_order.click()
    previous_order=state['batting']
    state=submit(page,order_buttons.last)
    assert state['batting']==[previous_order[-1],*previous_order[1:-1],previous_order[0]]
    assert {slot:p['id'] for slot,p in state['roster'].items()}==defense
    expect(order_buttons.last).to_be_focused()
    for removed in ('한 칸 위','한 칸 아래','자리 고르기'):
        assert removed not in page.locator('#manager-panel-lineup').inner_text()
    expect(player_buttons.first).to_contain_text('타율')
    expect(page.locator('#lineup-inspector')).to_contain_text('안타')
    expect(page.locator('#lineup-inspector')).to_contain_text('홈런')
    expect(page.locator('#lineup-inspector')).to_contain_text('주력')
    short.click()
    expect(catch).to_have_attribute('data-target','primary')
    page.get_by_role('button',name='취소',exact=True).click()
    expect(page.locator('.field-card[data-target]')).to_have_count(0)
    page.locator('#lineup-inspector [data-profile]').click()
    expect(dialog).to_contain_text('수비력')
    page.keyboard.press('Escape')
    page.get_by_role('tab',name='선수 운영').click()
    expect(page.locator('#reserve-cards .player-card')).to_have_count(3)
    offer=state['roster_event']['proposal']
    for side,key in (('incoming','in'),('outgoing','out')):
        card=page.locator(f'#trade-panel [data-comparison-side="{side}"]')
        expect(card).to_contain_text(offer[key]['name'])
        if offer[key]['stats']['n']:
            expect(card.locator('.comparison-record')).to_contain_text(str(offer[key]['stats']['n']))
        assert card.locator('.grade').all_text_contents()==[a['grade'] for a in offer[key]['abilities']]
    state=submit(page,page.locator('#accept-trade'))
    expect(page.locator('#trade-panel')).to_contain_text('트레이드 완료')
    candidate=next(p for p in state['roster_event']['reserves'] if p['trial_available'])
    assert candidate['slots']==[candidate['position'],'지명타자']
    page.get_by_role('button',name=candidate['name']+' 비교',exact=True).click()
    replaced=page.locator('#callup-comparison [data-comparison-side="outgoing"]')
    expect(replaced).to_contain_text(state['roster'][candidate['position']]['name'])
    page.locator('#callup-slot').select_option('지명타자')
    expect(replaced).to_contain_text(state['roster']['지명타자']['name'])
    incumbent=state['roster']['지명타자']
    season_row=next(p for p in state['league_players'] if p['team']==state['team'] and p['id']==incumbent['id'])
    expect(replaced.locator('.comparison-record')).to_contain_text(f"{season_row['stats']['n']}타석")
    assert replaced.locator('.grade').all_text_contents()==[a['grade'] for a in state['roster']['지명타자']['abilities']]
    choice=page.get_by_role('group',name='육성 방향')
    choice.get_by_role('radio',name='장타력').check()
    expect(choice.get_by_role('radio',name='장타력')).to_be_checked()
    choice.get_by_role('radio',name='컨택').check()
    state=submit(page,page.get_by_role('button',name='콜업하고 시험 기용'))
    assert state['roster']['지명타자']['id']==candidate['id'] and state['roster']['지명타자']['position']==candidate['position']
    expect(page.get_by_text('콜업 완료',exact=False)).to_be_visible()
    assert state['club_story']['trial']['status']=='active'
    assert state['club_story']['trial']['skill']=='contact'
    trial_panel=page.locator('#manager-panel-moves .trial-progress')
    expect(trial_panel).to_contain_text(candidate['name'])
    expect(trial_panel).to_contain_text('0/90타석')
    trial_panel.get_by_role('button',name='타순 확인').click()
    expect(page.locator('#inspector-name')).to_have_text(candidate['name'])
    page.goto(base+'/manager')
    page.get_by_role('link',name='이어하기').click()
    expect(page.locator('#season .club-banner')).to_contain_text('30 / 144경기')
    expect(page.locator('#reserve-cards')).to_have_count(0)
    page.set_viewport_size({'width':390,'height':844})
    state=submit(page,page.locator('#advance-series'))
    assert state['day']==32 and state['trial_progress']['pa']>0
    expect(dialog.locator('.trial-progress')).to_contain_text(f"{state['trial_progress']['pa']}/90타석")
    page.keyboard.press('Escape')
    no_overflow(page)
    state=submit(page,page.locator('#advance-season'))
    assert state['day']==60
    expect(page.locator('#season .club-banner')).to_contain_text('60 / 144경기')
    expect(dialog).to_be_visible()
    assert state['event']['growth']['status']=='earned'
    expect(dialog.locator('.trial-earned')).to_contain_text('컨택 향상')
    best_win=max(state['results'][30:60],key=lambda game:game['scored']-game['allowed'])
    assert best_win['scored']>best_win['allowed']
    expect(spotlight).to_contain_text(f'{best_win["day"]}번째 경기')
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
            page.evaluate('window.scrollTo({top: 0, behavior: "instant"})')
            page.get_by_role('button',name='로테이션',exact=True).click()
            expect(player_buttons).to_have_count(7)
            expect(page.locator('#lineup-field')).to_be_hidden()
            for pitcher in (state['roster'][slot] for slot in state['rotation'][:3]):
                before_scroll=page.evaluate('scrollY')
                page.locator(f'[data-inspect="{pitcher["id"]}"]').click()
                assert page.evaluate('scrollY')==before_scroll
                expect(page.locator('#inspector-name')).to_have_text(pitcher['name'])
            assert player_buttons.last.bounding_box()['y']+player_buttons.last.bounding_box()['height']<844
            assert page.locator('#lineup-inspector').bounding_box()['y']+page.locator('#lineup-inspector').bounding_box()['height']<844
            rotation=state['rotation']
            order_buttons.first.click()
            state=submit(page,order_buttons.nth(2))
            assert state['rotation']==[rotation[1],rotation[2],rotation[0],*rotation[3:]]
            order_buttons.nth(2).click()
            state=submit(page,order_buttons.first)
            assert state['rotation']==rotation
            page.get_by_role('button',name='라인업',exact=True).click()
            expect(player_buttons).to_have_count(9)
            assert page.evaluate('document.characterSet')=='UTF-8'
            assert '\ufffd' not in page.locator('#manager-panel-lineup').inner_text()
            for width in (320,360,390):
                page.set_viewport_size({'width':width,'height':844})
                no_overflow(page)
                assert page.locator('.roster-player b').evaluate_all('(names) => names.every(n => getComputedStyle(n).whiteSpace === "nowrap")')
            no_overflow(page)
    for day in (90,120,144):
        state=submit(page,page.locator('#advance-season'))
        assert state['day']==day
        expect(dialog).to_be_visible()
        if day<144:
            expect(dialog.get_by_role('heading',name='30경기 결과')).to_be_visible()
            expect(dialog).to_contain_text(f'{day-29}–{day}경기')
            dialog.get_by_role('button',name='확인',exact=True).click()
        if day==120:
            page.get_by_role('tab',name='선수 운영').click()
            expect(page.get_by_text('트레이드 기간이 끝났습니다.')).to_be_visible()
            expect(page.locator('#reserve-cards .player-card')).to_have_count(3)
            page.get_by_role('tab',name='시즌',exact=True).click()
    assert state['postseason']['next'], '이 테스트에는 내 팀의 포스트시즌 경기가 필요합니다.'
    dialog.get_by_role('button',name='포스트시즌 대진').click()
    expect(page.locator('.post-starters')).to_contain_text(state['postseason']['next']['starters'][0])
    expect(page.locator('.post-stage').get_by_role('heading',name=state['postseason']['next']['name'])).to_be_visible()
    expect(page.locator('.post-stage')).not_to_contain_text('시리즈 계속')
    decisive=set(state['postseason']['next']['conditions'])-{'시리즈 계속'}
    expect(page.locator('.post-conditions li')).to_have_count(len(decisive))
    playoff_games=0
    while next_game:=state['postseason']['next']:
        assert state['team'] in next_game['teams']
        revision=state['revision']
        button=page.locator('#watch-playoff') if playoff_games==0 else dialog.get_by_role(
            'button',name='다음 경기 중계' if playoff_games==2 else '다음 경기 진행')
        if playoff_games==1:
            previous=dialog.locator('.report-score b').inner_text()
            page.route('**/api/manager',lambda route:route.abort(),times=1)
            button.click()
            expect(dialog.locator('#report-error')).to_contain_text('다시 시도')
            expect(dialog.locator('.report-score b')).to_have_text(previous)
            expect(button).to_be_enabled()
        state=submit(page,button)
        assert state['revision']==revision+1
        game=next(round for round in state['postseason']['rounds'] if round['stage']==next_game['stage'])['games'][next_game['number']-1]
        assert game['scenes'][-1]['after'][:2]==[game['a'],game['h']]
        if playoff_games==0:
            expect(dialog.get_by_text('경기 중계',exact=True)).to_be_visible()
            page.locator('#replay-pause').press('Enter')
            expect(page.locator('#replay-pause')).to_have_text('이어서 재생')
            page.get_by_label('모션 감소').check()
            expect(page.locator('#replay-board')).to_have_attribute('data-motion','off')
            page.get_by_label('속도').select_option('2')
            scene=game['scenes'][0]
            expect(page.locator('#replay-board .report-score b')).to_have_text(f"{scene['after'][0]} : {scene['after'][1]}")
            page.locator('#replay-next').click()
            expect(page.locator('#scene-status')).to_contain_text('2/')
            expect(page.locator('#replay-counter')).to_have_text(f"2/{len(game['scenes'])}")
            page.locator('#replay-skip').click()
        elif playoff_games==2:
            expect(dialog.get_by_role('heading',name='경기 중계')).to_be_visible()
            page.locator('#replay-skip').click()
        expect(dialog).to_contain_text(f"{next_game['number']}차전")
        expect(dialog.locator('.report-score b')).to_have_text(f"{game['a']} : {game['h']}")
        expect(dialog.get_by_text('이 경기 주요 선수')).to_be_visible()
        expect(dialog.locator('.player-highlights li')).to_have_count(4)
        no_overflow(page)
        playoff_games+=1
        if not state['season_report']:
            expect(dialog.get_by_role('button',name='다음 경기 진행')).to_be_in_viewport(ratio=1)
            next_game=state['postseason']['next']
            stakes=dialog.locator('.post-preview-stakes')
            if set(next_game['conditions'])-{'시리즈 계속'}:
                expect(stakes).to_contain_text(f"{next_game['number']}차전")
                expect(stakes).not_to_contain_text('시리즈 계속')
            else:expect(stakes).to_have_count(0)
    assert playoff_games>=2
    dialog.get_by_role('button',name='시즌 성적표',exact=True).click()
    page.reload()
    page.get_by_role('button',name='직전 경기',exact=False).click()
    expect(dialog.locator('.report-score b')).to_have_text(f"{game['a']} : {game['h']}")
    dialog.get_by_role('button',name='하이라이트 다시 보기').click()
    expect(page.get_by_label('모션 감소')).to_be_checked()
    page.get_by_label('속도').select_option('2')
    expect(dialog.get_by_text('이 경기 주요 선수')).to_be_visible(timeout=13000)
    expect(dialog.locator('.report-score b')).to_have_text(f"{game['a']} : {game['h']}")
    assert page.evaluate('current.revision')==state['revision']
    dialog.get_by_role('button',name='시즌 성적표',exact=True).click()
    stale={'id':state['id'],'revision':revision,'action':'playoff'}
    code=page.evaluate('''async body => (await fetch('/api/manager', {
        method:'POST',headers:{'X-Lab-Token':token,'Content-Type':'application/json'},body:JSON.stringify(body)
    })).status''',stale)
    assert code==400
    assert page.request.get(base+'/api/manager?id='+state['id']).json()['revision']==state['revision']
    expect(page.get_by_role('heading',name='시즌 성적표')).to_be_visible()
    expect(page.locator('.award-mvp')).to_contain_text('MVP')
    recap=page.locator('#manager-panel-report')
    expect(recap.locator('.season-recap')).to_have_attribute('data-ending','eliminated')
    expect(recap.locator('.deciding-game .report-score b')).to_have_text(f"{game['a']} : {game['h']}")
    expect(page.locator('#manager-summary')).to_be_hidden()
    expect(recap.get_by_role('heading',name='우리 구단의 시즌')).to_be_visible()
    expect(recap.get_by_text('개막 전력',exact=True)).to_have_count(0)
    expect(recap.get_by_label('구간마다 기록한 순위').get_by_role('listitem')).to_have_count(5)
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
    with patch('baseball_lab.experiments.manager.store.secrets.randbits',return_value=6):
        state=submit(page,page.get_by_role('button',name='같은 구단으로 새 시즌'))
    assert state['id']!=before and state['name']=='연습 구단' and not state['roster']
    state=submit(page,page.get_by_role('button',name='남은 선수 빠르게 선발'))
    assert len(state['roster'])==16 and state['day']==0
    page.get_by_role('tab',name='라인업').click()
    trainable=[p for p in state['roster'].values() if p['role']=='batter' and p['training']]

    def inspect_training(player):
        page.locator(f'#lineup-players [data-inspect="{player["id"]}"]').click()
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

    quick=browser.new_page(viewport={'width':320,'height':720},reduced_motion='reduce')
    quick.on('pageerror',lambda error:errors.append(str(error)))
    quick.goto(base)
    quick.get_by_role('link',name='구단 만들기').click()
    began=monotonic()
    quick.get_by_role('radio',name='트윈스').check()
    with patch('baseball_lab.experiments.manager.store.secrets.randbits',return_value=6):
        alternate=submit(quick,quick.get_by_role('button',name='선수 선발 시작'))
    name=alternate['choices'][0]['name']
    submit(quick,quick.get_by_role('button',name=name+' 영입',exact=True))
    submit(quick,quick.get_by_role('button',name='남은 선수 빠르게 선발'))
    start=quick.get_by_role('button',name='개막하기')
    expect(start).to_be_visible()
    quick_opening=monotonic()-began
    assert quick_opening<120
    no_overflow(quick)
    quick_dialog=quick.get_by_role('dialog')
    alternate=submit(quick,quick.get_by_role('button',name='개막 2연전'))
    assert alternate['day']==2 and alternate['next']==28
    expect(quick_dialog.get_by_role('heading',name='연전 결과',exact=False)).to_be_visible()
    expect(quick_dialog.locator('.series-games li')).to_have_count(2)
    for item,game in zip(quick_dialog.locator('.series-games li').all(),alternate['results']):
        expect(item).to_contain_text(f"{game['scored']} : {game['allowed']}")
    expect(quick_dialog.locator('.series-scorecard')).to_contain_text(alternate['name'])
    advance=quick_dialog.get_by_role('button',name='다음 연전 진행')
    expect(advance).to_be_in_viewport(ratio=1)
    revision=alternate['revision']
    alternate=submit(quick,advance)
    assert alternate['day']==5 and alternate['revision']==revision+1
    expect(quick_dialog).to_contain_text('3–5경기')
    quick.reload()
    expect(quick.locator('#season .club-banner')).to_contain_text('5 / 144경기')
    alternate=submit(quick,quick.get_by_role('button',name='다음 25경기 진행'))
    assert alternate['day']==30 and alternate['event']['from']==1
    expect(quick_dialog.get_by_role('heading',name='30경기 결과')).to_be_visible()
    quick_dialog.get_by_role('button',name='콜업',exact=False).click()
    expect(quick.get_by_role('heading',name='2군 콜업')).to_be_visible()
    quick.get_by_role('tab',name='시즌',exact=True).click()
    expect(quick.get_by_text('제안 마감 · 다음 구간 시작 전')).to_be_visible()
    for day in (60,90,120,144):
        alternate=submit(quick,quick.locator('#advance-season'))
        assert alternate['day']==day
        no_overflow(quick)
        if day<144:
            expect(quick_dialog.get_by_role('heading',name='30경기 결과')).to_be_visible()
            quick_dialog.get_by_role('button',name='확인',exact=True).click()
    assert alternate['team'] not in alternate['postseason']['seeds'] and not alternate['club_story']['moves']
    expect(quick_dialog.get_by_role('heading',name='시즌 성적표')).to_be_visible()
    quick_dialog.get_by_role('button',name='성적표 자세히 보기').click()
    expect(quick.locator('.season-story')).to_be_visible()
    expect(quick.locator('.season-recap')).to_contain_text('포스트시즌 미진출')
    quick.reload()
    expect(quick.get_by_role('heading',name='시즌 성적표')).to_be_visible()

    academy_page=browser.new_page(viewport={'width':320,'height':780})
    academy_page.on('pageerror',lambda error:errors.append(str(error)))
    academy_page.goto(base+'/manager')
    academy_page.get_by_role('radio',name='타이거즈').check()
    with patch('baseball_lab.experiments.manager.store.secrets.randbits',return_value=41):
        submit(academy_page,academy_page.get_by_role('button',name='선수 선발 시작'))
    project=submit(academy_page,academy_page.get_by_role('button',name='남은 선수 빠르게 선발'))
    academy_page.get_by_role('button',name='덕아웃 · 육성 선수 영입').click()
    prospect=project['dugout']['choices'][-1]
    dugout=academy_page.get_by_role('tabpanel',name='덕아웃')
    expect(dugout.locator('.scout-card')).to_have_count(3)
    no_overflow(academy_page)
    project=submit(academy_page,dugout.get_by_role('button',name=prospect['name']+' 영입'))
    form=dugout.locator('#dugout-form')
    form.get_by_label('출전 자리').select_option('지명타자')
    form.get_by_label('출전 빈도').select_option('series')
    submit(academy_page,form.get_by_role('button',name='기용 계획 적용'))
    academy_page.get_by_role('tab',name='시즌',exact=True).click()
    project=submit(academy_page,academy_page.get_by_role('button',name='개막 2연전'))
    assert [g['day'] for g in project['results'] if g.get('academy_start')]==[1]
    academy_page.reload()
    academy_page.get_by_role('tab',name='덕아웃').click()
    expect(dugout.locator('.dugout-hero')).to_contain_text('1선발')
    form.get_by_label('출전 빈도').select_option('daily')
    submit(academy_page,form.get_by_role('button',name='기용 계획 적용'))
    academy_page.get_by_role('tab',name='시즌',exact=True).click()
    submit(academy_page,academy_page.get_by_role('button',name='다음 28경기 진행'))
    academy_dialog=academy_page.get_by_role('dialog')
    expect(academy_dialog.locator('[data-breakthrough=true]')).to_contain_text('한계 돌파')
    offer=academy_dialog.get_by_role('region',name='유망주의 출전 요청')
    expect(offer).to_contain_text(prospect['name'])
    assert offer.evaluate('(el) => el.scrollWidth <= el.clientWidth')
    project=submit(academy_page,offer.get_by_role('button',name='선발 기회 약속',exact=False))
    expect(offer).to_be_focused()
    expect(offer).to_contain_text('0 / 72타석')
    assert project['season_events'][0]['choice']=='field'
    academy_dialog.get_by_role('button',name='육성 선수 확인').click()
    project=submit(academy_page,dugout.get_by_role('button',name='지명타자 주전으로 승격'))
    assert project['roster']['지명타자']['id']==prospect['id']
    academy_page.reload()
    overview=academy_page.get_by_role('tabpanel',name='시즌')
    expect(overview.get_by_role('region',name='유망주의 출전 요청')).to_contain_text('0 / 72타석')
    selected={'mentor'}
    for day in (60,90,120,144):
        project=submit(academy_page,overview.locator('#advance-season'))
        assert project['day']==day
        if day==60:
            expect(academy_dialog.get_by_text('육성 약속 달성',exact=False)).to_be_visible()
            assert project['season_events'][0]['result']['n']>=72
        pending=next((item for item in project['season_events'] if item['status']=='offered'),None)
        if pending:
            kind=pending['kind']
            choice={'slump':'patient','record':'chase'}[kind]
            selected.add(kind)
            project=submit(academy_page,academy_dialog.locator(f'[data-season-choice="{choice}"]'))
        if day<144:
            academy_dialog.get_by_role('button',name='확인',exact=True).click()
    assert selected=={'mentor','record','slump'}
    if project['postseason']['next']:
        academy_dialog.get_by_role('button',name='포스트시즌 대진').click()
        project=submit(academy_page,academy_page.locator('#advance-playoff'))
        while project['postseason']['next']:
            project=submit(academy_page,academy_dialog.get_by_role('button',name='다음 경기 진행',exact=True))
    academy_page.reload()
    recap=academy_page.get_by_role('tabpanel',name='시즌 성적표')
    expect(recap.get_by_role('heading',name='시즌 성취와 선택')).to_be_visible()
    expect(recap.get_by_text('육성 약속 달성',exact=False)).to_be_visible()
    expect(recap.get_by_text('개인 기록 달성',exact=False)).to_be_visible()
    no_overflow(academy_page)
    assert not errors,errors
    browser.close()
    print(f'PASS: draft-to-opening {manual_opening:.1f}s / {quick_opening:.1f}s, all 30-game popups, growth, {playoff_games} playoff games from one popup, three season event choices and rewards through recap, retry/replay/reopen, keyboard/mobile')
