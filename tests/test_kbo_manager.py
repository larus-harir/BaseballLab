from collections import Counter
from copy import deepcopy
from itertools import groupby
import json
from random import Random

import pytest

from baseball_lab.experiments.manager import academy, development, moments, positions, postseason, presentation, records, season, season_events, skills, transactions
from baseball_lab.experiments.manager.store import ManagerStore, apply, configured_teams, new_season, roster_event, visible


def test_kbo_schedule_uses_consecutive_series_and_balanced_venues():
    schedule=season.schedule(41)
    calendar=transactions.calendar()
    assert len(schedule)==len(calendar)==144
    venues=Counter(fixture for day in schedule for fixture in day)
    assert len(venues)==90 and set(venues.values())=={8}
    assert all(len(day)==5 and {t for fixture in day for t in fixture}==set(season.TEAMS) for day in schedule)
    assert schedule[0]==schedule[1] and schedule[2]==schedule[3]==schedule[4]
    assert schedule[1]!=schedule[2] and calendar[2].weekday()==1
    for team in season.TEAMS:
        matchups=[next(pair for pair in fixtures if team in pair) for fixtures in schedule]
        offset=0
        for _,group in groupby(matchups):
            size=len(list(group))
            assert size in {2,3}
            assert (calendar[offset+size-1]-calendar[offset]).days==size-1
            assert [season.series_game(day) for day in range(offset+1,offset+size+1)]==[
                (size,game) for game in range(1,size+1)]
            offset+=size
        assert max(len(list(run)) for _,run in groupby(matchups,key=lambda pair:team==pair[1]))<=6


def test_started_seasons_with_the_original_schedule_keep_their_fixtures():
    state=new_season('KIA','지난 구단')
    state['seed']=41
    apply(state,'quick_draft',{})
    del state['series_schedule']
    assert visible(state)['upcoming'][0]['series_size']==2  # Never started.

    state['series_schedule']=False
    apply(state,'advance',{})
    del state['series_schedule']
    original=visible(state)['upcoming']
    assert 'series_size' not in original[0]
    assert visible(state)['series_next']==0
    assert original[0]['opponent']!=original[1]['opponent']
    past=list(state['results'])
    apply(state,'advance',{})
    assert state['series_schedule'] is False and state['results'][:30]==past
    assert [(g['opponent'],g['home']) for g in original]==[
        (g['opponent'],g['home']) for g in state['results'][30:33]]


def test_series_and_quick_advance_keep_checkpoint_results_identical_after_reload():
    quick=new_season('KIA','연전 검증');quick['seed']=41
    apply(quick,'quick_draft',{})
    split=deepcopy(quick)
    apply(split,'series',{})
    assert split['day']==2 and visible(split)['next']==28 and split['event'] is None
    split=json.loads(json.dumps(split))
    while split['day']<30:apply(split,'series',{})
    apply(quick,'advance',{})
    assert split==quick and split['event']['from']==1
    eligible=next(p for p in visible(split)['roster_event']['reserves'] if p['trial_available'])
    for save in (quick,split):
        apply(save,'callup',{'slot':'지명타자','player':eligible['id'],'trial':True})
        assert visible(save)['trial_progress']['pa']==0
    apply(split,'series',{})
    assert split['day']==32 and not visible(split)['roster_event']
    assert split['club_story']['trial']['status']=='active'
    trial=visible(split)['trial_progress']
    assert trial['pa']==split['stats'][eligible['id']]['n'] and trial['pa']>0
    assert trial['order']==split['batting'].index('지명타자')+1
    apply(split,'advance',{})
    apply(quick,'advance',{})
    assert split==quick and split['event']['from']==31
    assert visible(split)['trial_progress'] is None


def test_academy_gives_real_starts_and_can_promote_without_changing_batch_results(monkeypatch):
    base=new_season('KIA','육성 검증',version=1);base['seed']=41
    apply(base,'quick_draft',{})
    choices=visible(base)['dugout']['choices']
    assert {p['path']['name'] for p in choices}=={'빠른 적응','장타 유망주','돌파 후보'}
    assert all(p['age']<=24 for p in choices)
    player=choices[-1]['id']
    signed=deepcopy(base)
    apply(signed,'academy_sign',{'player':player})
    with pytest.raises(ValueError,match='성장'):
        apply(signed,'academy_promote',{})
    with pytest.raises(ValueError,match='자리를'):
        apply(signed,'academy_plan',{'slot':'선발 1','mode':'daily'})
    assert signed['academy']['mode']=='bench'
    benched,rotated,daily=(deepcopy(signed) for _ in range(3))
    apply(base,'advance',{})
    apply(benched,'advance',{})
    assert base['results']==benched['results'] and base['standings']==benched['standings']
    assert player not in benched['stats'] and not benched['academy']['events']
    apply(rotated,'academy_plan',{'slot':'지명타자','mode':'series'})
    apply(rotated,'advance',{})
    expected=[day for day in range(1,31) if season.series_game(day)[1]==1]
    assert [g['day'] for g in rotated['results'] if 'academy_start' in g]==expected
    assert rotated['academy']['starts']==len(expected)
    apply(daily,'academy_plan',{'slot':'지명타자','mode':'daily'})
    split=deepcopy(daily)
    apply(daily,'advance',{})
    apply(split,'series',{})
    split=json.loads(json.dumps(split))
    while split['day']<30:apply(split,'series',{})
    assert split==daily and daily['academy']['starts']==30
    assert daily['results']!=base['results'] and daily['academy']['events'][-1]['kind']=='breakthrough'
    assert daily['academy']['events'][-1]['pa']>=choices[-1]['path']['second']
    applied=[]
    transfer=development.improve_batting
    def observe(rates, bonus):
        applied.append(bonus)
        return transfer(rates,bonus)
    monkeypatch.setattr(development,'improve_batting',observe)
    incumbent=daily['roster']['지명타자']
    before=daily['stats'].get(incumbent)
    apply(daily,'academy_promote',{})
    assert daily['roster']['지명타자']==player and daily['stats'].get(incumbent)==before
    apply(daily,'series',{})
    assert ('hit_other',.014) in applied and daily['academy']['starts']>30
    assert daily['club_story']['moves'][-1]['kind']=='주전 승격'


