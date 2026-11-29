"""Local saved seasons and validated game actions."""
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
from random import Random
import re
import secrets
from threading import RLock

from baseball_lab.data.lineage import write_json
from baseball_lab.data.protection import private
from . import academy,career,development,opportunities,positions,postseason,presentation,records,season,season_events,skills,talents,transactions

FOCUS_LIMIT=3
FORMAT='kbo-manager-season-v1'


class ManagerStore:
    def __init__(self,root):
        self.root=Path(root).resolve()
        self.directory=self.root/'outputs'/'manager'
        self.lock=RLock()

    def _file(self,session):
        if not isinstance(session,str) or not re.fullmatch('[0-9a-f]{24}',session):
            raise ValueError('시즌 주소가 올바르지 않습니다.')
        path=self.directory/f'{session}.json'
        if self.directory.is_symlink() or path.is_symlink() or not path.resolve().is_relative_to(self.root):
            raise ValueError('시즌 저장 위치를 확인하세요.')
        return path

    def _read(self,session):
        file=self._file(session)
        if not file.is_file():raise ValueError('저장된 시즌을 찾을 수 없습니다.')
        state=json.loads(file.read_text(encoding='utf-8'))
        if state['schema']!=FORMAT or state['sources']!=season.source_signature():
            raise ValueError('이 시즌을 만든 자료 또는 모형 버전이 다릅니다.')
        return state

    def view(self,session=None):
        if session is None:
            return {'year':season.YEAR,'teams':season.TEAMS,'games':season.GAMES,'block':season.BLOCK}
        with self.lock:return visible(self._read(session))

    def career(self):
        seasons=[]
        if not self.directory.is_symlink():
            files=tuple(self.directory.glob('*.json'))
            for file in files:
                try:
                    path=self._file(file.stem)
                    state=json.loads(path.read_text(encoding='utf-8'))
                    if (state.get('schema')!=FORMAT or state.get('id')!=path.stem
                            or not state.get('postseason',{}).get('champion')):
                        continue
                    record=state.get('career_record')
                    if record is None:
                        if state['sources']!=season.source_signature():
                            continue
                        record=career.snapshot(state)
                        record['finished']=datetime.fromtimestamp(path.stat().st_mtime,timezone.utc).isoformat()
                    seasons.append(record)
                except (ValueError,KeyError,TypeError,OSError):
                    continue
        return career.book(seasons)

    def change(self,request):
        if not isinstance(request,dict):raise ValueError('시즌 요청을 확인하세요.')
        action=request.get('action')
        with self.lock:
            if action=='create':
                team=request.get('team');name=request.get('name','')
                if not isinstance(team,str) or team not in season.TEAMS:
                    raise ValueError('대신할 팀을 선택하세요.')
                if not isinstance(name,str) or not 1<=len(name.strip())<=18 or not name.isprintable():
                    raise ValueError('팀 이름은 1~18자로 입력하세요.')
                state=new_season(team,name.strip())
            else:
                state=self._read(request.get('id'))
                supplied=request.get('revision')
                if type(supplied) is not int or supplied!=state['revision']:
                    raise ValueError('다른 화면에서 시즌이 바뀌었습니다. 새로고침하세요.')
                apply(state,action,request)
            if state.get('postseason',{}).get('champion') and 'career_record' not in state:
                state['career_record']=career.snapshot(state)
                state['career_record']['finished']=datetime.now(timezone.utc).isoformat()
            state['revision']+=1
            view=visible(state)
            file=self._file(state['id'])
            private(self.directory,directory=True)
            write_json(file,state,compact=True)
            return view


def new_season(team,name,*,version=2):
    return {'schema':FORMAT,'sources':season.source_signature(),'id':secrets.token_hex(12),
            'manager_version':version,
            'seed':secrets.randbits(64),'revision':0,'team':team,'name':name,'day':0,'roster':{},'series_schedule':True,
            'batting':list(season.POSITIONS),'rotation':list(season.SLOTS[9:14]),'focus':{},'names':{},
            'standings':{key:dict(w=0,d=0,l=0,rf=0,ra=0) for key in season.TEAMS},
            'stats':{},'results':[],'event':None,'transfer':False,'league_stats':{},'player_slots':{},
            'scorebook':True,'trades':[],'origins':{},'draft_classics':True,'player_positions':{},
            'club_story':{'opening':None,'moves':[],'checkpoints':[]}}


