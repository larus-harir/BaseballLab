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