def test_academy_plateau_does_not_redraw_after_reload():
    state=new_season('KIA','육성 한계 검증',version=1);state['seed']=43
    state.pop('manager_version')
    apply(state,'quick_draft',{})
    player=visible(state)['dugout']['choices'][-1]['id']
    apply(state,'academy_sign',{'player':player})
    apply(state,'academy_plan',{'slot':'지명타자','mode':'daily'})
    apply(state,'advance',{})
    saved=json.loads(json.dumps(state))
    events=saved['academy']['events'].copy()
    assert events[-1]['kind']=='plateau'
    apply(saved,'advance',{})
    assert saved['academy']['events']==events
    assert academy.bonuses(saved)=={player:('hit_other',.004)}


def test_season_choice_uses_real_games_and_persists_after_reload():
    state = new_season('KIA', '감독 선택'); state['seed'] = 41
    apply(state, 'quick_draft', {})
    player = visible(state)['dugout']['choices'][-1]['id']
    apply(state, 'academy_sign', {'player': player})
    apply(state, 'academy_plan', {'slot': '지명타자', 'mode': 'daily'})
    apply(state, 'advance', {})
    event = season_events.pending(state)
    assert event['kind'] == 'mentor'
    with pytest.raises(ValueError, match='결정 시간'):
        apply(state, 'event_choice', {'day': 29, 'choice': 'field'})
    with pytest.raises(ValueError, match='선택지'):
        apply(state, 'event_choice', {'day': 30, 'choice': 'power'})
    support, missed, ignored = (deepcopy(state) for _ in range(3))
    apply(state, 'event_choice', {'day': 30, 'choice': 'field'})
    with pytest.raises(ValueError, match='결정 시간'):
        apply(state, 'event_choice', {'day': 30, 'choice': 'field'})
    resumed = json.loads(json.dumps(state))
    apply(missed, 'event_choice', {'day': 30, 'choice': 'field'})
    apply(missed, 'academy_plan', {'slot': '지명타자', 'mode': 'bench'})
    apply(support, 'event_choice', {'day': 30, 'choice': 'support'})
    assert season_events.tactics(support, 31) == {event['partner']: (season_events.SUPPORT,)}
    assert season_events.tactics(support, 46) == {}
    for save in (state, support, missed, ignored):
        apply(save, 'advance', {})
    while resumed['day'] < 60:
        apply(resumed, 'series', {})
    assert resumed == state
    earned = state['season_events'][0]
    assert earned['reward'] == 'mentor' and earned['result']['n'] >= earned['goal']
    assert earned['resolved_day'] < 60
    assert season_events.tactics(state, 61, postseason=True) == {player: (season_events.MENTOR['contact'],)}
    assert not missed['season_events'][0]['reward'] and missed['season_events'][0]['result']['n'] == 0
    assert support['season_events'][0]['resolved_day'] == 45
    assert ignored['season_events'][0]['status'] == 'skipped'
    assert state['results'][30:] != support['results'][30:] != ignored['results'][30:]
    assert set(visible(state)['season_events'][0]).isdisjoint({'tactic', 'before'})


def test_stat_events_read_the_scorebook_and_keep_their_fixed_effect_windows():
    state = new_season('KIA', '기록 검증', version=1)
    apply(state, 'quick_draft', {})
    player = state['roster'][state['batting'][0]]
    state['day'] = 60
    state['stats'][player] = {'n': 245, 'home_run': 18}
    season_events.offer(state, {})
    assert season_events.pending(state)['goal'] == 20
    season_events.accept(state, 60, 'chase')
    state['stats'][player]['home_run'] += 2
    state['stats'][player]['n'] += 3
    season_events.settle(state, 61)
    event = state['season_events'][0]
    assert event['reward'] == 'record' and event['result']['total'] == 20
    assert season_events.tactics(state, 68)[player] == (('other', 'home_run', .004),)
    assert season_events.tactics(state, 69) == {}
    assert season_events.tactics(state, 62, postseason=True) == {}
    state['day'] = 90
    before = deepcopy(state['stats'])
    state['stats'][player]['n'] += 70
    season_events.offer(state, before)
    assert season_events.pending(state)['kind'] == 'slump'
    for choice, sources in season_events.ADJUSTMENTS.items():
        trial = deepcopy(state)
        season_events.accept(trial, 90, choice)
        assert season_events.tactics(trial, 102) == {player: (sources,)}
        assert season_events.tactics(trial, 103) == {}
        rates = {'hit_other': .20, 'walk': .05, 'home_run': .03, 'other': .72}
        altered = development.shift(rates, *sources)
        source, target, _ = sources
        assert altered[source] < rates[source] and altered[target] > rates[target]
        assert min(altered.values()) >= 0 and sum(altered.values()) == pytest.approx(1)