def draft_slot(state):
    roster=state['roster'];selected=state.get('draft_slot')
    return selected if selected in season.SLOTS and selected not in roster else next((s for s in season.SLOTS if s not in roster),None)


def card(state,key,*,primary=None,slot='',team=None):
    team=state['team'] if team is None else team
    profile=season.league()[0][key]
    focus=state['focus'].get(key,'')
    primary=primary or transactions.primary_position(state,team,key,slot)
    mine=team==state['team']
    secondary=(talents.secondary(state,key,primary) if mine else positions.utility(state['seed'],key,primary)
               ) if profile['year']==season.YEAR else ()
    fielding=skills.fielding_ratings(state['seed']).get(key)
    running=skills.running_ratings().get(key) if fielding is not None else None
    field_grades={}
    if fielding is not None:
        for position in positions.FIELD:
            status=positions.fit(position,primary,secondary)
            field_grades[position]={'fit':status,'grade':presentation.grade_letter(fielding*positions.FACTORS[status])}
        if slot in positions.FIELD:
            fielding*=positions.FACTORS[field_grades[slot]['fit']]
    ability_growth=academy.bonuses(state).get(key) if mine and talents.enabled(state) else None
    abilities,training=presentation.scouting(profile,focus,fielding,running,growth=ability_growth)
    growth=state.get('club_story',{}).get('trial')
    team_stats=state['stats'] if team==state['team'] else state.get('league_stats',{}).get(team,{})
    stats=team_stats.get(key,{})
    playoff_stats=state.get('postseason',{}).get('stats',{}).get(key,{})
    full=bool(state.get('scorebook'))
    identity=transactions.identity(state,team,key)
    trait=talents.role_note(state,key,identity['age'],secondary) if mine and profile['role']=='batter' else None
    return {'id':key,**identity,'role':profile['role'],'trait':trait,
            'position':primary,'secondary':secondary,'assignment':slot,'field_grades':field_grades,
            'abilities':abilities,'training':training,'focus':focus,
            'growth':growth if team==state['team'] and growth and key==growth['player'] else None,
            'stats':records.display(stats,profile['role'],full),
            'playoff_stats':records.display(playoff_stats,profile['role'],full)}


def bracket(state):
    return state.get('postseason') or postseason.start(state['standings'],state['seed'])


def uses_series_schedule(state):
    # Older saves can switch schedules until their first game has been played.
    return state.get('series_schedule',state['day']==0)


def games_to_checkpoint(day):
    return min(season.BLOCK-day%season.BLOCK,season.GAMES-day)


def series_step(state):
    day=state['day']
    if day>=season.GAMES or not uses_series_schedule(state):
        return 0
    size,game=season.series_game(day+1)
    return min(size-game+1,games_to_checkpoint(day))


def upcoming_fixtures(state):
    start=state['day']
    if start>=season.GAMES:
        return []
    by_series=uses_series_schedule(state)
    schedule=season.schedule(state['seed'],by_series=by_series)
    dates=transactions.calendar()
    mine=state['team'];rotation=state['rotation'];roster=state['roster']
    fixtures=[]
    for index in range(start,min(start+3,season.GAMES)):
        away,home=next(pair for pair in schedule[index] if mine in pair)
        starter=roster[rotation[index%len(rotation)]]
        rival=away if home==mine else home
        fixture={'day':index+1,'date':dates[index].isoformat(),
                 'opponent':season.TEAMS[rival],'opponent_team':rival,
                 'home':home==mine,'starter':transactions.identity(state,mine,starter)['name']}
        if by_series:
            fixture['series_size'],fixture['series_game']=season.series_game(index+1)
        fixtures.append(fixture)
    return fixtures


def postseason_preview(state,cup):
    next_game=cup['next']
    if not next_game or state['team'] not in next_game['teams']:
        return
    rosters=configured_teams(state)
    day=postseason.game_day(cup)
    series=cup['rounds'][-1]
    next_game['starters']=[transactions.identity(state,team,rosters[team][1][(day-1)%5])['name']
                           for team in next_game['teams']]
    next_game['conditions']=postseason.conditions(series,state['team'])


def name_scenes(state,game):
    teams=game['away'],game['home']
    for scene in game.get('scenes',()):
        side=scene['side']
        scene['batter_name']=transactions.identity(state,teams[side],scene['batter'])['name']
        scene['pitcher_name']=transactions.identity(state,teams[1-side],scene['pitcher'])['name']


