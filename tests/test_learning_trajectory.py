from baseball_lab.experiments.match.pitch_game.learning_overview import trajectory


def test_trajectory_excludes_changed_context_and_unavailable_actions():
    def stage(games, weight, changing):
        def probe(key, name):
            return dict(id=key, context=dict(name=name), teams=[dict(
                offense={'swing:left':weight,'take':1}, defense={'pitch:slider:any':1} if games else {})])
        return dict(games=games, strategy_probes=[probe('a','steady'),probe('b',changing)])
    history=[stage(0,1,'first'),stage(10,3,'second'),stage(20,4,'first')]
    path=trajectory(history)
    assert path['games']==[0,10,20]
    assert path['series']['swing']==dict(states=1,values=[.5,.75,.8])
    assert 'family:slider' not in path['series']
    assert trajectory(history[:1]) is None
    assert trajectory([{'games':0},{'games':1}]) is None