def test_race_turn_comes_from_a_complete_series_and_survives_mixed_pacing():
    fast=new_season('삼성','연전 검증');fast['seed']=41
    apply(fast,'quick_draft',{})
    for _ in range(3):apply(fast,'advance',{})
    slow=deepcopy(fast)
    apply(fast,'advance',{})
    while slow['day']<120:apply(slow,'series',{})
    assert fast==slow
    turn=slow['club_story']['race_turn']
    assert turn=={'from':99,'to':101,'before':6,'after':4,'entered':True}
    games=slow['results'][98:101]
    assert len({(g['opponent'],g['home']) for g in games})==1
    assert len(games)==3 and all(g['innings'] for g in games)


def test_scouting_uses_stable_fictional_names_and_ordered_grades():
    profiles,_,_,pools,_=season.league()
    names=presentation.names(41)
    assert len(set(names.values()))==sum(p['year']==season.YEAR for p in profiles.values())
    assert not set(names.values()) & {p['name'] for p in profiles.values()}
    assert presentation.names(42)!=names
    assert presentation.names(41,True)!=names
    for role,trait in (('pitcher','control'),('batter','power')):
        candidates=[profiles[key] for key in pools[role]]
        candidates.sort(key=lambda p:presentation.trait_score(trait,p,p['rates']))
        assert presentation.grade(trait,candidates[0],candidates[0]['rates'])=='D'
        assert presentation.grade(trait,candidates[-1],candidates[-1]['rates'])=='S'
        for profile in candidates:
            _,options=presentation.scouting(profile,'')
            for option in options:
                assert 'SABCD'.index(option['after'])<='SABCD'.index(option['before'])


def test_focused_training_improves_target_without_weakening_other_skills():
    profiles,_,reference,pools,_=season.league()
    batter,pitcher=(profiles[pools[role][0]] for role in ('batter','pitcher'))
    base=season.matchup_rates(batter,pitcher,reference)
    for profile in (batter,pitcher):
        role=profile['role']
        for focus,(event,direction,_) in season.TRAINING[role].items():
            adjusted=season.adjusted(profile,focus)
            elite=max((profiles[key] for key in pools[role]),key=lambda p:direction*p['rates'][event])
            assert direction*(season.adjusted(elite,focus)[event]-elite['rates'][event])>0
            assert direction*(adjusted[event]-profile['rates'][event])>0
            focus_args={'batting_focus' if role=='batter' else 'pitching_focus':focus}
            trained=season.matchup_rates(batter,pitcher,reference,**focus_args)
            assert sum(trained.values())==pytest.approx(1.) and min(trained.values())>=0
            assert direction*(trained[event]-base[event])>0
            for trait in season.TRAINING[role]:
                assert presentation.trait_score(trait,profile,adjusted)>=presentation.trait_score(trait,profile,profile['rates'])
                assert presentation.trait_score(trait,profile,trained)>=presentation.trait_score(trait,profile,base)


def test_wild_card_advantage_and_korean_series_home_order():
    ladder={'seeds':list(season.TEAMS)[:5],'rounds':[],'champion':None}
    wildcard=postseason.next_series(ladder)
    away,home=postseason.current_teams(wildcard)
    assert (away,home)==tuple(reversed(ladder['seeds'][3:5]))
    assert postseason.conditions(wildcard,home)==['다음 라운드 진출','시리즈 계속','다음 라운드 진출']
    assert postseason.conditions(wildcard,away)==['시리즈 계속','탈락','탈락']
    postseason.finish_game(wildcard,{'away':away,'home':home,'a':3,'h':2})
    assert wildcard['winner'] is None
    postseason.finish_game(wildcard,{'away':away,'home':home,'a':1,'h':1})
    assert wildcard['winner']==home
    wildcard=postseason.next_series(ladder)
    for _ in range(2):postseason.finish_game(wildcard,{'away':away,'home':home,'a':3,'h':2})
    assert wildcard['winner']==away
    final={'stage':3,'high':home,'low':away,'games':[]}
    for host in (home,home,away,away,away,home,home):
        assert postseason.current_teams(final)[1]==host
        final['games'].append({'home':host,'a':2,'h':2 if len(final['games'])==2 else 1})
    assert postseason.current_teams(final)[1]==away  # Replay at the drawn game's venue.