def academy_view(state, draft):
    if draft or not state.get('club_story') or not uses_series_schedule(state):return None
    prospect=state.get('academy')
    if prospect:
        key=prospect['player'];slot=prospect['slot']
        lineup_slot=next((position for position,player in state['roster'].items() if player==key),None)
        path=talents.projection(prospect) if 'development' in prospect else academy.PROGRAMS[prospect['program']]
        return {'prospect':{**{k:v for k,v in prospect.items() if k!='development'},
                             'card':card(state,key,slot=lineup_slot or slot),'path':path,
                             'slots':academy.slots(state,key),'lineup_slot':lineup_slot,
                             'next_start':state['day']<season.GAMES and academy.starts_on(prospect,state['day']+1)}}
    options=academy.candidates(state)
    return {'choices':[{**card(state,key,primary=primary),
                         'path':talents.describe(talents.prospect_path(state,key,program,state['day']))
                         if talents.enabled(state) else academy.PROGRAMS[program]}
                       for key,primary,program in options]} if options else None


def visible(state):
    roster=state['roster']
    slot=draft_slot(state)
    standings=season.table(state['standings'])
    for row in standings:
        if row['team']==state['team']:row['name']=state['name']
    cup=postseason.view(bracket(state),state['team']) if state['day']==season.GAMES else None
    if cup:
        postseason_preview(state,cup)
        for series in cup['rounds']:
            for game in series['games']:
                if 'highlights' in game:game['highlights']=named_highlights(state,game['highlights'])
                name_scenes(state,game)
    league=records.league_rows(state) if state['day'] else []
    event={k:v for k,v in state['event'].items() if k!='roster_event'} if state['event'] else None
    if event and 'highlights' in event:event['highlights']=named_highlights(state,event['highlights'])
    cards={s:card(state,k,slot=s) for s,k in roster.items()}
    return {'id':state['id'],'revision':state['revision'],'name':state['name'],'team':state['team'],
            'replaced':season.TEAMS[state['team']],'day':state['day'],'games':season.GAMES,'year':season.YEAR,
            'next':games_to_checkpoint(state['day']),'series_next':series_step(state),
            'focus_limit':FOCUS_LIMIT,'focus_used':len(state['focus']),
            'slots':season.SLOTS,'batting':state['batting'],'rotation':state['rotation'],
            'roster':cards,'draft':slot,
            'choices':[card(state,key,primary=primary) for key,primary in transactions.draft_choices(state,slot)] if slot else [],
            'roster_event':roster_event(state),'league_players':records.public_rows(league),
            'standings':standings,'event':event,
            'rival':state.get('rival_team'),
            'results':state['results'],'upcoming':[] if slot else upcoming_fixtures(state),
            'club_story':state.get('club_story'),
            'season_events':season_events.view(state,lambda key:transactions.identity(state,state['team'],key)['name']),
            'trial_progress':development.trial_progress(state),
            'dugout':academy_view(state,slot),
            'postseason':cup,'season_report':season_report(state,cup,league) if cup and cup['champion'] else None}


def named_highlights(state, rows):
    return [{**row,'name':transactions.identity(state,state['team'],row['id'])['name']} for row in rows]


def roster_event(state):
    event=transactions.checkpoint(state)
    if event is None:return None
    offer=transactions.available_offer(state,event)
    trades=state.get('trades',[])
    last=trades[-1] if trades and trades[-1]['day']==state['day'] else None
    proposal=offer or last
    trade_card=None
    if proposal:
        team=proposal['team']
        own_slot=proposal.get('own_slot',proposal['slot'])
        received=card(state,proposal['in'],team=state['team'] if last else team,slot=own_slot)
        trade_card={'team':team,'slot':own_slot,'in':received,
                    'out':card(state,proposal['out'],slot=own_slot),'completed':last is not None}
    reserves=[]
    if not state['transfer']:
        primaries=transactions.reserve_positions(state,event)
        for key in event['reserves']:
            primary=primaries[key]
            slots=[slot for slot in season.SLOTS if slot in state['roster'] and positions.callup_allowed(slot,primary)]
            reserves.append({**card(state,key,primary=primary),'slots':slots,
                             'trial_available':development.eligible(state,season.league()[0][key])})
    following=min(state['day']+season.BLOCK,season.GAMES)
    return {'reserves':reserves,
            'proposal':trade_card,'deadline':transactions.TRADE_DEADLINE.isoformat(),
            'date':transactions.calendar()[state['day']-1].isoformat(),'called':event.get('called'),
            'trial_target':min(development.MIN_APPEARANCES,3*(following-state['day'])),
            'trial_end':following}


