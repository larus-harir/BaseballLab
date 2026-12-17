"""Late-inning decisions on the same deterministic regular-season game."""
from . import moments, transactions


class PitchingChange(Exception):
    """Stop before the first pitch of a defensive half. Nothing is saved yet."""

    def __init__(self, situation):
        self.situation = situation


class Game:
    def __init__(self, state, request, scout):
        picks = request.get('picks', [])
        if (not isinstance(picks, list) or len(picks) > 3 or
                any(not isinstance(p, str) or not p for p in picks) or
                type(request.get('finish', False)) is not bool):
            raise ValueError('투수 선택을 확인하세요.')
        self.picks = picks
        self.finish = request.get('finish', False)
        self.state = state
        self.scout = scout
        self.ledger = []
        self.calls = []

    def prepare(self, away, home):
        self.teams = (away, home)
        self.side = self.teams.index(self.state['team'])

    def name(self, key, side):
        return transactions.identity(self.state, self.teams[side], key)['name']

    def select(self, inning, automatic, order, current, used, outings, batters, position, scores, innings, matchup):
        if not 7 <= inning <= 9:
            return automatic
        options = [key for key in order[5:] if key not in used or key == current]
        if inning == 7 and current in order[:5]:
            options.insert(0, current)
        index = len(self.calls)
        if index == len(self.picks) and not self.finish:
            arms = []
            for key in options:
                player = self.scout(self.state, key)
                role = ('선발' if key in order[:5] else '마무리' if key == order[-1] else '중계')
                events, weights, _ = matchup(batters[position], key, 1-self.side, inning, 0)
                rates = dict(zip(events, weights))
                preview = {stat:rates[stat] for stat in ('strikeout', 'walk', 'home_run')}
                arms.append(dict(id=key, preview=preview, name=player['name'], role=role, grades=player['abilities'],
                                 faced=outings.get(key, 0), current=key == current,
                                 recent=sum(n for day,n in self.state['bullpen_usage'].get(key, ())
                                            if 0 <= self.state['day']-day < 3)))
            due = []
            for offset in range(3):
                spot = (position + offset) % 9
                player = self.scout(self.state, batters[spot], team=self.teams[1-self.side])
                due.append(dict(spot=spot+1, name=player['name'], grades=player['abilities'][:3]))
            frames = [row[:] for row in innings]
            frames[-1][1-self.side] = None
            # Show the lead-in at the first stop, then only new scoring plays.
            scoring = []
            for play in self.ledger:
                side = play['side']
                if index and (play['inning'],side) < (inning-1,1-self.side):
                    continue
                runs = play['after'][side]-play['before'][side]
                if runs:
                    scoring.append(dict(inning=play['inning'], side=side, event=play['event'],
                                        name=self.name(play['batter'],side), runs=runs))
            raise PitchingChange(dict(scoring=scoring[-3:], inning=inning, home=bool(self.side), scores=scores,
                                      innings=frames, arms=arms, due=due, automatic=automatic,
                                      calls=self.results()))
        chosen = self.picks[index] if index < len(self.picks) else automatic
        if chosen not in options:
            raise ValueError('이미 내려간 투수는 다시 등판할 수 없습니다.')
        self.calls.append((inning, chosen, index < len(self.picks)))
        return chosen

    def results(self):
        lines = []
        for inning, key, manual in self.calls:
            plays = [p for p in self.ledger if p['inning']==inning and p['side']!=self.side]
            if plays:
                side = 1-self.side
                lines.append(dict(inning=inning, name=self.name(key,self.side), manual=manual,
                                  runs=plays[-1]['after'][side]-plays[0]['before'][side],
                                  strikeouts=sum(p['event']=='strikeout' for p in plays)))
        return lines

    def record(self, entry):
        if len(self.picks) > len(self.calls):
            raise ValueError('진행하지 않은 이닝의 선택이 있습니다.')
        scenes = moments.highlights(self.ledger)
        for scene in scenes:
            side = scene['side']
            scene['batter_name'] = self.name(scene['batter'],side)
            scene['pitcher_name'] = self.name(scene['pitcher'],1-side)
        entry.update(calls=self.results(), scenes=scenes, rival_team=self.teams[1-self.side])


class TurningPoint(Game):
    """One optional intervention during a fast-forward, replayed before commit."""

    def __init__(self, state, request, scout, fielders):
        super().__init__(state, {}, scout)
        self.choice = request.get('choice')
        self.mode = request.get('mode')
        if self.mode not in ('attack','defend') or not isinstance(self.choice, (str,type(None))):
            raise ValueError('승부처 선택을 확인하세요.')
        self.fielders = fielders
        self.play = None
        self.sub = None

    def prepare(self, away, home):
        super().prepare(away,home)
        self.ledger.clear()

    def select(self, inning, automatic, *args):
        return automatic

    def intervene(self, teams, inning, offense, spot, pitcher, used, scores, outs, bases, preview):
        from . import dynasty
        attacking = offense == self.side
        if (self.play or attacking != (self.mode=='attack') or inning<7 or inning>9
                or not bases & 6 or abs(scores[0]-scores[1])>2):
            return
        hitter = teams[offense][0][spot]
        lineup, staff, focus, mine, defense = teams[self.side]
        current = hitter if attacking else pitcher
        if attacking:
            slot = next((k for k,v in self.roster.items() if v==hitter),None)
            alternatives = [k for k in self.state['dynasty']['bench']
                            if k not in self.roster.values() and slot in dynasty.destinations(self.state,k)]
        else:
            alternatives = [k for k in staff[5:] if k not in used]
        if not alternatives:
            return
        options = [current,*alternatives]
        if self.choice is None:
            players=[]
            for key in options:
                card=self.scout(self.state,key)
                q=preview(key if attacking else hitter,pitcher if attacking else key,offense,inning,bases)
                players.append(dict(id=key,name=card['name'],hr=q['home_run'],so=q['strikeout'],
                                    hit=q['hit_other']+q['home_run'],reach=1-q['strikeout']-q['other'],position=card['position'],
                                    workload=sum(n for d,n in self.state['bullpen_usage'].get(key,[]) if self.day-d<=3)))
            raise PitchingChange(dict(mode=self.mode,day=self.day,inning=inning,side=offense,
                opponent=self.teams[1-self.side],scores=scores,outs=outs,bases=bases,players=players,
                rival=self.name(pitcher if attacking else hitter,1-self.side)))
        chosen = current if self.choice=='auto' else self.choice
        if chosen not in options:
            raise ValueError('출전할 수 없는 선수입니다.')
        self.play=dict(mode=self.mode,inning=inning,side=offense,index=len(self.ledger),
                       name=self.name(chosen,self.side),changed=chosen!=current)
        if chosen==current:
            return
        if attacking:
            self.sub=(slot,chosen)
            lineup=list(lineup)
            lineup[spot]=chosen
            defense=tuple(self.fielders(self.state,self.state['team'],{**self.roster,slot:chosen}))
            teams[self.side]=(lineup,staff,focus,mine,defense)
        return chosen

    def record(self, entry):
        if not self.play:
            return
        play=self.ledger[self.play.pop('index')]
        side=play['side']
        entry['turn']={**self.play,'event':play['event'],'runs':play['after'][side]-play['before'][side],
                       'before':play['before'],'after':play['after']}
        super().record(entry)
