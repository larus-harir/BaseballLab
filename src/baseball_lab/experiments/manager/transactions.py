"""Deterministic checkpoint offers, roster ownership, and display identities."""
from datetime import date, timedelta
from functools import lru_cache
from random import Random

from . import presentation, season

OPENING_DAY = date(season.YEAR, 3, 28)
TRADE_DEADLINE = date(season.YEAR, 7, 31)
CHECKPOINTS = tuple(range(season.BLOCK, season.GAMES, season.BLOCK))


@lru_cache(maxsize=1)
def calendar():
    return tuple(day for offset in range(180) if (day := OPENING_DAY + timedelta(days=offset)).weekday() != 0)[:season.GAMES]


def origin(state, team, key):
    return state.get('origins', {}).get(team, {}).get(key, team)


def identity(state, team, key):
    profile = season.league()[0][key]
    year = profile['year']
    if year != season.YEAR:
        return {'name': f'{year} {profile["name"]}', 'age': profile['age'], 'classic_year': year}
    home = origin(state, team, key)
    mine = home == state['team']
    seed = state['seed'] if mine else f'{state["seed"]}:{home}'
    name = presentation.names(seed, bool(state.get('scorebook')))[key]
    age = Random(f'{seed}:age:{key}').randint(19, 31) if mine else Random(f'{seed}:age:{key}').randint(22, 37)
    return {'name': name, 'age': age, 'classic_year': None}


@lru_cache(maxsize=1)
def default_rosters():
    return {team: dict(zip(season.SLOTS, rows['batter'] + rows['pitcher']))
            for team, rows in season.league()[1].items()}


def rival_roster(state, team):
    roster = default_rosters()[team].copy()
    for trade in state.get('trades', ()):
        if trade['team'] == team:
            roster[trade['slot']] = trade['out']
    return roster


def classic_draw(seed):
    rng = Random(f'{seed}:classic')
    if rng.random() >= .48:
        return None, None
    players = sorted(key for key, profile in season.league()[0].items() if profile['year'] != season.YEAR)
    return (rng.choice(CHECKPOINTS), rng.choice(players)) if players else (None, None)


def reserves(state):
    profiles, _, _, pools, _ = season.league()
    seed, day = state['seed'], state['day']
    rng = Random(f'{seed}:{day}:reserves')
    classic_day, classic = classic_draw(seed)
    selected = [classic] if day == classic_day else []
    roles = ['batter', 'pitcher'] if not selected else ['pitcher' if profiles[classic]['role'] == 'batter' else 'batter']
    roles += [rng.choice(('batter', 'pitcher'))]
    for role in roles:
        available = [key for key in pools[role] if key not in state['names'] and key not in selected]
        selected.append(rng.choice(available))
    rng.shuffle(selected)
    return selected


def trade_offer(state, reserved):
    profiles = season.league()[0]
    records = state.get('league_stats', {})
    proposals = []
    for team in season.TEAMS:
        if team == state['team']:
            continue
        roster = rival_roster(state, team)
        for slot, outgoing in state['roster'].items():
            incoming = roster[slot]
            if (incoming in state['names'] or incoming in reserved or outgoing in roster.values() or outgoing in records.get(team, {})
                    or profiles[outgoing]['year'] != season.YEAR):
                continue
            difference = sum(abs(rate - profiles[incoming]['rates'][event]) for event, rate in profiles[outgoing]['rates'].items())
            proposals.append((difference, team, slot, outgoing, incoming))
    if not proposals:
        return None
    rng = Random(f'{state["seed"]}:{state["day"]}:trade')
    _, team, slot, outgoing, incoming = rng.choice(sorted(proposals)[:12])
    return {'team': team, 'slot': slot, 'out': outgoing, 'in': incoming}


def prepare(state):
    day = state['day']
    reserve_pool = reserves(state)
    return {'reserves': reserve_pool, 'offer': trade_offer(state, reserve_pool) if calendar()[day - 1] <= TRADE_DEADLINE else None}


def checkpoint(state):
    return (state['event'].get('roster_event') or prepare(state)) if state['day'] in CHECKPOINTS and state['event'] else None


def available_offer(state, event):
    offer = event['offer']
    if offer and not event.get('traded') and state['roster'][offer['slot']] == offer['out']:
        return offer
    return None