def season_report(state,cup,league):
    team=state['team']
    slots={**state.get('player_slots',{}),**{key:slot for slot,key in state['roster'].items()}}
    players=[]
    for key in state['stats']:
        item=card(state,key)
        item['slot']=slots.get(key,'')
        if item['stats']['n']:players.append(item)
    games=[game for series in cup['rounds'] for game in series['games'] if team in (game['away'],game['home'])]
    wins=sum(g['a']!=g['h'] and team==(g['away'] if g['a']>g['h'] else g['home']) for g in games)
    draws=sum(g['a']==g['h'] for g in games)
    awards=records.season_awards(league,bool(state.get('scorebook'))) if 'league_stats' in state else None
    summary=state.get('career_record') or career.snapshot(state,awards)
    return {'players':players,'playoff_w':wins,'playoff_l':len(games)-wins-draws,'playoff_d':draws,
            'awards':awards,'medals':career.medals(summary['achievements'])}


def pick(state,slot,key,focus):
    choices=dict(transactions.draft_choices(state,slot))
    if not isinstance(key,str) or key not in choices:
        raise ValueError('이번에 제시된 선수 중 한 명을 선택하세요.')
    register(state,slot,key,focus,choices[key])


def register(state,slot,key,focus,primary):
    previous=state['roster'].get(slot)
    state['focus'].pop(previous,None)
    set_focus(state,key,focus)
    state['roster'][slot]=key
    state.setdefault('player_positions',{})[key]=primary
    state['names'][key]=transactions.identity(state,state['team'],key)['name']
    if 'player_slots' in state:state['player_slots'][key]=slot


def remember_move(state,kind,slot,incoming,outgoing):
    if club:=state.get('club_story'):
        name=lambda key:transactions.identity(state,state['team'],key)['name']
        club['moves'].append({'kind':kind,'day':state['day'],'slot':slot,'player':incoming,
                             'name':name(incoming),'out':name(outgoing)})


def set_focus(state,key,focus):
    if not isinstance(focus,str):raise ValueError('훈련 항목을 선택하세요.')
    if not focus:
        state['focus'].pop(key,None)
        return
    if focus not in {item['id'] for item in card(state,key)['training']}:
        raise ValueError('이 선수에게 적용할 수 있는 훈련을 고르세요.')
    if key not in state['focus'] and len(state['focus'])>=FOCUS_LIMIT:
        raise ValueError('집중 훈련은 세 명까지 지정할 수 있습니다.')
    state['focus'][key]=focus


