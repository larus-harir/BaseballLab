"""Decision windows driven by the manager club's own scorebook."""
from . import academy, decision_options, dynasty, dynasty_events, opportunities, records, season, talents

SUPPORT = ('other', 'hit_other', .005)
MENTOR = {'contact': ('other', 'hit_other', .003), 'power': ('other', 'home_run', .002)}
ADJUSTMENTS = {'patient': ('hit_other', 'walk', .008), 'power': ('walk', 'home_run', .004)}
RECORD_GAMES = decision_options.duration('chase')


def batting_line(stats, player, before=None):
    line = stats.get(player, {})
    before = before or {}
    return records.display({key: value - before.get(key, 0) for key, value in line.items()}, 'batter')


def offer(state, before,*,review=False):
    day = state['day']
    if not review and day not in (30, 60, 90, 120):
        return
    events = state.setdefault('season_events', [])
    used = {event['kind'] for event in events}
    if review and (event:=dynasty_events.proposal(state,used,before)):
        events.append(event)
        return
    standard = standard_offer(state,before,used)
    choices = [standard] if standard else []
    if talents.enabled(state):
        choices.extend(opportunities.draft_offers(state,before,used))
    if choices:
        urgent = next((event for event in choices if event['kind']=='injury'),None)
        proposal = urgent or talents.draw(state,'event-order',day).choice(choices)
        events.append(proposal)


def standard_offer(state,before,used):
    day = state['day']
    stats = state['stats']
    starters = [state['roster'][slot] for slot in state['batting']]
    prospect = state.get('academy')
    if 'mentor' not in used and prospect and prospect['level'] and stats.get(prospect['player'], {}).get('n'):
        player = prospect['player']
        return {'kind': 'mentor', 'day': day, 'player': player,
                       'partner': support_player(starters, stats, player),
                       'goal': min(72, (season.GAMES - day) * 2 + 12),
                       'skill': 'power' if academy.PROGRAMS[prospect['program']]['event'] == 'home_run' else 'contact',
                       'status': 'offered'}
    if 'record' not in used and day >= 60:
        candidates = []
        for player in starters:
            line = batting_line(stats, player)
            for metric, minimum, maximum, goal in (('hr', 17, 18, 20), ('hits', 88, 94, 100)):
                count = line[metric]
                if minimum <= count <= maximum:
                    pace = count * RECORD_GAMES * 4 / line['n']
                    distance = abs(pace - (goal - count)) / pace
                    candidates.append((distance, player, metric, goal, count))
        if candidates:
            _, player, metric, goal, count = min(candidates)
            return {'kind': 'record', 'day': day, 'player': player,
                           'partner': support_player(starters, stats, player),
                           'metric': metric, 'goal': goal, 'count': count, 'status': 'offered'}
    if 'slump' not in used:
        lines = [(batting_line(stats, player, before.get(player)), player) for player in starters]
        qualified = [(line['avg'], player, line['n']) for line, player in lines
                     if line['n'] >= 65 and line['avg'] is not None and line['avg'] <= .220]
        if qualified:
            avg, player, pa = min(qualified)
            return {'kind': 'slump', 'day': day, 'player': player,
                    'avg': avg, 'pa': pa, 'status': 'offered'}


def support_player(starters, stats, exclude):
    return max((player for player in starters if player != exclude),
               key=lambda player: batting_line(stats, player)['n'])


def accept(state, day, choice):
    event = pending(state)
    if event is None or event['day'] != day or state['day'] != day:
        raise ValueError('이 사건의 결정 시간이 지났습니다.')
    if choice == 'skip':
        if event['kind']=='strain':
            raise ValueError('부상 선수의 기용 방식을 선택하세요.')
        if event['kind']=='injury':
            choice='managed'
        else:
            event['status'] = 'skipped'
            return
    kind = event['kind']
    choices={**opportunities.OPTIONS,**dynasty_events.CHOICES,'mentor': ('field', 'support'), 'record': ('chase', 'support'),
             'slump': ('patient', 'power')}
    if choice not in choices[kind]:
        raise ValueError('가능한 선택지를 골라 주세요.')
    if kind in dynasty_events.CHOICES:
        player, duration, tactic = dynasty_events.start(state,event,choice)
    elif kind in opportunities.OPTIONS:
        player, duration, tactic = opportunities.start(state,event,choice)
    elif choice == 'support':
        player, duration, tactic = event['partner'], decision_options.duration(choice), SUPPORT
    elif choice == 'field':
        player, duration, tactic = event['player'], decision_options.duration(choice), None
    elif choice == 'chase':
        player, duration = event['player'], decision_options.duration(choice)
        tactic = ('other', 'home_run' if event['metric'] == 'hr' else 'hit_other', .004)
    else:
        player, duration, tactic = event['player'], decision_options.duration(choice), ADJUSTMENTS[choice]
    event.update(choice=choice, target=player, end=min(season.GAMES, day + duration),
                 tactic=list(tactic) if tactic else None, before=state['stats'].get(player, {}).copy(), status='active')
    if not duration:
        event.update(status='complete',resolved_day=day,result={},reward='farm_refined' if choice=='refine' else None)


