from copy import deepcopy

import pytest

from baseball_lab.experiments.manager import bullpen, dynasty, league_career, lifecycle, season, season_events
from baseball_lab.experiments.manager.store import apply, new_season, visible


@pytest.fixture
def club():
    state=new_season('KT','MOCK_TEST_ONLY')
    state['seed']=22
    dynasty.start(state)
    league_career.enable(state)
    dynasty.enable_farm(state)
    apply(state,'quick_draft',{})
    return state


def test_opening_names_are_unique_and_previous_rule_keeps_its_rotation(club):
    legacy=new_season('KT','MOCK_TEST_ONLY')
    legacy['seed']=22
    dynasty.start(legacy)
    league_career.enable(legacy)
    apply(legacy,'quick_draft',{})
    assert season.RELIEF_2 not in visible(legacy)['slots']
    assert 'farm' not in visible(legacy)['dynasty']
    apply(legacy,'series',{})
    assert legacy['day']==2 and 'bullpen_usage' not in legacy

    league=lifecycle.league(club)
    assert len(club['roster'])==17
    assert all(len(squad)==17 and season.RELIEF_2 in squad for squad in league['teams'].values())
    league_career.validate_lineups(club,club['roster'])
    owned=[*club['roster'].values(),*club['dynasty']['bench'],*dynasty.farm_ids(club)]
    assert len(set(owned))==26
    assert not set(owned).intersection(key for squad in league['teams'].values() for key in squad.values())


def test_farm_training_registration_and_callup_have_distinct_effects(club):
    key=next(player for player in dynasty.farm_ids(club) if season.league()[0][player]['role']=='pitcher')
    full=lifecycle.league(club)
    baseline=dynasty.effects(club).copy()
    farm=club['dynasty']['farm']
    with pytest.raises(ValueError):
        apply(club,'farm_plan',{'player':key,'skill':'power'})
    apply(club,'farm_plan',{'player':key,'skill':'control'})
    for day in range(1,130):
        dynasty.train_farm(club,day)
        league_career.observe_day(club,day,club['roster'])
    assert full['days'].get(key,0)==0 and key not in club['stats']
    assert farm['news'] and club['dynasty']['players'][key]['farm_gains']['control']>0
    assert key not in baseline and key not in dynasty.effects(club)
    demote=club['dynasty']['bench'][-1]
    days_before=full['days'][demote]
    apply(club,'farm_callup',{'player':key,'demote':demote})
    assert key not in farm['players'] and demote in farm['players']
    assert dynasty.effects(club)[key]
    league_career.observe_day(club,130,club['roster'])
    assert full['days'][key]==1 and demote not in full['registered']
    assert full['days'][demote]-days_before<2


def test_farm_choices_have_real_distinct_outcomes_and_duration(club):
    key=next(p for p in dynasty.farm_ids(club) if season.league()[0][p]['role']=='batter')
    club['day']=60
    event={'kind':'farm_outlook','status':'offered','day':60,'player':key,'target':key,
           'slot':dynasty.destinations(club,key)[0],'skill':'power','skill_name':'장타','odds':3}
    club['season_events']=[event]
    risk=deepcopy(club)
    assert [item['games'] for item in visible(club)['season_events'][0]['options']]==[0,14]
    with pytest.raises(ValueError):
        apply(club,'farm_callup',{'player':key,'demote':club['dynasty']['bench'][0]})
    apply(club,'event_choice',{'day':60,'choice':'refine'})
    assert club['dynasty']['players'][key]['farm_gains']['power']==.0024
    assert season_events.pending(club) is None and event['reward']=='farm_refined'

    apply(risk,'event_choice',{'day':60,'choice':'reshape'})
    assert dynasty.farm_challenge(risk,key)
    with pytest.raises(ValueError):
        apply(risk,'farm_callup',{'player':key,'demote':risk['dynasty']['bench'][0]})
    for day in range(61,75):
        dynasty.train_farm(risk,day)
        season_events.settle(risk,day,{},risk['roster'])
    bio=risk['dynasty']['players'][key]
    assert not bio.get('farm_experience')
    success=dynasty.rng(risk,'farm-reshape',1,key).randrange(5)<3
    assert bio.get('farm_ceiling')==(.006 if success else None)
    assert bio.get('farm_gains',{}).get('power')==(.0034 if success else None)
    assert not dynasty.farm_challenge(risk,key)


def test_relief_choice_uses_score_workload_and_never_reenters(club):
    order=[club['roster'][slot] for slot in season.slots(club)[9:]]
    profiles=season.league()[0]
    arms=order[5:7]
    starter,closer=order[0],order[-1]
    args=order,1,7,7,profiles,starter,{starter},{starter:28}
    fresh=bullpen.select(*args,{},6)
    assert fresh in arms
    fatigued=bullpen.select(*args,{fresh:[[5,28],[4,22]]},6)
    assert fatigued in arms and fatigued!=fresh
    assert bullpen.select(order,1,9,2,profiles,fresh,{starter,fresh},{fresh:10},{},6)==closer
    assert bullpen.select(order,1,11,-1,profiles,fatigued,{starter,fresh,closer,fatigued},
                          {fatigued:19},{},6)==fatigued

    apply(club,'series',{})
    assert any(club['stats'].get(key,{}).get('games',0) for key in arms)
    assert all(club['bullpen_usage'][key] for key in order[:2])


def test_existing_season_upgrades_only_when_a_new_save_starts(tmp_path):
    import json
    from baseball_lab.experiments.manager.store import ManagerStore

    previous=new_season('KT','MOCK_TEST_ONLY')
    previous['seed']=22
    dynasty.start(previous)
    league_career.enable(previous)
    apply(previous,'quick_draft',{})
    while previous['day']<144:
        if event:=season_events.pending(previous):
            choice='recover' if event['kind']=='strain' else 'skip'
            apply(previous,'event_choice',{'day':previous['day'],'choice':choice})
        apply(previous,'advance',{})
    while not previous['postseason']['champion']:
        apply(previous,'playoff',{})
    winter=lifecycle.league(previous)['winter']
    while winter['pending']:
        item=winter['pending'][0]
        choice={'military':'support','posting':'approve','fa':'retain','farewell':'respect'}[item['kind']]
        league_career.choose(previous,item['player'],choice)
    dynasty.draft(previous,None,None)
    store=ManagerStore(tmp_path)
    store.directory.mkdir(parents=True)
    parent=store._file(previous['id'])
    stored=json.dumps(previous,ensure_ascii=False).encode()
    parent.write_bytes(stored)
    assert season.RELIEF_2 not in store.view(previous['id'])['slots']
    request={'action':'next_season','id':previous['id'],'revision':previous['revision']}
    second=store.change(request)
    assert second['day']==0 and second['dynasty']['number']==2 and len(second['dynasty']['farm']['players'])==4
    assert season.RELIEF_2 in second['roster'] and store.change(request)['id']==second['id']
    league_career.validate_lineups(store._read(second['id']),{slot:card['id'] for slot,card in second['roster'].items()})
    assert parent.read_bytes()==stored