def apply(state,action,request):
    if state['day']==season.GAMES:
        cup=bracket(state)
        if action=='playoff':
            if cup['champion']:raise ValueError('포스트시즌이 끝났습니다.')
            progress_postseason(state,cup,configured_teams(state),play_user=True)
            return
        if action not in ('lineup','field_swap','focus','academy_promote') or not postseason.view(cup,state['team'])['active'] or cup['champion']:
            raise ValueError('정규시즌이 끝났습니다.')
    roster=state['roster']
    slot=draft_slot(state)
    if action=='draft_slot' and slot:
        destination=request.get('slot')
        if destination not in season.SLOTS or destination in roster:
            raise ValueError('비어 있는 포지션을 선택하세요.')
        state['draft_slot']=destination
        return
    if action=='draft' and slot:
        pick(state,slot,request.get('player'),request.get('focus',''))
        return
    if action=='quick_draft' and slot:
        for missing in (s for s in season.SLOTS if s not in roster):
            key,primary=transactions.draft_choices(state,missing)[0]
            register(state,missing,key,'',primary)
        return
    if slot:raise ValueError('선수 선발을 마쳐 주세요.')
    if action=='event_choice':
        season_events.accept(state,request.get('day'),request.get('choice'))
    elif action=='academy_sign':
        player=request.get('player')
        options=academy.candidates(state) if state.get('club_story') and uses_series_schedule(state) else []
        choice=next((row for row in options if row[0]==player),None)
        if not choice:raise ValueError('이번 영입 후보 중 한 명을 고르세요.')
        academy.sign(state,*choice)
    elif action=='academy_plan':
        academy.plan(state,request.get('slot'),request.get('mode'))
    elif action=='academy_promote':
        prospect=state.get('academy')
        if not prospect or not prospect['level'] or prospect['promoted'] is not None:
            raise ValueError('첫 성장을 이룬 육성 선수만 승격할 수 있습니다.')
        key=prospect['player'];slot=prospect['slot'];outgoing=roster[slot]
        register(state,slot,key,'',state['player_positions'][key])
        remember_move(state,'주전 승격',slot,key,outgoing)
        prospect['promoted']=state['day']
    elif action=='lineup':
        for key,required in (('batting',season.POSITIONS),('rotation',season.SLOTS[9:14])):
            order=request.get(key)
            if not isinstance(order,list) or not all(isinstance(x,str) for x in order) or Counter(order)!=Counter(required):
                raise ValueError('타순 또는 선발 순서에 빠지거나 중복된 자리가 있습니다.')
            state[key]=order
    elif action=='field_swap':
        swap_fielders(state,request.get('first'),request.get('second'))
    elif action=='focus':
        key=request.get('player')
        if key not in roster.values():raise ValueError('현재 명단에서 선수를 선택하세요.')
        set_focus(state,key,request.get('focus',''))
    elif action=='callup':
        event=transactions.checkpoint(state);slot=request.get('slot');key=request.get('player')
        if not event or state['transfer'] or not isinstance(slot,str) or slot not in roster or key not in event['reserves']:
            raise ValueError('이번 점검에서 2군 후보 한 명을 콜업할 수 있습니다.')
        primary=transactions.reserve_positions(state,event)[key]
        if not positions.callup_allowed(slot,primary):
            raise ValueError('선수의 주 포지션을 선택하세요. 타자는 지명타자로도 콜업할 수 있습니다.')
        trial=request.get('trial') is True
        if trial and not development.eligible(state,season.league()[0][key]):
            raise ValueError('이번 시즌 성장 기회를 지정할 수 없는 선수입니다.')
        skill=request.get('growth_focus','contact')
        if trial and (not isinstance(skill,str) or skill not in development.BONUSES):
            raise ValueError('육성 방향을 선택하세요.')
        outgoing=roster[slot]
        register(state,slot,key,'',primary)
        if trial:
            development.start_trial(state,key,state['names'][key],min(state['day']+season.BLOCK,season.GAMES),skill)
        remember_move(state,'콜업',slot,key,outgoing)
        state['transfer']=True
        event['called']={'name':state['names'][key],'slot':slot}
        state['event']['roster_event']=event
    elif action=='trade':
        event=transactions.checkpoint(state)
        if not event or transactions.calendar()[state['day']-1]>transactions.TRADE_DEADLINE:
            raise ValueError('트레이드는 7월 31일까지 가능합니다.')
        proposal=transactions.available_offer(state,event)
        if not proposal:raise ValueError('수락할 수 있는 트레이드 제안이 없습니다.')
        trade(state,proposal)
        event['traded']=True
        state['event']['roster_event']=event
    elif action in ('advance','series'):advance(state,series_only=action=='series')
    else:raise ValueError('현재 할 수 있는 작업을 선택하세요.')


def swap_fielders(state,first,second):
    if first not in season.POSITIONS or second not in season.POSITIONS or first==second:
        raise ValueError('서로 다른 타자 포지션 두 곳을 선택하세요.')
    roster=state['roster']
    for slot in (first,second):
        key=roster[slot]
        primary=transactions.primary_position(state,state['team'],key,slot)
        state.setdefault('player_positions',{}).setdefault(key,primary)
        state.setdefault('player_slots',{}).setdefault(key,slot)
    roster[first],roster[second]=roster[second],roster[first]
    swapped={first:second,second:first}
    state['batting']=[swapped.get(slot,slot) for slot in state['batting']]
    state['field_rules']=True


def fielders(state,team,roster):
    for slot in positions.FIELD:
        key=roster[slot]
        primary=transactions.primary_position(state,team,key,slot)
        secondary=(talents.secondary(state,key,primary) if team==state['team'] else
                   positions.utility(state['seed'],key,primary)) if season.league()[0][key]['year']==season.YEAR else ()
        yield slot,key,positions.FACTORS[positions.fit(slot,primary,secondary)]


