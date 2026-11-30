"""Scouted positions and game-only defensive fit for manager rosters."""
from collections import defaultdict
from functools import lru_cache
from random import Random

from . import season

DH = season.POSITIONS[-1]
FIELD = season.POSITIONS[:-1]
STARTER = '선발투수'
ADJACENT = {
    '포수': ('1루수',), '1루수': ('3루수', '좌익수'), '2루수': ('유격수', '3루수'),
    '3루수': ('1루수', '유격수'), '유격수': ('2루수', '3루수'),
    '좌익수': ('우익수', '중견수'), '중견수': ('좌익수', '우익수'), '우익수': ('좌익수', '중견수'),
}
FACTORS = {'주 포지션': 1., '겸업': .90, '낯선 포지션': .65}


def slot_position(slot):
    if slot.startswith('선발 '):
        return STARTER
    return '중간계투' if slot==season.RELIEF_2 else slot


def callup_allowed(slot, primary):
    return slot_position(slot) == primary or slot == DH and primary in FIELD


@lru_cache(maxsize=32)
def scouting_pools(seed):
    groups = defaultdict(list)
    rng = Random(f'{seed}:scout-positions')
    for role, players in season.league()[3].items():
        shuffled = list(players)
        rng.shuffle(shuffled)
        # Keep enough distinct starters for a five-player rotation.
        roles = FIELD if role == 'batter' else (STARTER, STARTER, STARTER, '중간계투', '마무리')
        for i, key in enumerate(shuffled):
            groups[roles[i % len(roles)]].append(key)
    return dict(groups)


def utility(seed, key, primary):
    if primary not in ADJACENT:
        return ()
    rng = Random(f'{seed}:utility:{key}')
    return (rng.choice(ADJACENT[primary]),) if rng.random() < (.12 if primary == '포수' else .32) else ()


def fit(slot, primary, secondary):
    if slot == DH:
        return DH
    slot = slot_position(slot)
    if slot == primary:
        return '주 포지션'
    return '겸업' if slot in secondary else '낯선 포지션'


def native_choices(seed, slot, excluded):
    pools = scouting_pools(seed)
    rng = Random(f'{seed}:draft:{slot}')
    if slot == DH:
        groups = [position for position in FIELD if any(key not in excluded for key in pools[position])]
        return [(rng.choice([key for key in pools[position] if key not in excluded]), position)
                for position in rng.sample(groups, 3)]
    primary = slot_position(slot)
    return [(key, primary) for key in rng.sample([key for key in pools[primary] if key not in excluded], 3)]