def test_playoff_replay_preserves_score_and_runner_states_and_uses_no_random_draws():
    state=new_season('KIA','연습 구단');state['seed']=41
    apply(state,'quick_draft',{})
    teams=configured_teams(state)
    away,home=teams['LG'],teams['KIA']
    found=set()
    for seed in (0,1,41):
        before={};after={};plain=[];animated=[];ledger=[]
        args=(away,home,seed,1)
        expected=season.play(*args,{},before,innings=plain,scorebook=True,max_innings=15)
        result=season.play(*args,{},after,innings=animated,scorebook=True,max_innings=15,ledger=ledger)
        assert (expected,plain,before)==(result,animated,after)
        selected=moments.highlights(ledger)
        assert len(selected)<=8 and tuple(selected[-1]['after'][:2])==expected
        assert tuple(sum(frame[i] or 0 for frame in plain) for i in (0,1))==expected
        for previous,current in zip(ledger,ledger[1:]):
            assert previous['after'][:2]==current['before'][:2]
            if (previous['inning'],previous['side'])==(current['inning'],current['side']):
                assert previous['after']==current['before']
        for scene in selected:
            raw=ledger[scene['order']-1]
            assert all(scene[key]==value for key,value in raw.items())
            assert all(0<=snap[2]<=3 and 0<=snap[3]<=7 for snap in (scene['before'],scene['after']))
            found.add(scene['label'])
            if scene['label']=='끝내기':assert scene==selected[-1] and expected[1]>expected[0]
        if len(plain)>9:found.add('연장')
    assert {'끝내기','연장','동점','역전'}<=found


def test_scoreless_playoff_replay_retains_the_last_real_out(monkeypatch):
    state=new_season('KIA','연습 구단')
    apply(state,'quick_draft',{})
    teams=configured_teams(state)
    # MOCK_TEST_ONLY: make every plate appearance an out to exercise a rare draw.
    monkeypatch.setattr(season,'matchup_rates',lambda *args:{'other':1.,'hit_other':0.})
    ledger=[]
    assert season.play(teams['LG'],teams['KIA'],41,1,{}, {},max_innings=15,ledger=ledger)==(0,0)
    final=moments.highlights(ledger)[-1]
    assert (final['inning'],final['side'],final['after'],final['label'])==(15,1,[0,0,3,0],'경기 종료')


def test_callup_trial_rewards_actual_plate_appearances_once_and_applies_selected_skill(monkeypatch):
    state=new_season('KIA','연습 구단');state['seed']=41
    apply(state,'quick_draft',{})
    apply(state,'advance',{})
    player=next(p for p in visible(state)['roster_event']['reserves'] if p['trial_available'])
    request={'slot':'지명타자','player':player['id']}
    untouched=deepcopy(state);normal=deepcopy(state);removed=deepcopy(state);power=deepcopy(state)
    with pytest.raises(ValueError,match='육성 방향'):
        apply(power,'callup',{**request,'trial':True,'growth_focus':'unknown'})
    assert power==state
    apply(state,'callup',{**request,'trial':True})
    apply(power,'callup',{**request,'trial':True,'growth_focus':'power'})
    apply(normal,'callup',request)
    trial=state['club_story']['trial']
    assert trial['status']=='active' and trial['from']==31 and trial['to']==60
    with pytest.raises(ValueError,match='콜업'):apply(state,'callup',{**request,'trial':True})
    for candidate in (state,power,normal,untouched):apply(candidate,'advance',{})
    assert state['results']==power['results']==normal['results']
    assert state['stats']==power['stats']==normal['stats']
    assert player['id'] not in untouched['roster'].values()
    assert trial['status']=='earned' and trial['pa']==state['stats'][player['id']]['n']>=trial['target']
    assert power['event']['growth']['skill']=='power'
    assert development.finish_trial(state) is None
    assert all(not p['trial_available'] for p in visible(state)['roster_event']['reserves'])
    with pytest.raises(ValueError,match='성장 기회'):
        candidate=next(p for p in visible(state)['roster_event']['reserves'] if p['role']=='batter')
        apply(state,'callup',{'slot':'지명타자','player':candidate['id'],'trial':True})
    apply(removed,'callup',{**request,'trial':True})
    removed['day']=60  # MOCK_TEST_ONLY: the candidate never entered any game.
    assert development.finish_trial(removed)['status']=='missed'
    assert not development.improved_hitters(removed)
    original=development.improve_batting
    applied=[]
    def record_effect(rates,skill):
        changed=original(rates,skill)
        event,cap=development.BONUSES[skill]
        assert 0<changed[event]-rates[event]<=cap+1e-12
        applied.append(skill)
        assert sum(changed.values())==pytest.approx(1.)
        assert all(changed[key]==rates[key] for key in rates if key not in (event,'other'))
        return changed
    monkeypatch.setattr(development,'improve_batting',record_effect)
    apply(normal,'advance',{})
    assert applied==[]
    del trial['skill']  # Older saves recorded only contact trials.
    apply(state,'advance',{})
    assert set(applied)=={'contact'}
    applied.clear()
    apply(power,'advance',{})
    assert set(applied)=={'power'}