def configured_teams(state):
    rosters={}
    for team in season.TEAMS:
        roster=transactions.rival_roster(state,team)
        rosters[team]=([roster[s] for s in season.POSITIONS],[roster[s] for s in season.SLOTS[9:]],{},False,
                       tuple(fielders(state,team,roster)))
    rosters[state['team']]=configured_club(state,state['roster'])
    return rosters


def configured_club(state,roster,batting=None):
    return (batting if batting is not None else [roster[s] for s in state['batting']],
                   [roster[s] for s in (*state['rotation'],*season.SLOTS[14:])],state['focus'],True,
                   tuple(fielders(state,state['team'],roster)))


def trade(state,proposal):
    mine,rival=state['team'],proposal['team']
    outgoing,incoming=proposal['out'],proposal['in']
    primary=transactions.primary_position(state,rival,incoming,proposal['slot'])
    outgoing_primary=transactions.primary_position(state,mine,outgoing,proposal['own_slot'])
    state.setdefault('player_positions',{}).setdefault(outgoing,outgoing_primary)
    origins=state.setdefault('origins',{})
    origins.setdefault(rival,{})[outgoing]=transactions.origin(state,mine,outgoing)
    origins.setdefault(mine,{})[incoming]=transactions.origin(state,rival,incoming)
    register(state,proposal['own_slot'],incoming,'',primary)
    remember_move(state,'트레이드',proposal['own_slot'],incoming,outgoing)
    state.setdefault('trades',[]).append({**proposal,'day':state['day']})


def progress_postseason(state,cup,rosters,*,play_user=False):
    fielding=defense_ratings(state)
    postseason.play_to_next_user_game(cup,rosters,state['seed'],state['team'],fielding,play_user=play_user,
                                    scorebook=bool(state.get('scorebook')),
                                    improved_hitters={**development.improved_hitters(state),**academy.bonuses(state)},
                                    tactics=season_events.tactics(state,state['day'],postseason=True))
    state['postseason']=cup


def my_rank(state):
    return next(r['rank'] for r in season.table(state['standings']) if r['team']==state['team'])


def race_side(state):
    mine=state['team'];standings=state['standings']
    own=season.win_rate(standings[mine])
    cutoff=sorted((season.win_rate(row) for team,row in standings.items() if team!=mine),reverse=True)[4]
    return (own>cutoff)-(own<cutoff)


def end_race_series(state, day):
    club=state['club_story']
    start=club.pop('race_span',None)
    if start is None:return
    side=race_side(state)
    if side and start['side'] and side!=start['side']:
        club['race_turn']={'from':start['from'],'to':day,'before':start['rank'],
                           'after':my_rank(state),'entered':side>0}


def defense_ratings(state):
    return skills.fielding_ratings(state['seed']) if 'league_stats' in state or state.get('field_rules') else None


