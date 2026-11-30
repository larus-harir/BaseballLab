"""Season decisions that use the scorebook, calendar and actual lineup."""
from . import positions, records, season, talents, transactions

OPTIONS = {
    'awakening': ('push', 'support'),
    'position': ('convert', 'support'),
    'veteran': ('rebuild', 'support'),
    'injury': ('rest', 'managed'),
    'rival': ('attack', 'discipline'),
    'training': ('work', 'support'),
    'club': ('contend', 'invest'),
}
TIMES = {'push': 12, 'convert': 12, 'rebuild': 15, 'rest': 6, 'managed': 6,
         'attack': 15, 'discipline': 15, 'work': 12, 'contend': 24, 'invest': 24}
EFFECTS = {'managed': ('hit_other', 'other', .012), 'rebuild': ('other', 'hit_other', .006),
           'attack': ('walk', 'home_run', .006), 'discipline': ('home_run', 'walk', .009),
           'contend': ('other', 'hit_other', .004), 'work': ('other', 'walk', .002)}


def draft_offers(state, before, used):
    day, mine = state['day'], state['team']
    stats = state['stats']
    roster = {player: slot for slot, player in state['roster'].items() if slot in season.POSITIONS}
    players = sorted(roster, key=lambda key: -stats.get(key, {}).get('n', 0))
    prospect = state.get('academy')
    dev = prospect and prospect.get('development')
    youth = prospect['player'] if dev else None
    rank = next(row['rank'] for row in season.table(state['standings']) if row['team'] == mine)
    choices = []

    def can(kind, denominator=1):
        return kind not in used and talents.draw(state, 'event', kind, day).randrange(denominator) == 0

    def add(kind, player, **details):
        def leader(key):
            age=transactions.identity(state,mine,key)['age']
            primary=transactions.primary_position(state,mine,key,roster[key])
            return talents.role_note(state,key,age,talents.secondary(state,key,primary))=='리더형'

        partner = next((key for key in players if key != player and leader(key)), None)
        partner = partner or next(key for key in players if key != player)
        choices.append(dict(kind=kind, player=player, partner=partner, day=day, status='offered', **details))

    def recent(player):
        raw = stats.get(player, {})
        baseline = before.get(player, {})
        return records.display({key: value-baseline.get(key,0) for key,value in raw.items()}, 'batter')

    if not state.get('dynasty') and can('injury', 5):
        for player in reversed(players):
            line = recent(player)
            if line['n'] >= 105 and line['n'] >= stats[player]['n'] / 6:
                slot = roster[player]
                primary = transactions.primary_position(state, mine, player, slot)
                groups = positions.scouting_pools(state['seed'])
                reserves = [key for key in groups[primary] if key not in state['names']]
                if reserves:
                    add('injury', player, reserve=talents.draw(state,'injury-reserve',day).choice(reserves),
                        natural=primary, slot=slot, pa=line['n'])
                    break
    if dev and prospect['level']==2 and not dev['boost'] and day>=60 and can('awakening'):
        add('awakening', youth, goal=36, path=dev['path'])
    if day>=60 and can('position', 2):
        candidates = [youth] if youth else players
        for player in candidates:
            if player and stats.get(player, {}).get('n', 0)>=44 and (position:=talents.unexplored(state,player)):
                add('position', player, position=position, goal=8)
                break
    if can('veteran', 2):
        candidates = [(line['avg'], key) for key in players if transactions.identity(state,mine,key)['age']>=28
                      and (line:=recent(key))['n']>=75 and line['avg'] is not None and line['avg']<=.235]
        if candidates:
            average, player = min(candidates)
            add('veteran', player, avg=average, goal=.255)
    if (day in (60, 90, 120) or state.get('dynasty') and day>=54) and can('rival', 2):
        teams = season.table(state['standings'])
        schedule = season.schedule(state['seed'],by_series=state['series_schedule'])
        upcoming = [away if home==mine else home for fixtures in schedule[day:day+15]
                    for away,home in fixtures if mine in (away,home)]
        for row in sorted(teams,key=lambda item:abs(rank-item['rank'])):
            rival = row['team']
            if rival==mine or abs(rank-row['rank'])>2 or upcoming.count(rival)<2:
                continue
            previous = [game for game in state['results'] if game['opponent']==season.TEAMS[rival]][-3:]
            if len(previous)>=2 and abs(sum(g['scored']>g['allowed'] for g in previous) -
                                        sum(g['scored']<g['allowed'] for g in previous))<=1:
                add('rival', players[0], opponent=season.TEAMS[rival], rival_rank=row['rank'], goal=2)
                break
    if dev and prospect['level']<2 and stats.get(youth,{}).get('n',0)>=12 and can('training', 2):
        add('training', youth, goal=36)
    if day>=90 and can('club', 2):
        applicant = youth or min(players,key=lambda key:transactions.identity(state,mine,key)['age'])
        if applicant in roster or youth:
            add('club', applicant, rank=rank, goal=60, win_goal=14 if rank<=5 else 12)

    return choices