def test_postseason_skips_cpu_rounds_and_stops_after_one_user_game(monkeypatch):
    teams=list(season.TEAMS)[:5]
    bracket={'seeds':teams,'rounds':[],'champion':None,'stats':{}}
    monkeypatch.setattr(season,'play',lambda *args,**kwargs:(1,3))
    rosters={team:None for team in teams}
    mine=teams[1]
    postseason.play_to_next_user_game(bracket,rosters,41,mine,None)
    assert [r['winner'] for r in bracket['rounds']]==[teams[3],teams[2]]
    assert postseason.next_series(bracket)['high']==mine
    postseason.play_to_next_user_game(bracket,rosters,41,mine,None,play_user=True)
    assert len(bracket['rounds'][-1]['games'])==1
    assert bracket['champion'] is None
    postseason.play_to_next_user_game(bracket,rosters,41,'no-user-team',None)
    assert bracket['champion']==teams[0]


def test_fielding_and_speed_change_only_eligible_plays():
    event,net=skills.field_contact('single',1.,.5,Random(31))
    assert (event,net)==('other',1)
    assert skills.field_contact('other',0.,.5,Random(31))==('single',-1)
    for event in ('home_run','strikeout','walk','double','triple','hbp'):
        assert skills.field_contact(event,1.,.5,Random(31))==(event,0)
    world=season.movement_world()
    slow=Random(42);fast=Random(42)
    count=lambda rating,rng:sum(skills.advance(world,0,1,'single',rating,rng)==(0,5,0) for _ in range(1000))
    assert count(1.,fast)>count(0.,slow)
    assert skills.advance(world,0,0,'single',1.,Random(41))==world.advance(0,0,'single',Random(41))
    assert skills.run_expectancy()[0]>skills.run_expectancy()[8]>skills.run_expectancy()[16]>0


def test_classic_appears_at_most_once_in_a_small_share_of_seasons():
    draws=[transactions.classic_draw(seed,True) for seed in range(200)]
    assert 75 < sum(player is not None for _,player in draws) < 115
    assert all(place in (*transactions.CHECKPOINTS,*season.SLOTS) for place,player in draws if player)
    assert any(place in season.SLOTS for place,player in draws if player)
    profiles=season.league()[0]
    seed,day,key=next((seed,day,player) for seed,(day,player) in enumerate(draws)
                      if day in transactions.CHECKPOINTS and player and profiles[player]['name']=='강정호')
    state=new_season('KIA','테스트 구단');state['seed']=seed
    apply(state,'quick_draft',{})
    state['day']=day;state['event']={'roster_event':transactions.prepare(state)}
    player=next(p for p in roster_event(state)['reserves'] if p['classic_year'])
    assert player['name']=='2014 강정호' and player['age']==27
    assert profiles[key]['events']['home_run']==40
    apply(state,'callup',{'slot':'유격수','player':key})
    assert state['roster']['유격수']==key and not roster_event(state)['reserves']
    seed,slot,key=next((seed,slot,player) for seed,(slot,player) in enumerate(draws) if slot in season.SLOTS)
    state=new_season('KIA','테스트 구단');state['seed']=seed
    rare=[(s,p) for s in season.SLOTS for p,_ in transactions.draft_choices(state,s) if p==key]
    assert rare==[(slot,key)]
    apply(state,'draft_slot',{'slot':slot})
    classic=next(p for p in visible(state)['choices'] if p['id']==key)
    assert classic['position']==profiles[key]['position'] and classic['classic_year']
    apply(state,'draft',{'player':key})
    for checkpoint in transactions.CHECKPOINTS:
        state['day']=checkpoint
        assert key not in transactions.reserves(state)


def test_positional_fit_is_used_in_the_game_and_awards_follow_innings():
    state=new_season('KIA','테스트 구단');state['seed']=41
    apply(state,'quick_draft',{})
    before=visible(state)
    hitter=next(p for slot,p in before['roster'].items() if slot in positions.FIELD and p['secondary'])
    primary=hitter['position'];secondary=hitter['secondary'][0]
    unfamiliar=next(p for p in positions.FIELD if p not in (primary,secondary))
    assert hitter['field_grades'][primary]['fit']=='주 포지션'
    order=[state['roster'][s] for s in state['batting']]
    apply(state,'advance',{})
    # Older saves recorded only the total; keep assigning those innings to the original slot.
    old_outs=state['stats'][hitter['id']].pop(f'field_outs:{primary}')
    del state['player_positions'][hitter['id']]
    apply(state,'field_swap',{'first':primary,'second':secondary})
    fit=next(f for slot,key,f in configured_teams(state)[state['team']][4] if key==hitter['id'])
    assert fit==positions.FACTORS['겸업']
    apply(state,'field_swap',{'first':secondary,'second':unfamiliar})
    fit=next(f for slot,key,f in configured_teams(state)[state['team']][4] if key==hitter['id'])
    assert fit<positions.FACTORS['겸업']
    assert [state['roster'][s] for s in state['batting']]==order
    assert visible(state)['roster'][unfamiliar]['field_grades'][unfamiliar]['fit']=='낯선 포지션'
    apply(state,'advance',{})
    apply(state,'field_swap',{'first':unfamiliar,'second':primary})
    apply(state,'advance',{})
    stats=state['stats'][hitter['id']]
    assert stats[f'field_outs:{unfamiliar}']>0 and stats[f'field_outs:{primary}']>0
    assert stats['field_outs']==old_outs+stats[f'field_outs:{unfamiliar}']+stats[f'field_outs:{primary}']
    row=next(p for p in records.league_rows(state) if p['id']==hitter['id'] and p['mine'])
    assert row['roles'][primary]==old_outs+stats[f'field_outs:{primary}']
    player={'role':'batter','slot':unfamiliar,'roles':Counter({primary:2200,unfamiliar:400}), 'dh_pa':12}
    label='외야수' if primary in records.OUTFIELD else primary
    assert records.glove_position(player,False,True)==label


