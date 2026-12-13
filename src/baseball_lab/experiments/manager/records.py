"""Regular-season scorebook and positional awards for the manager game."""
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction

from . import positions as roster_positions, season, transactions

QUALIFYING_PA = season.GAMES * 31 // 10
QUALIFYING_OUTS = season.GAMES * 3
OUTFIELD = {'좌익수', '중견수', '우익수'}


def display(stats, role, full=False):
    n = stats.get('n', 0)
    hits = sum(stats.get(event, 0) for event in ('single','double','triple','home_run'))
    record = {'n': n, 'hits': hits, 'hr': stats.get('home_run', 0), 'bb': stats.get('walk', 0),
              'so': stats.get('strikeout', 0), 'field_net': stats.get('field_net')}
    if role == 'batter':
        # This virtual scorebook has no separate sacrifice events.
        ab = n - record['bb'] - stats.get('hbp', 0)
        total_bases = hits + stats.get('double', 0) + 2 * stats.get('triple', 0) + 3 * record['hr']
        record.update(ab=ab, avg=hits/ab if ab else None, slg=total_bases/ab if ab else None,
                      obp=(hits + record['bb'] + stats.get('hbp', 0))/n if n else None,
                      r=stats.get('runs', 0) if full else None, rbi=stats.get('rbi', 0) if full else None,
                      sb=stats.get('sb', 0) if full else None, cs=stats.get('cs', 0) if full else None)
    else:
        outs = stats.get('outs', 0) if full else None
        ra = stats.get('ra', 0) if full else None
        record.update(outs=outs, ra=ra, era=27*ra/outs if outs else None,
                      wins=stats.get('wins',0) if full else None, saves=stats.get('saves',0) if full else None,
                      holds=stats.get('holds',0) if full else None)
    return record


def highlights(before, after, full):
    """A short scorebook from this exact interval of a saved team tally."""
    profiles = season.league()[0]
    rows = {'batter': [], 'pitcher': []}
    for key, total in after.items():
        prior = before.get(key, {})
        if total.get('n', 0) <= prior.get('n', 0):
            continue
        delta = {stat: value - prior.get(stat, 0) for stat, value in total.items()}
        role = profiles[key]['role']
        stats = display(delta, role, full)
        if role == 'batter':
            tiebreak = (stats['hr'], stats['hits'])
            columns = ('ab', 'hits', 'hr', 'rbi')
        else:
            tiebreak = (stats['so'], stats['n'])
            columns = ('outs', 'n', 'so', 'ra')
        item = {'id': key, 'role': role, 'stats': {column: stats[column] for column in columns}}
        rows[role].append(((delta.get('value', 0), *tiebreak, key), item))
    return [item for entries in rows.values() for _, item in sorted(entries, reverse=True)[:2]]


def league_rows(state):
    mine = state['team']
    current = {team: transactions.rival_roster(state, team) for team in season.TEAMS if team != mine}
    current[mine] = state['roster']
    records = {**state.get('league_stats', {}), mine: state['stats']}
    sources=current if 'lifecycle' in state.get('dynasty',{}) else transactions.default_rosters()
    positions = {team: {key: slot for slot,key in slots.items()} for team,slots in sources.items()}
    positions[mine] = {**{key: slot for slot,key in state['roster'].items()}, **state.get('player_slots', {})}
    for trade in state.get('trades', ()):
        positions[trade['team']][trade['out']] = trade['slot']
    players = {}
    for team, stats_by_player in records.items():
        for key, stats in stats_by_player.items():
            if stats.get('n', 0):
                player = (transactions.origin(state, team, key), key)
                if player not in players:
                    players[player] = {'id': key, 'team': team, 'slot': positions[team].get(key, ''),
                                       'roles': Counter(), 'dh_pa': 0, 'raw': Counter()}
                item = players[player]
                item['raw'].update(stats)
                field_outs = {slot: stats.get(f'field_outs:{slot}', 0) for slot in roster_positions.FIELD}
                old_slot = positions[team].get(key, '')
                field_outs[old_slot] = field_outs.get(old_slot, 0) + stats.get('field_outs', 0) - sum(field_outs.values())
                item['roles'].update(field_outs)
                item['dh_pa'] += stats.get(f'pa:{roster_positions.DH}', 0)
                if old_slot == roster_positions.DH:
                    item['dh_pa'] += stats['n'] - sum(stats.get(f'pa:{slot}', 0) for slot in season.POSITIONS)
    for team, roster in current.items():
        for slot, key in roster.items():
            item = players.get((transactions.origin(state, team, key), key))
            if item:
                item.update(team=team, slot=slot)
    for item in players.values():
        key, team = item['id'], item['team']
        role = season.league()[0][key]['role']
        item.update(transactions.identity(state, team, key), role=role, mine=team == mine,
                    stats=display(item['raw'], role, bool(state.get('scorebook'))))
    return list(players.values())


