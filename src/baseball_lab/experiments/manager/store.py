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
from . import command,academy,bullpen,career,development,dynasty,dynasty_events,league_career,lifecycle,opportunities,positions,postseason,presentation,records,season,season_events,skills,talents,transactions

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
        with self.lock:return self._view(self._read(session))

    def _view(self,state):
        view=visible(state)
        if state.get('dynasty',{}).get('offseason'):
            following=dynasty.next_id(state)
            if self._file(following).is_file():
                view['dynasty']['following']=following
        return view

    def player(self,session,key):
        with self.lock:
            state=self._read(session)
            world=lifecycle.league(state)
            league_player=world['players'].get(key) if world and isinstance(key,str) else None
            if league_player is not None:
                return card(state,key,team=league_player['owner'] or state['team'])
            if not isinstance(key,str) or key not in state.get('dynasty',{}).get('players',{}):
                raise ValueError('이 선수의 구단 기록을 찾을 수 없습니다.')
            return card(state,key)

    def career(self,sessions=None):
        seasons=[]
        runs={}
        if not self.directory.is_symlink():
            files=(tuple(self.directory.glob('*.json')) if sessions is None else
                   (self.directory/f'{session}.json' for session in sessions
                    if re.fullmatch('[0-9a-f]{24}',session)))
            for file in files:
                try:
                    path=self._file(file.stem)
                    state=json.loads(path.read_text(encoding='utf-8'))
                    if state.get('schema')!=FORMAT or state.get('id')!=path.stem:
                        continue
                    if club:=state.get('dynasty'):
                        run=club['id']
                        if run not in runs or runs[run]['number']<club['number']:
                            runs[run]={'name':state['name'],'id':state['id'],'number':club['number'],
                                       'status':club['status'],'best':club['best'],
                                       'titles':sum(item['champion'] for item in club['history'])}
                    if not state.get('postseason',{}).get('champion'):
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
        return {**career.book(seasons),'runs':sorted(runs.values(),key=lambda run:(run['name'],run['id']))}

    def change(self,request):
        if not isinstance(request,dict):raise ValueError('시즌 요청을 확인하세요.')
        action=request.get('action')
        with self.lock:
            if action in ('create','create_career'):
                team=request.get('team');name=request.get('name','')
                if not isinstance(team,str) or team not in season.TEAMS:
                    raise ValueError('대신할 팀을 선택하세요.')
                if not isinstance(name,str) or not 1<=len(name.strip())<=18 or not name.isprintable():
                    raise ValueError('팀 이름은 1~18자로 입력하세요.')
                state=new_season(team,name.strip())
                if action=='create_career':
                    dynasty.start(state)
                    league_career.enable(state)
                    dynasty.enable_farm(state)
            else:
                state=self._read(request.get('id'))
                supplied=request.get('revision')
                if type(supplied) is not int or supplied!=state['revision']:
                    raise ValueError('다른 화면에서 시즌이 바뀌었습니다. 새로고침하세요.')
                if state.get('dynasty',{}).get('offseason') and action in ('offseason_draft','next_season','life_choice','life_sign'):
                    child=self._file(dynasty.next_id(state))
                    if child.is_file():
                        if action=='next_season':
                            return self._view(self._read(child.stem))
                        raise ValueError('이미 다음 시즌을 시작했습니다.')
                    if action in ('life_choice','life_sign'):
                        if not lifecycle.league(state) or not lifecycle.league(state).get('winter'):
                            raise ValueError('이번 오프시즌에는 진로 교섭이 없습니다.')
                        if action=='life_choice':
                            league_career.choose(state,request.get('player'),request.get('choice'))
                        else:
                            league_career.sign_fa(state,request.get('player'),request.get('release'),request.get('role'))
                    elif action=='next_season':
                        state=dynasty.successor(state,new_season(state['team'],state['name']))
                        dynasty.upgrade_roster(state)
                    else:
                        dynasty.draft(state,request.get('player'),request.get('release'))
                else:
                    try:
                        apply(state,action,request)
                    except command.PitchingChange as pause:
                        # _read returned a private copy. Re-run the same seed and picks
                        # against this revision on the next request, committing only at full time.
                        return {'situation':pause.situation}
            if state.get('postseason',{}).get('champion') and 'career_record' not in state:
                state['career_record']=career.snapshot(state)
                state['career_record']['finished']=datetime.now(timezone.utc).isoformat()
            if action=='life_choice' and 'career_record' in state:
                earned=state['career_record']['achievements']
                codes=[item['code'] for item in lifecycle.league(state).get('milestones',())
                       if item['year']==lifecycle.current_year(state)]
                state['career_record']['achievements']=list(dict.fromkeys([*earned,*codes]))
            state['revision']+=1
            view=self._view(state)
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
    return selected if selected in season.slots(state) and selected not in roster else next((s for s in season.slots(state) if s not in roster),None)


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
    bio=state.get('dynasty',{}).get('players',{}).get(key) if mine else None
    development_moves=dynasty.player_effects(bio,key,include_gifts=False) if bio else ()
    life=transactions.lifecycle_player(state,key)
    if life and not bio:
        development_moves=league_career.opponent_development(life,profile['role'])
    abilities,training=presentation.scouting(profile,focus,fielding,running,growth=ability_growth,moves=development_moves)
    growth=state.get('club_story',{}).get('trial')
    team_stats=state['stats'] if team==state['team'] else state.get('league_stats',{}).get(team,{})
    stats=team_stats.get(key,{})
    playoff_stats=state.get('postseason',{}).get('stats',{}).get(key,{})
    full=bool(state.get('scorebook'))
    identity=transactions.identity(state,team,key)
    scout=None
    if state.get('dynasty') and not state['day'] and not bio and draft_slot(state) and mine:
        path=dynasty.traits(state,key,primary,identity)['path']
        scout=dynasty.TYPES[path][:2]
    trait=talents.role_note(state,key,identity['age'],secondary) if mine and profile['role']=='batter' else None
    return {'id':key,**identity,'role':profile['role'],'trait':trait,
            'career':dynasty.player_view(state,key) if mine else None,'path':scout,
            'life':league_career.player_view(state,key),
            'position':primary,'secondary':secondary,'assignment':slot,'field_grades':field_grades,
            'abilities':abilities,'training':training,'focus':focus,'appearances':stats.get('games'),
            'recent_workload':round(bullpen.workload(state['bullpen_usage'],key,state['day']+1))
                              if profile['role']=='pitcher' and 'bullpen_usage' in state else None,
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
    if state.get('dynasty'):
        return None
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
    decisions=season_events.view(state,lambda key:transactions.identity(state,state['team'],key)['name'])
    present=set((*roster.values(),*state.get('dynasty',{}).get('bench',()),*dynasty.farm_ids(state)))
    for offer in decisions:
        if offer['status']=='offered':
            extra={offer.get(field) for field in ('player_id','reserve_id','partner_id')}-{None}-present
            offer['players']=[card(state,key) for key in sorted(extra)]
    return {'id':state['id'],'revision':state['revision'],'name':state['name'],'team':state['team'],
            'replaced':season.TEAMS[state['team']],'day':state['day'],'games':season.GAMES,
            'year':lifecycle.current_year(state) if lifecycle.league(state) else season.YEAR,
            'form':state.get('form',[]),
            'personal_marks':records.PERSONAL_MARKS if state.get('dynasty') else None,
            'can_manage':'bullpen_usage' in state,'next':games_to_checkpoint(state['day']),'series_next':series_step(state),
            'focus_limit':FOCUS_LIMIT,'focus_used':len(state['focus']),
            'slots':season.slots(state),'batting':state['batting'],'rotation':state['rotation'],
            'roster':cards,'draft':slot,'dynasty':dynasty_view(state) if state.get('dynasty') else None,
            'choices':[card(state,key,primary=primary) for key,primary in transactions.draft_choices(state,slot)] if slot else [],
            'roster_event':roster_event(state),'league_players':records.public_rows(league),
            'standings':standings,'event':event,
            'rival':state.get('rival_team'),
            'results':state['results'],'upcoming':[] if slot else upcoming_fixtures(state),
            'club_story':state.get('club_story'),
            'season_events':decisions,
            'trial_progress':development.trial_progress(state),
            'dugout':academy_view(state,slot),
            'postseason':cup,'season_report':season_report(state,cup,league) if cup and cup['champion'] else None}


def dynasty_view(state):
    data=state['dynasty']
    off=data.get('offseason')
    view={key:data[key] for key in ('number','trust','streak','best','misses','status','history')}
    view.update(life=league_career.view(state),max_years=dynasty.LIMIT,goal=data.get('goal'),evaluation=data.get('evaluation'),warned=data.get('warned',False))
    view['bench']=[{**card(state,key),'slots':dynasty.destinations(state,key),'plan':data['plans'].get(key)}
                   for key in data['bench']]
    view['alumni']=[{'id':key,'name':bio['name'],'retired':bio['retired']} for key,bio in data['players'].items()
                    if key not in (*data['bench'],*state['roster'].values(),*dynasty.farm_ids(state))]
    if 'farm' in data and not draft_slot(state):
        farm=data['farm']
        view['farm']={'limit':dynasty.FARM_LIMIT,'goal':dynasty.FARM_GOAL,'news':farm['news'],'plans':farm['plans'],
                      'departures':league_career.departures(state),
                      'players':[]}
        for key in farm['players']:
            player=card(state,key)
            skills={code:option[0] for code,option in dynasty.FARM_SKILLS[player['role']].items()}
            skill=farm['plans'].get(key,next(iter(skills)))
            bio=data['players'][key]
            view['farm']['players'].append({**player,'slots':dynasty.destinations(state,key),'skills':skills,'habit':skill,
                'progress':bio.get('farm_progress',{}).get(skill,0),'at_ceiling':dynasty.farm_space(bio)<.0001,
                'blocked':dynasty.farm_challenge(state,key),'gains':list(bio.get('farm_gains',{}))})
    if off:
        view['offseason']={'order':off['order'],'pick':off['pick'],'consumed':off['consumed'],
            'retiring':[data['players'][key]['name'] for key in off['retiring']],
            'retirement_details':[{'id':key,'name':data['players'][key]['name'],'age':data['players'][key]['age'],
                                   'position':data['players'][key]['primary']} for key in off['retiring']],
            'choices':[{**card(state,row['key'],primary=row['bio']['primary']),
                        'age':row['bio']['age'],'path':dynasty.TYPES[row['bio']['path']][:2]} for row in off['choices']]}
        if 'farm' in data:
            view['offseason']['farm_releases']=dynasty.farm_draft_pool(state)
    return view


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
            slots=[slot for slot in season.slots(state) if slot in state['roster'] and positions.callup_allowed(slot,primary)]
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
    if state.get('dynasty') and key not in state['dynasty']['players']:
        previous=transactions.origin(state,state['team'],key)
        dynasty.signed(state,key,primary,arrival='개막 선수단' if not state['day'] else
                       '트레이드' if previous!=state['team'] else '콜업',
                       previous=season.TEAMS[previous] if previous!=state['team'] else None)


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


def event_grades(state,key):
    return {ability['name']:ability['grade'] for ability in card(state,key)['abilities']}


def capture_outcome(state,event):
    before=event.get('grades_before')
    if before:
        event['grade_changes']=[{'name':name,'before':before[name],'after':grade}
                                for name,grade in event_grades(state,event['target']).items()
                                if name in before and before[name]!=grade]


def apply(state,action,request):
    club=state.get('dynasty')
    if club:
        if action in ('farm_plan','farm_callup') and 'farm' in club and not draft_slot(state) and state['day']<season.GAMES:
            if action=='farm_plan':
                dynasty.farm_plan(state,request.get('player'),request.get('skill'))
            else:
                dynasty.farm_callup(state,request.get('player'),request.get('demote'))
            return
        if action=='life_register' and lifecycle.league(state) and state['day']<season.GAMES:
            league_career.call_back(state,request.get('player'),request.get('release'))
            return
        if action in ('advance','series') and season_events.pending(state):
            raise ValueError('진행 전에 미결정 이벤트의 선택지를 골라 주세요.')
        if action=='bench_plan' and (state['day']<season.GAMES or
                not state.get('postseason',{}).get('champion') and postseason.view(bracket(state),state['team'])['active']):
            if state['day']==season.GAMES and request.get('mode')!='starter':
                raise ValueError('포스트시즌에서는 주전 교체를 선택하세요.')
            dynasty.plan(state,request.get('player'),request.get('slot'),request.get('mode'))
            return
        if action=='coach' and state['day']<season.GAMES:
            dynasty.coach(state,request.get('player'))
            return
        if action in ('academy_sign','academy_plan','academy_promote'):
            raise ValueError('선수단에서 등록된 후보를 기용하세요.')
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
        if destination not in season.slots(state) or destination in roster:
            raise ValueError('비어 있는 포지션을 선택하세요.')
        state['draft_slot']=destination
        return
    if action=='draft' and slot:
        pick(state,slot,request.get('player'),request.get('focus',''))
        if club and not draft_slot(state):dynasty.opening(state)
        return
    if action=='quick_draft' and slot:
        for missing in (s for s in season.slots(state) if s not in roster):
            key,primary=transactions.draft_choices(state,missing)[0]
            register(state,missing,key,'',primary)
        if club:dynasty.opening(state)
        return
    if slot:raise ValueError('선수 선발을 마쳐 주세요.')
    if action=='event_choice':
        offer=season_events.pending(state)
        if offer and 'farm' in (club or {}):
            actor=offer.get('partner',offer['player']) if request.get('choice') in ('support','contend') else offer['player']
            offer['grades_before']=event_grades(state,actor)
        season_events.accept(state,request.get('day'),request.get('choice'))
        if offer and offer['status']=='complete':
            capture_outcome(state,offer)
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
        if lifecycle.league(state):
            dynasty.plan(state,key,slot,'starter')
        else:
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
    elif action=='clutch' and state.get('dynasty') and 'bullpen_usage' in state:
        control=command.TurningPoint(state,request,card,fielders)
        advance(state,turn=control)
        if control.choice is not None and not control.play:
            raise ValueError('승부처가 변경되었습니다.')
    elif action=='manage':
        if state.get('dynasty') and season_events.pending(state):
            raise ValueError('경기 전에 선수단 결정을 마쳐 주세요.')
        advance(state,managed=command.Game(state,request,card))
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
        if team==state['team']:
            continue
        roster=transactions.rival_roster(state,team)
        rosters[team]=([roster[s] for s in season.POSITIONS],[roster[s] for s in season.slots(state)[9:]],{},False,
                       tuple(fielders(state,team,roster)))
    rosters[state['team']]=configured_club(state,state['roster'])
    return rosters


def configured_club(state,roster,batting=None):
    return (batting if batting is not None else [roster[s] for s in state['batting']],
                   [roster[s] for s in (*state['rotation'],*season.slots(state)[14:])],state['focus'],True,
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
    if lifecycle.league(state):
        league_career.traded(state,proposal)
    register(state,proposal['own_slot'],incoming,'',primary)
    remember_move(state,'트레이드',proposal['own_slot'],incoming,outgoing)
    state.setdefault('trades',[]).append({**proposal,'day':state['day']})


def progress_postseason(state,cup,rosters,*,play_user=False):
    fielding=defense_ratings(state)
    postseason.play_to_next_user_game(cup,rosters,state['seed'],state['team'],fielding,play_user=play_user,
                                    scorebook=bool(state.get('scorebook')),
                                    improved_hitters={**development.improved_hitters(state),**academy.bonuses(state)},
                                    tactics={**(league_career.cpu_effects(state) if lifecycle.league(state) else {}),
                                             **season_events.tactics(state,state['day'],postseason=True)},
                                    league_tactics=bool(lifecycle.league(state)),
                                    bullpen=state.get('bullpen_usage'))
    state['postseason']=cup
    if cup['champion']:dynasty.finish(state)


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
    return skills.fielding_ratings(state.get('dynasty',{}).get('seed',state['seed'])) if 'league_stats' in state or state.get('field_rules') else None


def advance(state, *, series_only=False, managed=None, turn=None):
    start=state['day']
    checkpoint=start+games_to_checkpoint(start)
    step=1 if managed else series_step(state) if series_only else checkpoint-start
    if not step:raise ValueError('진행할 정규시즌 경기가 없습니다.')
    dynasty_data=state.get('dynasty')
    if dynasty_data and season_events.pending(state):
        raise ValueError('진행 전에 미결정 이벤트의 선택지를 골라 주세요.')
    if not dynasty_data:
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
    fixtures=season.schedule(state['seed'],by_series=by_series);cache={}
    fielding=defense_ratings(state)
    improved_hitters=development.improved_hitters(state)
    prospect=state.get('academy')
    alternate=None
    base=state['roster']
    planned_roster=None
    if not dynasty_data and prospect and prospect['promoted'] is None and prospect['mode']!='bench':
        planned_roster={**base,prospect['slot']:prospect['player']}
        alternate=configured_club(state,planned_roster)
    accounts=None
    life=lifecycle.league(state)
    cpu_tactics=league_career.cpu_effects(state) if life else {}
    if 'league_stats' in state:
        accounts={team:state['league_stats'].setdefault(team,{}) for team in season.TEAMS if team!=mine}
        accounts[mine]=state['stats']
    for day in range(start+1,end+1):
        if life and league_career.date_change(state,day):
            rosters=configured_teams(state)
        planned=alternate is not None and academy.starts_on(prospect,day)
        growth={**improved_hitters,**academy.bonuses(state)} if prospect else improved_hitters
        daily_roster=dynasty.daily_roster(state,day) if dynasty_data else planned_roster if planned else base
        if dynasty_data:
            planned_assignment=dynasty_events.lineup(state,daily_roster,day)
        else:
            planned_assignment=None
        game_roster,assignment=opportunities.active_roster(state,daily_roster,day)
        assignment=assignment or planned_assignment
        own=configured_club(state,daily_roster) if dynasty_data else alternate if planned else rosters[mine]
        today_before={key:state['stats'].get(key,{}).copy() for key in game_roster.values()} if dynasty_data else None
        if assignment:
            order=own[0] if 'position' in assignment else None
            own=configured_club(state,game_roster,order)
        elif state.get('learned_positions'):
            own=configured_club(state,game_roster)
        if life:
            league_career.validate_lineups(state,game_roster)
            league_career.observe_day(state,day,game_roster)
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
            control=(managed or turn) if opponent else None
            if control and turn:
                turn.roster,turn.day=game_roster,day
                today_before.update({k:state['stats'].get(k,{}).copy() for k in dynasty_data['bench']})
            if control:control.prepare(away,home)
            a,h=season.play(own if away==mine else rosters[away],
                            own if home==mine else rosters[home],seed,day,cache,state['stats'],innings=innings,
                            fielding=fielding,accounts=match_accounts,scorebook=bool(state.get('scorebook')),
                            ledger=control.ledger if control else None,command=control,
                            improved_hitters=growth,
                            tactics={**cpu_tactics,**season_events.tactics(state,day,opponent=opponent)} if opponent else cpu_tactics,
                            league_tactics=bool(life),bullpen=state.get('bullpen_usage'))
            season.record(state['standings'],away,home,a,h)
            if mine in (away,home):
                entry={'day':day,'opponent':opponent,
                       'home':home==mine,'scored':h if home==mine else a,'allowed':a if home==mine else h,'innings':innings}
                if 'bullpen_usage' in state:
                    usage=state['bullpen_usage']
                    entry['relief']=[{'name':transactions.identity(state,mine,key)['name'],'faced':usage[key][-1][1]}
                                     for key in own[1][5:] if usage.get(key) and usage[key][-1][0]==day]
                if assignment:entry['assignment']=assignment
                if dynasty_data:
                    lines={}
                    for key,prior in today_before.items():
                        if key in own[1]:continue
                        total=state['stats'].get(key,{})
                        if total.get('n',0)>prior.get('n',0):
                            delta={k:v-prior.get(k,0) for k,v in total.items()}
                            row=records.display(delta,'batter')
                            lines[key]=[row['ab'],row['hits'],row['bb']]
                    state['form']=[*(state.get('form',[])[-9:] if day>1 else []),lines]
                    marks = records.personal_marks(state, today_before)
                    if marks:
                        entry['marks'] = marks
                if control:control.record(entry)
                state['results'].append(entry)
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
        if dynasty_data:
            if turn and turn.play:
                if turn.sub:
                    slot,key=turn.sub
                    dynasty.grow(state,day,today_before,{slot:key})
                turn=None
            dynasty.grow(state,day,today_before,game_roster)
            dynasty.train_farm(state,day)
        season_events.settle(state,day,entry,game_roster)
        if dynasty_data and 'farm' in dynasty_data:
            for event in state.get('season_events',()):
                if event.get('resolved_day')==day:
                    capture_outcome(state,event)
        if day>=season.BLOCK and talents.enabled(state):
            state['lowest_rank']=max(state.get('lowest_rank',0),my_rank(state))
        if track_race and number==size:end_race_series(state,day)
        if dynasty_data and day>=dynasty_data['review_due'] and day<=120:
            if not any(item['status']=='active' for item in state.get('season_events',())):
                state['day']=day
                if dynasty_data.get('review') is not None:
                    review=dynasty_data['review']
                else:
                    review={}
                season_events.offer(state,review,review=True)
                dynasty_data['review']={key:stats.copy() for key,stats in state['stats'].items()}
                dynasty_data['review_due']=day+dynasty.rng(state,'review',day).randint(13,24)
                if season_events.pending(state):
                    end=day
                    break
    state['day']=end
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
        if not dynasty_data:season_events.offer(state,baseline['stats'])
    state['transfer']=False
    if end==season.GAMES:progress_postseason(state,bracket(state),rosters)
    else:state['event']['roster_event']=transactions.prepare(state)