def test_batter_callup_can_replace_dh_and_keeps_primary_position():
    state=new_season('KIA','테스트 구단');state['seed']=41
    apply(state,'quick_draft',{})
    dh=state['roster']['지명타자']
    order=state['batting'].copy()
    apply(state,'advance',{})
    reserves=roster_event(state)['reserves']
    pitcher=next(p for p in reserves if p['role']=='pitcher')
    with pytest.raises(ValueError,match='주 포지션'):
        apply(state,'callup',{'slot':'지명타자','player':pitcher['id']})
    batter=next(p for p in reserves if p['role']=='batter')
    assert batter['slots']==[batter['position'],'지명타자']
    apply(state,'callup',{'slot':'지명타자','player':batter['id']})
    assert state['roster']['지명타자']==batter['id'] and dh not in state['roster'].values()
    assert state['player_positions'][batter['id']]==batter['position'] and state['batting']==order


def test_draft_changes_probabilities_and_real_season_can_finish_after_a_reload(tmp_path):
    store=ManagerStore(tmp_path)
    view=store.change({'action':'create','team':'KIA','name':'연습 구단'})
    assert view['replaced']=='타이거즈'
    assert view['upcoming']==[]

    def change(action,**payload):
        nonlocal view
        view=store.change({'action':action,'id':view['id'],'revision':view['revision'],**payload})

    change('draft_slot',slot='지명타자')
    assert view['draft']=='지명타자' and len({p['position'] for p in view['choices']})==3
    assert all(p['position'] in positions.FIELD and p['role']=='batter' for p in view['choices'])
    while view['draft']:
        candidate=view['choices'][0]
        slot=view['draft']
        training=next(iter(candidate['training']),None) if view['focus_used']==0 else None
        change('draft',player=candidate['id'],focus=training['id'] if training else '')
        assert view['roster'][slot]['name']==candidate['name']
        assert view['roster'][slot]['position']==candidate['position']
        assert 'rates' not in candidate and all(a['grade'] in 'SABCD' for a in candidate['abilities'])
    assert len(view['roster'])==16 and len({p['id'] for p in view['roster'].values()})==16
    assert view['focus_used']==1
    p=next(p for p in view['roster'].values() if p['focus'])
    profile=season.league()[0][p['id']]
    before=profile['rates'];after=season.adjusted(profile,p['focus'])
    assert before!=after and sum(after.values())==pytest.approx(1.)
    key=view['id'];revision=view['revision']
    opening=view['upcoming']
    assert [game['date'] for game in opening]==[date.isoformat() for date in transactions.calendar()[:3]]
    assert [game['starter'] for game in opening]==[view['roster'][slot]['name'] for slot in view['rotation'][:3]]
    assert [(game['series_size'],game['series_game']) for game in opening]==[(2,1),(2,2),(3,1)]
    change('advance')
    assert view['day']==30 and len(view['roster_event']['reserves'])==3
    assert [{k:game[k] for k in ('day','opponent','home')} for game in opening]==[
        {k:game[k] for k in ('day','opponent','home')} for game in view['results'][:3]]
    assert len({p['position'] for p in view['roster_event']['reserves']})==3
    assert len(view['event']['highlights'])==4
    assert len(view['standings'])==10 and {r['games'] for r in view['standings']}=={30}
    assert {r['name'] for r in view['standings']}==(set(season.TEAMS.values())-{'타이거즈'})|{'연습 구단'}
    assert sum(r['w'] for r in view['standings'])==sum(r['l'] for r in view['standings'])
    assert sum(p['stats']['n'] for p in view['roster'].values() if p['role']=='batter')>100
    with pytest.raises(ValueError,match='새로고침'):
        store.change({'action':'advance','id':key,'revision':revision})
    order=list(reversed(view['batting']))
    rotation=view['rotation']
    change('lineup',batting=order,rotation=[rotation[1],rotation[0],*rotation[2:]])
    assert view['upcoming'][0]['day']==31
    assert view['upcoming'][0]['starter']==view['roster'][rotation[1]]['name']
    proposal=view['roster_event']['proposal']
    assert proposal['out']['abilities']==view['roster'][proposal['slot']]['abilities']
    raw=json.loads((tmp_path/'outputs'/'manager'/f'{key}.json').read_text(encoding='utf-8'))
    offer=raw['event']['roster_event']['offer']
    change('trade')
    assert view['roster_event']['proposal']['completed']
    assert view['roster'][proposal['slot']]['name']==proposal['in']['name']
    assert view['roster'][proposal['slot']]['age']==proposal['in']['age']
    with pytest.raises(ValueError,match='제안'):
        change('trade')
    reserve,slot=next((p,s) for p in view['roster_event']['reserves'] for s in p['slots'] if s!=proposal['slot'])
    released=view['roster'][slot]['id']
    wrong=next(s for s,p in view['roster'].items() if p['role']==reserve['role'] and s not in reserve['slots'])
    with pytest.raises(ValueError,match='주 포지션'):
        change('callup',slot=wrong,player=reserve['id'])
    change('callup',slot=slot,player=reserve['id'])
    assert view['roster'][slot]['id']==reserve['id'] and view['batting']==order and not view['roster_event']['reserves']
    # Existing season files used serial numbers as display names.
    file=tmp_path/'outputs'/'manager'/f'{key}.json'
    archived=json.loads(file.read_text(encoding='utf-8'))
    archived['names']={key:f'신인 {i:02d}' for i,key in enumerate(archived['names'],1)}
    file.write_text(json.dumps(archived),encoding='utf-8')
    store=ManagerStore(tmp_path)
    assert store.view(key)==view
    for expected in (60,90,120,144):
        previous_stats=json.loads(file.read_text(encoding='utf-8'))['stats']
        change('advance')
        assert view['day']==expected
        after_stats=json.loads(file.read_text(encoding='utf-8'))['stats']
        expected_rows=records.highlights(previous_stats,after_stats,True)
        assert [{k:v for k,v in row.items() if k!='name'} for row in view['event']['highlights']]==expected_rows
        if expected==120:
            assert not view['roster_event']['proposal'] and len(view['roster_event']['reserves'])==3
            with pytest.raises(ValueError,match='7월 31일'):
                change('trade')
    assert len(view['results'])==144 and view['next']==0 and view['upcoming']==[]
    assert sum(r['games'] for r in view['standings'])==1440
    players=view['league_players']
    assert {p['team'] for p in players}==set(season.TEAMS)
    transferred=[p for p in players if p['team']==view['team'] and p['id']==offer['in']]
    assert len(transferred)==1 and transferred[0]['stats']['n']>view['roster'][offer['slot']]['stats']['n']
    assert sum(p['stats']['r'] for p in players if p['role']=='batter')==sum(r['rf'] for r in view['standings'])
    assert sum(p['stats']['ra'] for p in players if p['role']=='pitcher')==sum(r['ra'] for r in view['standings'])
    assert sum(p['stats']['wins'] for p in players if p['role']=='pitcher')==sum(r['w'] for r in view['standings'])
    for game in view['results']:
        scored,allowed=(1,0) if game['home'] else (0,1)
        assert sum((inning[scored] or 0) for inning in game['innings'])==game['scored']
        assert sum((inning[allowed] or 0) for inning in game['innings'])==game['allowed']
    with pytest.raises(ValueError,match='끝났습니다'):
        change('advance')
    regular=view['standings']
    seeds=view['postseason']['seeds']
    for _ in range(50):
        upcoming=view['postseason']['next']
        if not upcoming:break
        assert view['team'] in upcoming['teams']
        previous=sum(len(series['games']) for series in view['postseason']['rounds']
                     if view['team'] in (series['high'],series['low']))
        last_stats=json.loads(file.read_text(encoding='utf-8'))['postseason']['stats']
        change('playoff')
        played=sum(len(series['games']) for series in view['postseason']['rounds']
                   if view['team'] in (series['high'],series['low']))
        assert played==previous+1
        current_stats=json.loads(file.read_text(encoding='utf-8'))['postseason']['stats']
        series=view['postseason']['rounds'][upcoming['stage']]
        game=series['games'][upcoming['number']-1]
        expected=records.highlights(last_stats,current_stats,True)
        assert len(expected)==4
        assert [{k:v for k,v in row.items() if k!='name'} for row in game['highlights']]==expected
    ps=view['postseason']
    assert ps['champion'] in seeds and not ps['next']
    assert [round['name'] for round in ps['rounds']]==['와일드카드','준플레이오프','플레이오프','한국시리즈']
    assert ps['rounds'][-1]['winner']==ps['champion'] and 4 in ps['rounds'][-1]['wins']
    assert all(new['low']==old['winner'] for old,new in zip(ps['rounds'],ps['rounds'][1:]))
    recap=view['season_report']
    assert released in {player['id'] for player in recap['players']}
    assert sum(player['stats']['n'] for player in recap['players'])>0
    assert recap['awards']['mvp']['team'] in season.TEAMS
    gloves=recap['awards']['gloves']
    assert len(gloves)==10 and sum(p['label']=='외야수' for p in gloves)==3
    assert {'타격왕','홈런왕','도루왕','탈삼진왕','다승왕','세이브왕','홀드왕'} <= {p['label'] for p in recap['awards']['titles']}
    assert view['standings']==regular and store.view(key)==view
    assert len(list((tmp_path/'outputs/manager').glob('*.json')))==1

    fresh=store.change({'action':'create','team':view['team'],'name':view['name']})
    other=store.change({'action':'quick_draft','id':fresh['id'],'revision':fresh['revision']})
    assert other['id']!=key and other['day']==0 and len(other['roster'])==16 and other['draft'] is None
    assert store.view(key)==view
    # Old saves can open a recap without introducing awards for unrecorded rivals.
    archived=json.loads(file.read_text(encoding='utf-8'))
    del archived['league_stats'],archived['player_slots'],archived['club_story']
    for series in archived['postseason']['rounds']:
        for game in series['games']:game.pop('scenes',None)
    file.write_text(json.dumps(archived),encoding='utf-8')
    old=store.view(key)
    assert old['season_report']['awards'] is None and old['club_story'] is None
    assert all('scenes' not in g for series in old['postseason']['rounds'] for g in series['games'])