def start(state, event, choice):
    reserve_target = event['player']
    if choice=='support':
        return event['partner'], 15, ('other','hit_other',.005)
    if choice=='contend':
        event['initial_w'] = state['standings'][state['team']]['w']
        reserve_target = event['partner']
    if choice=='work':
        state['academy']['development']['focus_until'] = event['day']+TIMES[choice]
    if choice in ('attack','discipline') and state.get('rival_team') is None:
        state['rival_team'] = event['opponent']
    return reserve_target, TIMES[choice], EFFECTS.get(choice)


def evaluate(state, event, result, day, game, game_roster):
    """Return a reward when its supporting play has happened."""
    choice = event['choice']
    ended = day==event['end']
    if choice=='push' and ended and result['n']>=event['goal'] and result['hits']>=6:
        prospect = state['academy']
        odds = {'late': 3, 'genius': 3, 'steady': 2, 'utility': 2}
        if talents.draw(state,'breakthrough-v2',event['player']).randrange(5)<odds[event['path']]:
            talents.breakthrough(prospect,day,state['stats'][event['player']]['n'])
            return 'awakening'
    elif choice=='convert':
        if game_roster.get(event['position'])==event['player']:
            event['starts'] = event.get('starts',0)+1
        if ended and event.get('starts',0)>=event['goal']:
            talents.teach(state,event['player'],event['position'])
            return 'position'
    elif choice=='rebuild' and ended and result['n']>=35 and result['avg'] is not None and result['avg']>=event['goal']:
        return 'veteran'
    elif choice in ('attack','discipline'):
        if game['opponent']==event['opponent'] and game['scored']>game['allowed']:
            event['wins'] = event.get('wins',0)+1
        if ended and event.get('wins',0)>=event['goal']:
            return 'rival'
    elif choice=='work' and ended and result['n']>=event['goal']:
        return 'training'
    elif choice=='rest' and game.get('assignment',{}).get('out')==event['player']:
        event['rested'] = event.get('rested',0)+1
    elif choice=='contend' and ended and state['standings'][state['team']]['w']-event['initial_w']>=event['win_goal']:
        return 'club'
    elif choice=='invest' and ended and result['n']>=event['goal']:
        return 'club'
    return None


def active_roster(state, roster, day):
    """Return the one-game defensive assignment and in-game availability notes."""
    for event in state.get('season_events', ()):
        if event['status']!='active' or not event['day']<day<=event['end']:
            continue
        player = event['player']
        current = next((slot for slot,key in roster.items() if key==player), None)
        if not current:
            continue
        if event['choice']=='rest':
            reserve = event['reserve']
            if reserve in roster.values():
                reserve = next(key for key in positions.scouting_pools(state['seed'])[event['natural']]
                               if key not in roster.values() and key!=player)
            state['player_positions'].setdefault(reserve,event['natural'])
            state['player_slots'][reserve] = current
            return {**roster,current:reserve}, {'out':player, 'in':reserve}
        if event['choice']=='convert' and event['position']!=current:
            position = event['position']
            return {**roster,current:roster[position],position:player}, {'position':position, 'player':player}
    return roster, None