def public_rows(rows):
    return [{key: value for key,value in player.items() if key not in ('raw','roles','dh_pa')} for player in rows]


def glove_position(player, titleholder, full):
    if player['role'] == 'pitcher':
        stats = player['stats']
        if not full or titleholder or stats['outs'] >= QUALIFYING_OUTS or stats['wins'] >= 10 or stats['saves'] >= 30 or stats['holds'] >= 30:
            return '투수'
        return None
    if not full:
        return '외야수' if player['slot'] in OUTFIELD else player['slot']
    required_outs = season.GAMES * 5 * 3
    ratios = {slot: Fraction(player['roles'][slot], required_outs) for slot in season.POSITIONS[:5]}
    ratios['외야수'] = Fraction(sum(player['roles'][slot] for slot in OUTFIELD), required_outs)
    ratios[roster_positions.DH] = Fraction(player['dh_pa'], QUALIFYING_PA * 2 // 3)
    best = max(ratios, key=ratios.get)
    return best if titleholder or ratios[best] >= 1 else None


def season_awards(players, full):
    def prize(player, label, value):
        return {**{key: player[key] for key in ('name','team','role','mine')}, 'label': label, 'value': value}

    def contributions(player):
        return player['raw']['value']

    def value_key(player):
        return contributions(player), player['stats']['n'], player['name']

    batters = [p for p in players if p['role'] == 'batter']
    pitchers = [p for p in players if p['role'] == 'pitcher']
    mvp = max(players, key=value_key, default=None)
    titles, titleholders = [], set()

    def crown(label, candidates, metric, formatted):
        if candidates:
            best = max(metric(p) for p in candidates)
            for player in candidates:
                if metric(player) == best:
                    titles.append(prize(player, label, formatted(player)))
                    titleholders.add(id(player))

    qualified = [p for p in batters if p['stats']['n'] >= QUALIFYING_PA]
    playable = [p for p in batters if p['stats']['ab']]
    # A shortfall is counted as hitless at-bats for title eligibility only.
    def title_average(player):
        stats = player['stats']
        return Fraction(stats['hits'], stats['ab'] + max(0, QUALIFYING_PA - stats['n']))

    if qualified:
        crown('타격왕', playable, title_average, lambda p: baseball_average(p['stats']['avg']))
    for label, field in (('홈런왕','hr'),('최다안타','hits'),('득점왕','r'),('타점왕','rbi'),('도루왕','sb')):
        candidates = [p for p in batters if p['stats'][field]]
        crown(label, candidates, lambda p: p['stats'][field], lambda p: p['stats'][field])
    for label, field in (('출루율 1위','obp'),('장타율 1위','slg')):
        crown(label, qualified, lambda p: p['stats'][field], lambda p: baseball_average(p['stats'][field]))
    crown('탈삼진왕', pitchers, lambda p: p['stats']['so'], lambda p: p['stats']['so'])
    for label, field in (('다승왕','wins'),('세이브왕','saves'),('홀드왕','holds')):
        candidates = [p for p in pitchers if p['stats'][field]]
        crown(label, candidates, lambda p: p['stats'][field], lambda p: p['stats'][field])
    qualified_pitchers = [p for p in pitchers if (p['stats']['outs'] or 0) >= QUALIFYING_OUTS]
    crown('평균자책점 1위', qualified_pitchers, lambda p: -Fraction(p['stats']['ra'],p['stats']['outs']),
          lambda p: f"{p['stats']['era']:.2f}")

    by_position = {}
    for player in sorted(players, key=value_key, reverse=True):
        label = glove_position(player, id(player) in titleholders, full)
        if label:
            by_position.setdefault(label, []).append(player)
    gloves = [prize(player, label, None)
              for label in ('투수', *season.POSITIONS[:5], '외야수', roster_positions.DH)
              for player in by_position.get(label, [])[:3 if label == '외야수' else 1]]
    return {'mvp': prize(mvp,'MVP',None) if mvp else None, 'titles':titles, 'gloves':gloves}


def baseball_average(value):
    return f'{value:.3f}'.lstrip('0')


@dataclass
class Appearance:
    player: str
    entry_lead: int
    outs: int = 0
    left_ahead: bool = False


class PitchingDecisions:
    def __init__(self, starters, accounts):
        self.starters = starters
        self.accounts = accounts
        self.rotations = [[], []]
        self.go_ahead = None

    def enter(self, team, player, lead):
        staff = self.rotations[team]
        if not staff or staff[-1].player != player:
            if staff:
                staff[-1].left_ahead = lead > 0
            staff.append(Appearance(player, lead))

    def took_lead(self, offense):
        staff = self.rotations[offense]
        self.go_ahead = staff[-1].player if staff else self.starters[offense]

    def finish(self, score):
        winner = None if score[0] == score[1] else int(score[1] > score[0])
        win_pitcher = None
        if winner is not None:
            staff = self.rotations[winner]
            win_pitcher = self.go_ahead
            if win_pitcher == staff[0].player and staff[0].outs < 15:
                win_pitcher = max(staff[1:], key=lambda app: app.outs).player
            if self.accounts[winner] is not None:
                season.add_stat(self.accounts[winner], win_pitcher, 'wins')
                closer = staff[-1]
                if closer.player != win_pitcher and save_opportunity(closer):
                    season.add_stat(self.accounts[winner], closer.player, 'saves')
        for team, staff in enumerate(self.rotations):
            if self.accounts[team] is None:
                continue
            for app in staff[1:-1]:
                if app.left_ahead and app.player != win_pitcher and save_opportunity(app, hold=True):
                    season.add_stat(self.accounts[team], app.player, 'holds')
        return tuple(score)


def save_opportunity(app, hold=False):
    # Pitchers in this game enter at the start of a half inning with bases empty.
    return app.outs >= 1 and app.entry_lead > 0 and (
        app.entry_lead <= 2 or app.entry_lead == 3 and (hold or app.outs >= 3) or not hold and app.outs >= 9)


# Club totals for the current regular season. Only record crossings witnessed
# during a simulated game. Older saves have totals but no historical game dates.
PERSONAL_MARKS = {
    'batter': {'hits': (10, 50, 100, 150, 200), 'hr': (1, 10, 20, 30, 40, 50)},
    'pitcher': {'so': (10, 50, 100, 150, 200), 'wins': (1, 5, 10, 15, 20),
                'saves': (1, 10, 20, 30, 40)},
}


def personal_marks(state, before):
    marks = []
    profiles = season.league()[0]
    for key, prior in before.items():
        total = state['stats'].get(key, {})
        if total.get('n', 0) == prior.get('n', 0):
            continue
        role = profiles[key]['role']
        start, end = (display(stats, role, bool(state.get('scorebook'))) for stats in (prior, total))
        for stat, targets in PERSONAL_MARKS[role].items():
            if end[stat] is None:
                continue
            for target in targets:
                if start[stat] < target <= end[stat]:
                    name = transactions.identity(state, state['team'], key)['name']
                    marks.append(dict(id=key, name=name, stat=stat, target=target))
    return marks