def test_new_injury_rest_uses_an_actual_reserve_and_survives_mixed_pacing():
    state = new_season('KIA','임시 선발 검증'); state['seed'] = 41
    apply(state,'quick_draft',{})
    player = visible(state)['dugout']['choices'][0]['id']
    apply(state,'academy_sign',{'player':player})
    apply(state,'academy_plan',{'slot':'지명타자','mode':'daily'})
    apply(state,'advance',{})
    apply(state,'event_choice',{'day':30,'choice':'field'})
    apply(state,'advance',{})
    event = season_events.pending(state)
    assert event['kind']=='injury'
    injured, reserve = event['player'], event['reserve']
    regular_pa = state['stats'][injured]['n']
    managed, ignored = deepcopy(state), deepcopy(state)
    apply(state,'event_choice',{'day':60,'choice':'rest'})
    restored = json.loads(json.dumps(state))
    apply(managed,'event_choice',{'day':60,'choice':'managed'})
    assert season_events.tactics(managed,61)[injured]==(('hit_other','other',.012),)
    assert injured not in season_events.tactics(managed,67)
    while state['day']<66:
        apply(state,'series',{})
    assert state['stats'][reserve]['n']>0 and reserve not in state['roster'].values()
    assert sum(game['assignment']['out']==injured for game in state['results'][60:66])==6
    result=next(e for e in state['season_events'] if e['kind']=='injury')['result']
    assert result['rested']==6 and result['n']==0
    for save in (state,restored,managed,ignored):
        apply(save,'advance',{})
    assert state==restored and managed==ignored
    assert state['results'][60:]!=managed['results'][60:]
    assert state['stats'][injured]['n']>regular_pa