def advance(state, *, series_only=False):
    start=state['day']
    checkpoint=start+games_to_checkpoint(start)
    step=series_step(state) if series_only else checkpoint-start
    if not step:raise ValueError('진행할 정규시즌 경기가 없습니다.')
    season_events.skip_pending(state)
    end=start+step
    rosters=configured_teams(state);mine=state['team']
    club=state.get('club_story')
    if club is not None and start==0:
        opening=(transactions.identity(state,mine,key) for key in state['roster'].values())
        club['opening']={'classics':[player['name'] for player in opening if player['classic_year']]}
    baseline=state.get('block_start')
    if baseline is None:
        baseline={'day':start,'runs':sum(row['rf'] for row in state['standings'].values()),
                  'rank':my_rank(state) if start else None,
                  'stats':{key:stats.copy() for key,stats in state['stats'].items()}}
    by_series=uses_series_schedule(state)
    state['series_schedule']=by_series
    fixtures=season.schedule(state['seed'],by_series=by_series);cache={};recent=[]
    fielding=defense_ratings(state)
    improved_hitters=development.improved_hitters(state)
    prospect=state.get('academy')
    alternate=None
    base=state['roster']
    planned_roster=None
    if prospect and prospect['promoted'] is None and prospect['mode']!='bench':
        planned_roster={**base,prospect['slot']:prospect['player']}
        alternate=configured_club(state,planned_roster)
    accounts=None
    if 'league_stats' in state:
        accounts={team:state['league_stats'].setdefault(team,{}) for team in season.TEAMS if team!=mine}
        accounts[mine]=state['stats']
    for day in range(start+1,end+1):
        planned=alternate is not None and academy.starts_on(prospect,day)
        growth={**improved_hitters,**academy.bonuses(state)} if prospect else improved_hitters
        daily_roster=planned_roster if planned else base
        game_roster,assignment=opportunities.active_roster(state,daily_roster,day)
        own=alternate if planned else rosters[mine]
        if assignment:
            order=own[0] if 'position' in assignment else None
            own=configured_club(state,game_roster,order)
        elif state.get('learned_positions'):
            own=configured_club(state,game_roster)
        track_growth=prospect and 'development' in prospect
        before_growth=state['stats'].get(prospect['player'],{}).copy() if track_growth else {}
        track_race=club is not None and by_series and day>90
        if track_race:
            size,number=season.series_game(day)
            if number==1:club['race_span']={'from':day,'rank':my_rank(state),'side':race_side(state)}
        for away,home in fixtures[day-1]:
            seed=f'{state["seed"]}:{day}:{away}:{home}'
            innings=[] if mine in (away,home) else None
            match_accounts=(accounts[away],accounts[home]) if accounts is not None else None
            opponent=season.TEAMS[away if home==mine else home] if innings is not None else None
            a,h=season.play(own if away==mine else rosters[away],
                            own if home==mine else rosters[home],seed,day,cache,state['stats'],innings=innings,
                            fielding=fielding,accounts=match_accounts,scorebook=bool(state.get('scorebook')),
                            improved_hitters=growth,tactics=season_events.tactics(state,day,opponent=opponent) if opponent else None)
            season.record(state['standings'],away,home,a,h)
            if mine in (away,home):
                entry={'day':day,'opponent':opponent,
                       'home':home==mine,'scored':h if home==mine else a,'allowed':a if home==mine else h,'innings':innings}
                if assignment:entry['assignment']=assignment
                recent.append(entry)
                if prospect:
                    started=next((slot for slot,key in game_roster.items() if key==prospect['player']),None)
                    if started:
                        academy.log_start(state,prospect,started)
                        entry['academy_start']={'player':prospect['player'],'slot':started}
        if prospect:
            line=None
            if track_growth:
                after=state['stats'].get(prospect['player'],{})
                raw={key:value-before_growth.get(key,0) for key,value in after.items()}
                line=records.display(raw,'batter')
                line['xbh']=sum(raw.get(key,0) for key in ('double','triple','home_run'))
            academy.develop(state,prospect,day,line)
        season_events.settle(state,day,entry,game_roster)
        if day>=season.BLOCK and talents.enabled(state):
            state['lowest_rank']=max(state.get('lowest_rank',0),my_rank(state))
        if track_race and number==size:end_race_series(state,day)
    state['day']=end;state['results'].extend(recent)
    if end<checkpoint:
        state['block_start']=baseline
        return
    state.pop('block_start',None)
    recent=state['results'][baseline['day']:end]
    w=sum(g['scored']>g['allowed'] for g in recent);l=sum(g['scored']<g['allowed'] for g in recent)
    runs=sum(g['scored'] for g in recent);allowed=sum(g['allowed'] for g in recent)
    average=(sum(row['rf'] for row in state['standings'].values())-baseline['runs'])/len(season.TEAMS)
    if end==season.GAMES:title='정규시즌 종료'
    elif runs<average and average-runs>=allowed-average:title='타선 점검'
    elif allowed>average:title='투수진 점검'
    else:title='전력 점검'
    state['event']={'from':baseline['day']+1,'to':end,'w':w,'l':l,'d':len(recent)-w-l,'rf':runs,'ra':allowed,
                    'league_runs':round(average,1),'title':title,'rank_before':baseline['rank'],'rank':my_rank(state),
                    'highlights':records.highlights(baseline['stats'],state['stats'],bool(state.get('scorebook')))}
    if club is not None:
        club['checkpoints'].append({key:state['event'][key] for key in ('to','rank','w','l','d')})
        if growth:=development.finish_trial(state):state['event']['growth']=growth
        season_events.offer(state,baseline['stats'])
    state['transfer']=False
    if end==season.GAMES:progress_postseason(state,bracket(state),rosters)
    else:state['event']['roster_event']=transactions.prepare(state)
