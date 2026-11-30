from copy import deepcopy
import json

import pytest

from baseball_lab.experiments.manager import dynasty, season_events
from baseball_lab.experiments.manager.store import apply, new_season


def opening(seed=22):
    state=new_season('KT','MOCK_TEST_ONLY')
    state['seed']=seed
    dynasty.start(state)
    apply(state,'quick_draft',{})
    return state


def test_mandatory_decision_stops_a_batch_and_is_stable_on_resume():
    bulk=opening()
    series=deepcopy(bulk)
    apply(bulk,'advance',{})
    decision=season_events.pending(bulk)
    assert decision['kind']=='strain'
    assert bulk['day']==decision['day']<30
    while not season_events.pending(series):
        apply(series,'series',{})
    assert bulk==series
    series=json.loads(json.dumps(series))
    for state in (bulk,series):
        for action in ('series','advance'):
            with pytest.raises(ValueError,match='미결정'):
                apply(state,action,{})
        with pytest.raises(ValueError,match='기용'):
            apply(state,'event_choice',{'day':state['day'],'choice':'skip'})
        apply(state,'event_choice',{'day':state['day'],'choice':'recover'})
        with pytest.raises(ValueError,match='결정 시간'):
            apply(state,'event_choice',{'day':state['day'],'choice':'recover'})
    apply(bulk,'advance',{})
    while series['day']<bulk['day']:
        apply(series,'series',{})
    assert bulk==series
    assert next(event for event in bulk['season_events'] if event['kind']=='strain')['result']['rested']>0
    while bulk['day']<144:
        if event:=season_events.pending(bulk):
            choice='recover' if event['kind']=='strain' else 'skip'
            for state in (bulk,series):
                apply(state,'event_choice',{'day':state['day'],'choice':choice})
        apply(bulk,'advance',{})
        while series['day']<bulk['day']:
            apply(series,'series',{})
        assert bulk==series


def test_pitcher_depth_training_drives_real_appearances_and_matchup_effects():
    state=opening()
    bench=state['dynasty']['bench']
    key=next(key for key in bench if dynasty.destinations(state,key)[0]=='선발 1')
    other=deepcopy(state)
    apply(state,'bench_plan',{'player':key,'slot':'선발 1','mode':'daily'})
    apply(state,'coach',{'player':key})
    apply(state,'advance',{})
    apply(other,'advance',{})
    assert state['stats'][key]['outs']>0 and state['stats'][key]['n']>0
    assert state['dynasty']['players'][key]['experience']>other['dynasty']['players'][key]['experience']==0
    assert ('walk','other')==dynasty.effects(state)[key][0][:2]


def test_dynasty_dismissal_and_tenth_year_endings_use_prior_results():
    club=opening()['dynasty']
    dynasty.evaluate(club,10,False,False,0)
    assert club['warned'] and club['status']=='active'
    dynasty.evaluate(club,10,False,False,0)
    assert club['status']=='fired'
    club=opening()['dynasty']
    for won in (True,True,False,True,True):
        dynasty.evaluate(club,1,won,True,0)
        assert club['status']=='active'
    dynasty.evaluate(club,1,True,True,0)
    assert club['status']=='dynasty' and club['streak']==3
    club=opening()['dynasty']
    club['number']=10
    dynasty.evaluate(club,5,False,True,0)
    assert club['status']=='limit'