def test_scout_and_hidden_talent_progress_depends_on_real_play():
    state = new_season('삼성','특급 육성 검증'); state['seed'] = 14
    apply(state,'quick_draft',{})
    special = visible(state)['dugout']['choices'][-1]
    assert special['path']['rare'] and special['path']['potential']=='특급'
    apply(state,'academy_sign',{'player':special['id']})
    wait = deepcopy(state)
    active = visible(state)['dugout']['prospect']
    assert active['path']['gift'] is None and 'development' not in active
    apply(state,'academy_plan',{'slot':'지명타자','mode':'daily'})
    apply(state,'advance',{})
    apply(wait,'advance',{})
    player = visible(state)['dugout']['prospect']
    assert player['starts']==30 and player['level']==2 and player['path']['gift']=='승부사'
    assert wait['academy']['development']['points']==0 and not wait['academy']['events']
    assert season_events.tactics(state,31)[special['id']]==(('other','walk',.006,'close'),)
    assert sum(e['kind']=='discovery' for e in state['academy']['events'])==1


def test_position_trial_and_breakthrough_are_awarded_once_from_match_results():
    state = new_season('삼성','전향과 돌파 검증'); state['seed'] = 14
    apply(state,'quick_draft',{})
    player = visible(state)['dugout']['choices'][-1]['id']
    apply(state,'academy_sign',{'player':player})
    apply(state,'academy_plan',{'slot':'지명타자','mode':'daily'})
    apply(state,'advance',{})
    apply(state,'event_choice',{'day':30,'choice':'field'})
    apply(state,'advance',{})
    event = season_events.pending(state)
    assert event['kind']=='position'
    apply(state,'event_choice',{'day':60,'choice':'convert'})
    apply(state,'academy_promote',{})
    apply(state,'advance',{})
    assert event['reward']=='position' and event['result']['starts']==12
    assert event['position'] in visible(state)['dugout']['prospect']['card']['secondary']
    assert all(game['academy_start']['slot']==event['position'] for game in state['results'][60:72])
    assert state['stats'][player].get('field_outs:'+event['position'],0)>0
    apply(state,'event_choice',{'day':90,'choice':'attack'})
    apply(state,'advance',{})
    assert season_events.pending(state)['kind']=='awakening'
    apply(state,'event_choice',{'day':120,'choice':'push'})
    restored = json.loads(json.dumps(state))
    for save in (state,restored):
        apply(save,'advance',{})
    assert state==restored and academy.bonuses(state)[player]==('hit_other',.017)
    assert sum(item['kind']=='breakthrough' for item in state['academy']['events'])==1
    assert 'breakthrough' in {item['id'] for item in visible(state)['season_report']['medals']}
