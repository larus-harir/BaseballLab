"""Game-only scouting and development. Observed PA drive growth, not elapsed time."""
from random import Random

from . import positions, season, transactions

PATHS = {
    'steady': ('노력형', '컨택', 'hit_other', 36, 114, .006, .011, .014),
    'late': ('대기만성형', '장타력', 'home_run', 52, 162, .003, .006, .009),
    'utility': ('적응형', '선구안', 'walk', 42, 130, .004, .008, .011),
    'genius': ('천재 유망주', '컨택', 'hit_other', 45, 146, .004, .010, .017),
}
GIFTS = {'poise': '승부사', 'eye': '볼을 보는 눈', 'glove': '멀티 플레이어'}


def enabled(state):
    return state.get('manager_version', 1) >= 2


def draw(state, *parts):
    return Random(':'.join(map(str, (state['seed'], *parts))))


def prospect_path(state, player, program, day):
    if program == 2 and draw(state, 'special-scout', day).randrange(8) == 0:
        return 'genius'
    return ('steady', 'late', 'utility')[program]


def initialize(state, prospect):
    player = prospect['player']
    path = prospect_path(state, player, prospect['program'], state['day'])
    rng = draw(state, 'talent', player)
    gift = rng.choice(tuple(GIFTS)) if path == 'genius' or rng.randrange(3) == 0 else None
    prospect['development'] = {'path': path, 'points': 0, 'gift': gift, 'revealed': False,
                               'offset': rng.randint(-8, 8), 'boost': 0.0, 'focus_until': 0}


def describe(path, offset=0):
    label, skill, _, first, ceiling, _, _, _ = PATHS[path]
    return {'name': label, 'skill': skill, 'first': first + offset, 'second': ceiling + offset,
            'potential': {'steady': '안정', 'late': '높음', 'utility': '균형', 'genius': '특급'}[path],
            'rhythm': {'steady': '꾸준한 선발에서 빠른 성장', 'late': '후반기에 열리는 장타 잠재력',
                       'utility': '출루 경험으로 성장', 'genius': '기량은 낮고 숨은 재능과 상한이 높음'}[path],
            'rare': path == 'genius'}


def projection(prospect):
    dev = prospect['development']
    path = describe(dev['path'], dev['offset'])
    return {**path, 'points': dev['points'], 'gift': GIFTS.get(dev['gift']) if dev['revealed'] else None,
            'boost': dev['boost'], 'focus_until': dev['focus_until'],
            'ready': prospect['level'] == 2 and not dev['boost']}


def role_note(state, player, age, secondary):
    if not enabled(state):
        return None
    if secondary:
        return '멀티 플레이어'
    if age >= 28 and draw(state, 'captain', player).randrange(3) == 0:
        return '리더형'
    return None


def teach(state, player, position):
    learned = state.setdefault('learned_positions', {}).setdefault(player, [])
    if position not in learned:
        learned.append(position)


def secondary(state, player, primary):
    native = positions.utility(state.get('dynasty',{}).get('seed',state['seed']), player, primary)
    learned = state.get('learned_positions', {}).get(player, ())
    return tuple(dict.fromkeys((*native, *learned)))


def unexplored(state, player):
    primary = state['player_positions'][player]
    return next((slot for slot in positions.ADJACENT.get(primary, ())
                 if slot not in secondary(state, player, primary)), None)


def progress(state, prospect, day, line):
    dev = prospect['development']
    if not line['n']:
        return
    path = dev['path']
    points = min(line['n'], 6)
    if path == 'steady':
        points += 2
    elif path == 'late':
        points += 2 * line['xbh'] + (2 if day >= 61 else 0)
    elif path == 'utility':
        points += line['bb'] + line['hits']
    else:
        points += min(3, 2 * line['xbh'] + line['hits'])
    if day <= dev['focus_until']:
        points += 3
    dev['points'] += points
    view = projection(prospect)
    pa = state['stats'][prospect['player']]['n']

    def note(kind):
        prospect['events'].append({'day': day, 'pa': pa, 'kind': kind})

    if not prospect['level'] and dev['points'] >= view['first']:
        prospect['level'] = 1
        note('growth')
    if dev['gift'] and not dev['revealed'] and dev['points'] >= view['first'] + 28:
        dev['revealed'] = True
        if dev['gift'] == 'glove':
            position = unexplored(state, prospect['player'])
            if position:
                teach(state, prospect['player'], position)
            else:
                dev['gift'] = 'eye'
        note('discovery')
    if prospect['level'] == 1 and dev['points'] >= view['second'] and (path != 'late' or day >= 61):
        prospect['level'] = 2
        note('ceiling')


def breakthrough(prospect, day, pa):
    dev = prospect['development']
    path = PATHS[dev['path']]
    if dev['boost'] == 0:
        dev['boost'] = round(path[7] - path[6], 5)
        prospect['events'].append({'day': day, 'pa': pa, 'kind': 'breakthrough'})


def bonus(prospect):
    dev = prospect['development']
    _, _, event, _, _, initial, normal, _ = PATHS[dev['path']]
    return event, (normal if prospect['level'] == 2 else initial) + dev['boost']


def tactics(state):
    prospect = state.get('academy')
    dev = prospect and prospect.get('development')
    if not dev or not dev['revealed']:
        return {}
    gift = dev['gift']
    if gift == 'glove':
        return {}
    effect = ('other', 'walk', .006, 'close') if gift == 'poise' else ('other', 'walk', .003)
    return {prospect['player']: (effect,)}
