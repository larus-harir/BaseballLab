from copy import deepcopy
from unittest.mock import patch

import pytest

from baseball_lab.experiments.manager.store import ManagerStore, apply


def opening(root):
    store = ManagerStore(root)
    with patch('baseball_lab.experiments.manager.store.secrets.randbits', return_value=22):
        club = store.change(dict(action='create_career', name='MOCK_TEST_ONLY', team='KT'))
        ready = store.change(dict(action='quick_draft', id=club['id'], revision=club['revision']))
    return store, dict(action='manage', id=ready['id'], revision=ready['revision'])


def test_branch_and_commit_once(tmp_path):
    store, request = opening(tmp_path)
    first = store.change(request)['situation']
    assert first['inning'] == 7 and not first['calls'] and len(first['due']) == 3
    original = next(a for a in first['arms'] if a['current'])
    fresh = next(a for a in first['arms'] if not a['current'])
    assert original['preview'] != fresh['preview']
    assert all(0 <= p <= 1 for p in fresh['preview'].values())
    eighth = store.change(dict(request, picks=[fresh['id']]))['situation']
    assert eighth['inning'] == 8 and eighth['calls'][0]['name'] == fresh['name']
    assert original['id'] not in [a['id'] for a in eighth['arms']]
    for invalid in ([fresh['id'], original['id']], ['bad'], [1], 'id', [fresh['id']]*4):
        with pytest.raises(ValueError):
            store.change(dict(request, picks=invalid))
    assert store.change(request)['situation'] == first
    assert store.view(request['id'])['day'] == 0
    result = store.change(dict(request, picks=[fresh['id']], finish=True))
    assert result['day'] == 1 and result['revision'] == request['revision'] + 1
    game = result['results'][0]
    assert game['scenes'] and game['calls'][0] == eighth['calls'][0]
    assert game['calls'][0]['manual'] and not game['calls'][1]['manual']
    assert store.view(request['id'])['results'] == result['results']
    with pytest.raises(ValueError, match='새로고침'):
        store.change(request)


def test_auto_game_matches_fast_forward_and_tracks_real_totals(tmp_path):
    store, request = opening(tmp_path)
    batch = store._read(request['id'])
    single = deepcopy(batch)
    apply(batch, 'advance', {})
    for _ in range(batch['day']):
        apply(single, 'manage', {'finish': True})
    for game in single['results']:
        for key in ('calls', 'scenes', 'rival_team'):
            game.pop(key)
    assert single == batch
    marks = [m for g in single['results'] for m in g.get('marks', [])]
    assert marks and len({(m['id'], m['stat'], m['target']) for m in marks}) == len(marks)


@pytest.mark.parametrize('mode', ['attack','defend'])
def test_fast_forward_one_real_intervention(tmp_path,mode):
    store, request = opening(tmp_path)
    request.update(action='clutch',mode=mode)
    point = store.change(request)['situation']
    assert point['bases'] & 6 and 7 <= point['inning'] <= 9
    assert all(0<=p['hr']<=p['hit']<=p['reach']<=1-p['so'] for p in point['players'])
    assert abs(point['scores'][0]-point['scores'][1]) <= 2
    with pytest.raises(ValueError):
        store.change(dict(request,choice='invalid'))
    assert store.view(request['id'])['day']==0
    sub = point['players'][1]
    final = store.change(dict(request,choice=sub['id']))
    games = [g for g in final['results'] if g.get('turn')]
    assert len(games)==1 and games[0]['turn']['name']==sub['name']
    turn=games[0]['turn']
    assert turn['before']==[*point['scores'],point['outs'],point['bases']]
    assert turn['after'][turn['side']]-turn['before'][turn['side']]==turn['runs']
    assert store._read(request['id'])['stats'][sub['id']]['n']>0
    assert 1<final['day']<=30


def test_manager_season_subset_replays_full_game_log(tmp_path):
    from baseball_lab.experiments.manager import season
    from baseball_lab.web.public_worker import prepare
    folder=tmp_path/'seasons'
    folder.mkdir()
    prepare(folder)
    store,request=opening(tmp_path)
    full=store._read(request['id'])
    compact=deepcopy(full)
    apply(full,'advance',{})
    token=season.movement_assets.set(folder)
    try:
        with patch('baseball_lab.experiments.match.pitch_game.modern_world.data',
                   side_effect=AssertionError("loaded all seasons")):
            apply(compact,'advance',{})
    finally:
        season.movement_assets.reset(token)
    assert full==compact
