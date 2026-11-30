from copy import deepcopy
from datetime import date
import json
from random import Random

import pytest

from baseball_lab.experiments.manager import dynasty, league_career as league, lifecycle as rules, season_events
from baseball_lab.experiments.manager.store import apply, new_season


def club():
    state=new_season('KT','MOCK_TEST_ONLY')
    state['seed']=22
    dynasty.start(state)
    league.enable(state)
    apply(state,'quick_draft',{})
    return state


def careers(state,age,entry,kind='school',military='done'):
    bio=rules.create_player(state,'MOCK_TEST_ONLY','KT','포수',
                            {'name':'MOCK_TEST_ONLY','age':age},nation='대한민국')
    bio.update(birth=2026-age,debut=2026-age+entry,entry_age=entry,education=kind,
               military=military,fa=0,posting=0,opening_credit=0,fragment=[0,0,0])
    return bio


def test_modern_registration_partial_fa_and_posting_are_separate():
    state=club()
    rookie=careers(state,19,19,military='due')
    assert not rules.eligibility(rookie,2026)['fa']
    assert not rules.eligibility(rookie,2026)['posting']
    rules.close_service(rookie,2026,144,104,0)
    assert (rookie['fa'],rookie['posting'])==(0,0)
    rules.close_service(rookie,2027,40,10,0)
    assert (rookie['fa'],rookie['posting'])==(1,0)
    rules.close_service(rookie,2028,145,0,0)
    assert (rookie['fa'],rookie['posting'])==(2,1)
    rules.close_service(rookie,2029,0,0,0)
    assert (rookie['fa'],rookie['posting'])==(2,1)
    college=careers(state,30,22,'college')
    college.update(fa=7,posting=7)
    assert rules.eligibility(college,2026)['fa']
    college['education']='school'
    assert not rules.eligibility(college,2026)['fa']
    assert rules.eligibility(college,2026)['posting']


def test_requalification_starts_after_exercise_and_contract_can_defer():
    state=club()
    bio=careers(state,33,19)
    bio.update(fa=9,posting=8,fa_reset=8,contract_end=2028)
    assert not rules.eligibility(bio,2026)['fa']
    assert rules.eligibility(bio,2026)['fa_need']==4
    bio['fa']=12
    assert rules.eligibility(bio,2027)['deferred']
    assert rules.eligibility(bio,2028)['fa']


def test_military_dates_and_defer_require_real_enrollment():
    state=club()
    bio=careers(state,22,20,'early','due')
    bio.update(graduate=2028,due_age=22)
    assert rules.can_defer(bio,2026)
    assert not rules.can_defer(bio,2027)
    bio['delays']=1
    assert not rules.can_defer(bio,2026)
    rules.enroll(bio,2026)
    assert not rules.eligibility(bio,2026)['fa'] and not rules.eligibility(bio,2026)['posting']
    assert date.fromisoformat(bio['ends'])==date(2028,5,15)
    assert not rules.service_status(bio,'2027-11-15') and bio['military']=='serving'
    rules.close_service(bio,2027,0,0,0)
    assert not rules.service_status(bio,'2028-05-14')
    assert rules.service_status(bio,'2028-05-15') and bio['military']=='done'
    assert not rules.military_due(bio,2028)
    assert bio['fa']==0 and bio['posting']==0
    veteran=careers(state,28,19,military='due')
    veteran.update(fa=8,posting=7,due_age=28)
    assert rules.eligibility(veteran,2026)['fa']
    rules.enroll(veteran,2026)
    assert not rules.eligibility(veteran,2026)['fa'] and not rules.eligibility(veteran,2026)['posting']
    for status in ('foreign','exempt','sports','done'):
        bio['military']=status
        assert not rules.military_due(bio,2028)


def test_posting_outcomes_and_one_club_request(monkeypatch):
    state=club()
    world=rules.league(state)
    a,b=list(state['roster'].values())[:2]
    for key in (a,b):
        bio=world['players'][key]
        bio.update(**careers(state,30,19),fa_status='waiting')
        bio['posting']=7
    world['winter']={'pending':[], 'results':[]}
    original=rules.random_for
    monkeypatch.setattr(rules,'random_for',lambda state,*parts:Random(2) if parts[0]=='mlb-post' else original(state,*parts))
    league.post(state,a,2026)
    player=world['players'][a]
    assert player['post_result']=='failed' and player['owner']=='KT'
    assert player['post_date']=='2026-11-15' and player['post_deadline']=='2026-12-15'
    league.post(state,b,2026)
    assert world['players'][b]['post_year'] is None
    monkeypatch.setattr(rules,'random_for',lambda state,*parts:Random(31) if parts[0]=='mlb-post' else original(state,*parts))
    league.post(state,a,2027)
    assert player['status']=='overseas' and player['owner'] is None


def test_cpu_ownership_and_registration_are_pacing_independent():
    fast=club()
    slow=json.loads(json.dumps(fast))
    for state,action in ((fast,'advance'),(slow,'series')):
        while state['day']<30:
            if event:=season_events.pending(state):
                apply(state,'event_choice',{'day':state['day'],'choice':'recover' if event['kind']=='strain' else 'skip'})
            apply(state,action,{})
    assert fast==slow
    world=rules.league(fast)
    league.validate_lineups(fast,fast['roster'])
    line=next(raw for team in fast['league_stats'].values() for raw in team.values() if raw['games'])
    assert line['games']<=30
    bench=fast['dynasty']['bench']
    assert any(world['days'].get(key,0)==0 for key in bench)
    assert any(days>30 for days in world['days'].values())


def test_trade_moves_one_identity_and_blocks_stale_rights():
    state=club()
    world=rules.league(state)
    other='KIA'
    slot='포수'
    incoming=world['teams'][other][slot]
    outgoing=state['roster'][slot]
    proposal={'team':other,'in':incoming,'out':outgoing,'slot':slot,'own_slot':slot}
    league.traded(state,proposal)
    state['roster'][slot]=incoming
    league.validate_lineups(state,state['roster'])
    with pytest.raises(ValueError,match='소속'):
        league.traded(state,proposal)


def test_market_rejects_underqualified_and_preserves_former_club(monkeypatch):
    state=club()
    world=rules.league(state)
    key=world['teams']['KIA']['포수']
    bio=world['players'][key]
    names=list(state['dynasty']['bench'])
    state['dynasty'].update(offseason={'consumed':False,'retiring':[]},history=[{'rank':3}])
    world['winter']={'pending':[],'market':[],'attempted':False,'signing':None,'results':[]}
    bio.update(fa=0)
    with pytest.raises(ValueError,match='FA 권리'):
        league.market_enter(state,key,bio)
    bio.update(fa=8,posting=8,birth=1996,debut=2015,entry_age=19,
               owner='KIA',education='school',nation='대한민국',military='done')
    league.market_enter(state,key,bio)
    assert bio['former']=='KIA' and bio['owner'] is None and bio['fa_reset']==8
    monkeypatch.setattr(rules,'random_for',lambda *_:Random(31))
    league.sign_fa(state,key,names[0],'role')
    assert bio['owner']=='KT' and bio['former']=='KIA'
    assert bio['contract_end']==2028 and bio['fa_join']==2027
    with pytest.raises(ValueError,match='교섭'):
        league.sign_fa(state,key,names[1],'role')
