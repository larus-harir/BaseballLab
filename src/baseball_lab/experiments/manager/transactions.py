"""Deterministic checkpoint offers, roster ownership, and display identities."""
from datetime import date, timedelta
from functools import lru_cache
from random import Random

from . import positions, presentation, season

OPENING_DAY = date(season.YEAR, 3, 28)
TRADE_DEADLINE = date(season.YEAR, 7, 31)
CHECKPOINTS = tuple(range(season.BLOCK, season.GAMES, season.BLOCK))


@lru_cache(maxsize=1)
def calendar():
    return tuple(day for offset in range(180) if (day := OPENING_DAY + timedelta(days=offset)).weekday() != 0)[:season.GAMES]


def lifecycle_player(state,key):
    return state.get('dynasty',{}).get('lifecycle',{}).get('players',{}).get(key)


def origin(state, team, key):
    if player:=lifecycle_player(state,key):
        return player['origin']
    return state.get('origins', {}).get(team, {}).get(key, team)


def identity(state, team, key):
    profile = season.league()[0][key]
    year = profile['year']
    if player:=lifecycle_player(state,key):
        return {'name':player['name'],'age':2026+state['dynasty']['number']-1-player['birth'],'classic_year':None}
    if state.get('dynasty') and (team==state['team'] or origin(state,team,key)==state['team']):
        bio=state['dynasty']['players'].get(key)
        if bio:
            return {field:bio[field] for field in ('name','age','classic_year')}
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
    stored=state.get('dynasty',{}).get('lifecycle',{}).get('teams',{}).get(team)
    if stored is not None:
        return stored
    roster = default_rosters()[team].copy()
    for trade in state.get('trades', ()):
        if trade['team'] == team:
            roster[trade['slot']] = trade['out']
    return roster


def primary_position(state, team, key, slot=''):
    profile = season.league()[0][key]
    if player:=lifecycle_player(state,key):
        return player['primary']
    if 'position' in profile:
        return profile['position']
    home = origin(state, team, key)
    if home == state['team']:
        saved = state.get('player_positions', {}).get(key)
        if saved:
            return saved
        slot = state.get('player_slots', {}).get(key) or slot
    else:
        slot = next((s for s, player in default_rosters()[home].items() if player == key), slot)
    if not slot or slot == positions.DH:
        if profile['role'] == 'pitcher':
            return positions.STARTER
        return Random(f'{state["seed"]}:position:{home}:{key}').choice(positions.FIELD)
    return positions.slot_position(slot)


def classic_draw(seed, include_draft=False):
    rng = Random(f'{seed}:classic')
    if rng.random() >= .48:
        return None, None
    players = sorted(key for key, profile in season.league()[0].items() if profile['year'] != season.YEAR)
    if not players:
        return None, None
    day, player = rng.choice(CHECKPOINTS), rng.choice(players)
    if include_draft and rng.random() < .5:
        primary = season.league()[0][player]['position']
        if primary == positions.STARTER:
            return rng.choice(season.SLOTS[9:14]), player
        if primary in positions.FIELD and rng.random() < .2:
            return positions.DH, player
        return primary, player
    return day, player


def draft_choices(state, slot):
    seed = state['seed']
    candidates = positions.native_choices(seed, slot, state['names'])
    if 'lifecycle' in state.get('dynasty',{}):
        return candidates
    destination, classic = classic_draw(seed, bool(state.get('draft_classics')))
    if destination == slot and classic not in state['names']:
        primary = season.league()[0][classic]['position']
        rng = Random(f'{seed}:classic-slot:{slot}')
        same_position = next((i for i, (_, position) in enumerate(candidates) if position == primary), None)
        index = same_position if slot == positions.DH and same_position is not None else rng.randrange(3)
        candidates[index] = (classic, primary)
    return candidates


def reserves(state):
    if world:=state.get('dynasty',{}).get('lifecycle'):
        return {key:world['players'][key]['primary'] for key in state['dynasty']['bench']}
    seed, day = state['seed'], state['day']
    rng = Random(f'{seed}:{day}:reserves')
    classic_day, classic = classic_draw(seed, bool(state.get('draft_classics')))
    selected = []
    if day == classic_day:
        selected.append((classic, season.league()[0][classic]['position']))
    pools = {position: [key for key in keys if key not in state['names']]
             for position, keys in positions.scouting_pools(seed).items()}
    for group in (positions.FIELD, (positions.STARTER, '중간계투', '마무리')):
        if not any(position in group for _, position in selected):
            position = rng.choice([p for p in group if pools[p]])
            selected.append((rng.choice(pools[position]), position))
    remaining = [p for p, keys in pools.items() if keys and all(p != position for _, position in selected)]
    position = rng.choice(remaining)
    selected.append((rng.choice(pools[position]), position))
    rng.shuffle(selected)
    return dict(selected)


def reserve_positions(state, event):
    if 'reserve_positions' in event:
        return event['reserve_positions']
    # Preserve the candidate IDs from checkpoints already saved before position scouting.
    profiles = season.league()[0]
    chosen = {key: profiles[key]['position'] for key in event['reserves'] if 'position' in profiles[key]}
    rng = Random(f'{state["seed"]}:{state["day"]}:reserve-positions')
    for key in event['reserves']:
        if key not in chosen:
            group = positions.FIELD if profiles[key]['role'] == 'batter' else (positions.STARTER, '중간계투', '마무리')
            chosen[key] = rng.choice([p for p in group if p not in chosen.values()])
    return chosen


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
    return {'reserves': list(reserve_pool), 'reserve_positions': reserve_pool,
            'offer': trade_offer(state, reserve_pool) if calendar()[day - 1] <= TRADE_DEADLINE else None}


def checkpoint(state):
    return (state['event'].get('roster_event') or prepare(state)) if state['day'] in CHECKPOINTS and state['event'] else None


def available_offer(state, event):
    offer = event['offer']
    if offer and not event.get('traded'):
        own_slot = next((slot for slot,key in state['roster'].items() if key == offer['out']), None)
        if own_slot:
            return {**offer, 'own_slot': own_slot}
    return None