def pending(state):
    return next((event for event in state.get('season_events', ()) if event['status'] == 'offered'), None)


def skip_pending(state):
    if event := pending(state):
        accept(state,state['day'],'skip')


def settle(state, day, game=None, game_roster=None):
    for event in state.get('season_events', ()):
        if event['status'] != 'active':
            continue
        result = progress(state, event)
        choice = event['choice']
        reward = None
        if choice == 'field' and result['n'] >= event['goal']:
            reward = 'mentor'
        elif choice == 'chase' and result['total'] >= event['goal']:
            reward = 'record'
        elif event['kind'] in dynasty_events.CHOICES:
            reward = dynasty_events.settle(state,event,result,day,game)
            result.update(event_progress(state,event))
        elif event['kind'] in opportunities.OPTIONS:
            reward = opportunities.evaluate(state,event,result,day,game,game_roster)
            result.update(event_progress(state,event))
        if day == event['end'] or reward:
            if choice in ADJUSTMENTS and result['n'] >= 20 and result['avg'] is not None and result['avg'] >= .250:
                reward = 'rebound'
            event.update(status='complete', resolved_day=day, result=result, reward=reward)


def progress(state, event):
    stats = state['stats']
    player = event['target']
    line = batting_line(stats, player, event['before'])
    result = {key: line[key] for key in ('n', 'avg', 'hits', 'hr', 'bb')}
    if event['choice'] == 'chase':
        result['total'] = batting_line(stats, player)[event['metric']]
    result.update(event_progress(state,event))
    return result


def event_progress(state,event):
    choice=event['choice']
    if choice=='convert':return {'starts':event.get('starts',0)}
    if choice in ('rest','recover'):return {'rested':event.get('rested',0)}
    if choice in ('attack','discipline'):return {'wins':event.get('wins',0)}
    if choice=='contend':return {'wins':state['standings'][state['team']]['w']-event['initial_w']}
    return dynasty_events.progress(state,event) if choice in ('push_table',) else {}


def tactics(state, day, *, postseason=False, opponent=None):
    result = {key:list(moves) for key,moves in dynasty.effects(state).items()}
    for key,moves in talents.tactics(state).items():
        result.setdefault(key,[]).extend(moves)
    for event in state.get('season_events', ()):
        tactic = None
        if event.get('reward') == 'mentor':
            tactic = MENTOR.get(event['skill'], MENTOR['contact'])
        elif event.get('reward')=='veteran':
            tactic = ('other','hit_other',.003)
        elif not postseason and event['day'] < day <= event.get('end', 0):
            if event['kind']=='rival' and event['opponent']!=opponent:
                continue
            if event['status'] == 'active' or event['choice'] == 'chase':
                tactic = event['tactic']
        if tactic:
            result.setdefault(event['target'], []).append(tuple(tactic))
    return {player: tuple(shifts) for player, shifts in result.items()}


def view(state, identify):
    def public(event):
        entry = {key: value for key, value in event.items() if key not in ('before', 'tactic', 'grades_before')}
        for field in ('player', 'partner', 'target', 'reserve'):
            if field in entry:
                entry[f'{field}_id'] = entry[field]
                entry[field] = identify(entry[field])
        if event['status']=='offered':
            entry['options']=decision_options.options({**event,'partner_name':entry.get('partner','동료 선수'),
                                                         'reserve_name':entry.get('reserve','백업')},
                                                        extended='farm' in state.get('dynasty',{}))
        elif event['status'] == 'active':
            entry['result'] = progress(state, event)
        return entry

    return [public(event) for event in state.get('season_events', ())]
