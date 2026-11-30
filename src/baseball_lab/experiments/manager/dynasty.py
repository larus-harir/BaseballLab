"""Persistent club and player development for the ten-season manager game."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from random import Random

from . import academy, career, league_career, lifecycle, positions, records, season, talents, transactions

LIMIT = 10
DEPTH = 5
TYPES = {
    'steady': ('노력형', '안정', .014),
    'late': ('대기만성형', '높음', .019),
    'utility': ('적응형', '균형', .016),
    'genius': ('천재형', '특급', .023),
    'veteran': ('즉시 전력', '낮음', .009),
}
GIFTS = {'eye':'선구안', 'poise':'승부사', 'glove':'멀티 플레이어', 'control':'위기관리', 'durable':'내구형'}
ARMS = set(season.SLOTS[9:])


def start(state):
    state['dynasty'] = {'id':state['id'], 'number':1, 'seed':state['seed'], 'trust':62,
                        'streak':0, 'best':0, 'misses':0, 'status':'active', 'history':[],
                        'players':{}, 'bench':[], 'plans':{}, 'coaching':[], 'review_due':12}


def rng(state, *parts):
    key = state['dynasty']['seed']
    return Random(':'.join(map(str, (key, *parts))))


def traits(state, player, primary, identity, *, arrival='개막 선수단', age=None, previous=None):
    number = state['dynasty']['number']
    draw = rng(state, 'player', player)
    age = identity['age'] if age is None else age
    path = draw.choices(tuple(TYPES), (30,24,26,5,15))[0] if age < 28 else 'veteran'
    pitcher = season.league()[0][player]['role']=='pitcher'
    gift = draw.choice(('control','poise','durable') if pitcher else ('eye','poise','glove','durable'))
    return {'name':identity['name'],'age':age,'classic_year':identity['classic_year'],'primary':primary,
            'path':path,'hand':'좌투좌타' if draw.randrange(4)==0 else '우투우타',
            'gift':gift if path=='genius' or draw.randrange(3)==0 else None,'revealed':False,
            'year':number,'arrival':arrival,'previous':previous,'experience':0,'decline':0,
            'extra':0,'history':[],'notes':[],'retired':False}


def signed(state, player, primary, *, arrival='개막 선수단', age=None, previous=None):
    data = state['dynasty']
    if player not in data['players']:
        identity = transactions.identity(state,state['team'],player)
        data['players'][player] = traits(state,player,primary,identity,arrival=arrival,age=age,previous=previous)
    bio = data['players'][player]
    if lifecycle.league(state):
        identity=transactions.identity(state,state['team'],player)
        life=league_career.sign_opening(state,player,state['team'],primary,{**identity,'age':bio['age']},
                                      rookie=data['number']>1 and player not in lifecycle.league(state)['players'],
                                      arrival=arrival)
        bio.update(name=life['name'],age=lifecycle.current_year(state)-life['birth'],
                   experience=life['experience'],decline=life['decline'])
    state['names'][player] = bio['name']
    state['player_positions'][player] = bio['primary']
    return bio


def candidates(state, primary, excluded=()):
    used=set(state['names']) | set(excluded)
    if lifecycle.league(state):
        return league_career.pool(state,primary,used)
    return [key for key in positions.scouting_pools(state['dynasty']['seed'])[primary] if key not in used]


def opening(state):
    data=state['dynasty']
    for slot,key in state['roster'].items():
        signed(state,key,transactions.primary_position(state,state['team'],key,slot))
    wants=('포수','유격수','중견수',positions.STARTER,'중간계투')
    if 'goal' not in data:
        hitters = [season.league()[0][key]['rates'] for slot,key in state['roster'].items() if slot in season.POSITIONS]
        power = sum(line['hit_other']+2*line['home_run'] for line in hitters)/len(hitters)
        data['goal']={'rank': 5 if power>=.255 else 7,'label':'포스트시즌 진출' if power>=.255 else '7위 이상 · 재건'}
    if data.get('initialized'):
        return
    for primary in wants:
        pool = candidates(state,primary)
        draw = rng(state,'opening-depth',primary)
        key = draw.choice(pool)
        age = draw.randint(19,23) if primary=='포수' else None
        signed(state,key,primary,arrival='개막 후보',age=age)
        data['bench'].append(key)
    data['initialized']=True
    # The existing special prospect events follow one of the five registered players.
    key=data['bench'][0]
    academy.sign(state,key,data['players'][key]['primary'],0)
    data['players'][key]['academy']=True
    if lifecycle.league(state):
        league_career.assemble(state)


def destinations(state, key):
    primary=state['dynasty']['players'][key]['primary']
    return eligible_slots(state,key,primary)


def eligible_slots(state,key,primary):
    if primary==positions.STARTER:
        return list(season.SLOTS[9:14])
    if primary in ARMS:
        return [primary]
    return list(dict.fromkeys((primary,*talents.secondary(state,key,primary),positions.DH)))


def plan(state, key, slot, mode):
    data=state['dynasty']
    if key not in data['bench'] or slot not in destinations(state,key) or mode not in ('bench','series','daily','starter'):
        raise ValueError('후보 선수와 맡을 수 있는 자리를 선택하세요.')
    plans=data['plans']
    if mode=='starter':
        outgoing=state['roster'][slot]
        state['roster'][slot]=key
        state['player_slots'][key]=slot
        state['focus'].pop(outgoing,None)
        data['bench']=[outgoing if player==key else player for player in data['bench']]
        plans.pop(key,None)
        plans.pop(outgoing,None)
        data['players'][key]['notes'].append({'year':data['number'],'day':state['day'],'label':'주전 발탁'})
        if state.get('academy',{}).get('player')==key:
            state['academy']['promoted']=state['day']
        return
    if mode=='bench':
        plans.pop(key,None)
        return
    if slot in {item['slot'] for player,item in plans.items() if player!=key}:
        raise ValueError('이 자리에 이미 다른 후보가 배정되어 있습니다.')
    if key not in plans and len(plans)>=2:
        raise ValueError('정기 기용은 두 자리까지 맡길 수 있습니다.')
    plans[key]={'slot':slot,'mode':mode}


def coach(state,key):
    data=state['dynasty']; coaches=data['coaching']
    if not isinstance(key,str) or key not in (*data['bench'],*state['roster'].values()):
        raise ValueError('현재 선수단에서 육성할 선수를 고르세요.')
    if key in coaches:
        coaches.remove(key)
    elif len(coaches)<2:
        coaches.append(key)
    else:
        raise ValueError('집중 육성은 두 명까지 지정할 수 있습니다.')


def daily_roster(state,day):
    data=state['dynasty']
    roster=state['roster'].copy()
    for key,item in data['plans'].items():
        slot=item['slot']
        if item['mode']=='daily' or (
            ((day-1)//5)%2==0 if slot.startswith('선발 ') else season.series_game(day)[1]==1
        ):
            roster[slot]=key
    return roster


def ability(bio):
    _, _, cap = TYPES[bio['path']]
    scale = .6 if bio['path']=='late' and bio['age']<24 else 1.15 if bio['path']=='genius' else 1
    return round(min(cap+bio['extra'], bio['experience']*.000018*scale)-bio['decline'], 6)


def player_effects(bio, key, *, include_gifts=True):
    pitcher=season.league()[0][key]['role']=='pitcher'
    delta=ability(bio)
    bank, skill=('walk','other') if pitcher else ('other',{'late':'home_run','utility':'walk'}.get(bio['path'],'hit_other'))
    shift=(bank,skill,abs(delta)) if delta>0 else (skill,bank,abs(delta))
    moves=[shift] if delta else []
    if include_gifts and bio['revealed']:
        if bio['gift']=='control':
            moves.append(('walk','other',.008,'pressure'))
        elif bio['gift']=='poise':
            moves.append(('walk','strikeout',.005,'close') if pitcher else ('other','walk',.005,'close'))
        elif bio['gift']=='eye':
            moves.append(('other','walk',.004))
    return tuple(moves)


def effects(state):
    club=state.get('dynasty')
    if not club:
        return {}
    return {key:shifts for key in (*state['roster'].values(),*club['bench'])
            if (bio:=club['players'].get(key)) and (shifts:=player_effects(bio,key))}


def grow(state,day,before,roster):
    data=state['dynasty']; year=data['number']
    for slot,key in roster.items():
        line=state['stats'].get(key, {})
        old=before.get(key,{})
        n=line.get('n',0)-old.get('n',0)
        if n<=0:
            continue
        state['player_slots'][key]=slot
        bio=data['players'][key]
        pitcher=slot in ARMS
        points=min(n,22)/3 if pitcher else min(n,6)
        if bio['path']=='steady':
            points+=1
        if bio['path']=='late':
            stat='strikeout' if pitcher else 'home_run'
            points+=min(3,line.get(stat,0)-old.get(stat,0))
        if bio['path']=='utility':
            points+=1 if pitcher else line.get('walk',0)-old.get('walk',0)
        if key in data['coaching']:
            points+=2
        if bio['age']>=31:
            points*=.35
        bio['experience']=round(min(2200,bio['experience']+points),4)
        if bio['gift'] and not bio['revealed'] and bio['experience']>=125:
            bio['revealed']=True
            if bio['gift']=='glove':
                slot=talents.unexplored(state,key)
                if slot:
                    talents.teach(state,key,slot)
                else:
                    bio['gift']='eye'
            bio['notes'].append({'year':year,'day':day,'label':'재능 발견 · '+GIFTS[bio['gift']]})


def evaluate(data, rank, won, met, coached):
    before=data['trust']
    prior_warning=data.get('warned',False)
    data['misses']=0 if met else data['misses']+1
    delta=(18 if won else 11 if met else (-19 if rank>=9 else -13))+min(6,3*coached)
    data['trust']=max(0,min(100,before+delta))
    data['warned']=data['misses']>0 and data['trust']<=52
    data['streak']=data['streak']+1 if won else 0
    data['best']=max(data['best'],data['streak'])
    ending=('dynasty' if data['streak']>=3 else
            'fired' if prior_warning and data['misses']>=2 and data['trust']<=34 else
            'limit' if data['number']>=LIMIT else 'active')
    data['status']=ending
    data['evaluation']={'met':met,'from':before,'to':data['trust'],'delta':data['trust']-before,'coached':coached}


def finish(state):
    data=state.get('dynasty')
    if not data or data.get('evaluation'):
        return
    number=data['number']
    team=state['team']
    rank=next(row['rank'] for row in season.table(state['standings']) if row['team']==team)
    won=state['postseason']['champion']==team
    qualified=team in state['postseason']['seeds']
    goal=data['goal']
    met=won if goal.get('title') else qualified if goal['rank']<=5 else rank<=goal['rank']
    coached=sum(state['stats'].get(key,{}).get('n',0)>=90 and data['players'][key]['age']<=25
                for key in data['coaching'])
    evaluate(data,rank,won,met,coached)
    all_awards=records.season_awards(records.league_rows(state),True)
    if lifecycle.league(state):
        league_career.finish(state,all_awards)
    summary=career.snapshot(state,all_awards)
    summary['postseason']=next((row['name'] for row in reversed(state['postseason']['rounds'])
                                if team in (row['high'],row['low'])), '미진출')
    awards=[row for row in [all_awards['mvp'],*all_awards['titles'],*all_awards['gloves']] if row and row['mine']]
    summary['awards']=awards
    summary['moves']=state['club_story']['moves']
    data['history'].append(summary)
    for key,bio in data['players'].items():
        if bio['retired'] or key not in state['stats'] and key not in (*data['bench'],*state['roster'].values()):
            continue
        raw=state['stats'].get(key,{})
        role=season.league()[0][key]['role']
        bio['history'].append({'year':number,'age':bio['age'],'ability':ability(bio),'raw':raw.copy(),
                               'stats':records.display(raw,role,True),
                               'awards':[item['label'] for item in awards if item['name']==bio['name']]})
        for event in state.get('season_events',()):
            if event['player']==key and event['status']=='complete':
                bio['notes'].append({'year':number,'day':event['day'],'label':EVENT_LABELS.get(event['kind'],event['kind'])})
    # The first public evaluation is stored in the same write as the final game.
    if data['status']=='active':
        prepare_offseason(state)
        if lifecycle.league(state):
            league_career.winter(state)


def retirements(state):
    data=state['dynasty']
    result=[]
    for key in (*state['roster'].values(),*data['bench']):
        bio=data['players'][key]; age=bio['age']
        if lifecycle.league(state):
            if league_career.retirement(state,key,lifecycle.league(state)['players'][key]):
                result.append(key)
            continue
        resilient=bio['revealed'] and bio['gift']=='durable'
        if age>=41 or age>=34 and rng(state,'retire',data['number'],key).random()<max(0,(age-33-int(resilient)*2)*.105):
            result.append(key)
    return result


def prepare_offseason(state):
    data=state['dynasty']; year=data['number']
    retired=retirements(state)
    standing=season.table(state['standings'])
    order=sorted(standing,key=lambda row:(row['games'],row['pct'],row['rf']-row['ra'],row['team']))
    draft_pick=next(i for i,row in enumerate(order,1) if row['team']==state['team'])
    vacant=[data['players'][key]['primary'] if slot==positions.DH else positions.slot_position(slot)
            for slot,key in state['roster'].items() if key in retired]
    profiles=season.league()[0]
    shuffled=list(positions.FIELD)+[positions.STARTER,'중간계투','마무리']
    draw=rng(state,'draft',year)
    draw.shuffle(shuffled)
    roles=list(dict.fromkeys([*vacant,*shuffled]))
    camp=roles[:5]
    for pool in (positions.FIELD,(positions.STARTER,'중간계투','마무리')):
        if not any(role in pool for role in camp):
            camp[-1]=next(role for role in roles if role in pool)
    selected=[]
    for index,primary in enumerate(camp):
        pool=candidates(state,primary)
        if not pool:
            continue
        sample=draw.sample(pool,min(len(pool),11-draft_pick+3))
        def strength(key):
            rate=profiles[key]['rates']
            return (rate['hit_other']+2*rate['home_run']) * (-1 if profiles[key]['role']=='pitcher' else 1)
        key=max(sample,key=strength) if index==0 else draw.choice(sample)
        identity=transactions.identity(state,state['team'],key)
        scout=traits(state,key,primary,identity,arrival='신인 지명',age=draw.randint(19,22))
        scout['year']=year+1
        selected.append({'key':key,'bio':scout})
    data['offseason']={'retiring':retired,'order':draft_pick,'choices':selected,'pick':None,'consumed':False}


def draft(state, key, release):
    data=state['dynasty']; off=data.get('offseason')
    if not off or off['consumed']:
        raise ValueError('이번 신인 지명은 끝났습니다.')
    if lifecycle.league(state) and lifecycle.league(state)['winter']['pending']:
        raise ValueError('먼저 선수의 진로를 결정하세요.')
    prospect=next((item for item in off['choices'] if item['key']==key),None)
    if not prospect:
        if key is None and release is None:
            off['consumed']=True
            return
        raise ValueError('이번 드래프트의 신인을 선택하세요.')
    retained=[player for player in data['bench'] if player not in off['retiring']]
    departed=set(off['retiring'])
    signing=None
    if world:=lifecycle.league(state):
        winter=world['winter']
        if winter['pending']:
            raise ValueError('먼저 선수의 진로를 결정하세요.')
        departed.update(key for key in (*state['roster'].values(),*data['bench'])
                        if world['players'][key]['owner']!=state['team'] or not lifecycle.available(world['players'][key]))
        if signing:=winter['signing']:
            departed.add(signing['release'])
        retained=[player for player in retained if player not in departed]
    vacancies={slot for slot,player in state['roster'].items() if player in departed}
    cover=vacancies.intersection(eligible_slots(state,key,prospect['bio']['primary'])) or any(
        vacancies.intersection(destinations(state,player)) for player in retained)
    if signing:
        recruit=signing['player']
        cover=cover or vacancies.intersection(eligible_slots(state,recruit,world['players'][recruit]['primary']))
    if len(retained)+bool(signing)>=DEPTH and not cover:
        if release not in retained:
            raise ValueError('후보 한 자리를 비울 선수를 고르세요.')
    elif release is not None and release not in retained:
        raise ValueError('유효한 방출 선수를 고르세요.')
    off.update(pick=key,release=release,consumed=True)


def next_id(state):
    return sha256(f'{state["id"]}:next'.encode()).hexdigest()[:24]


def successor(previous, fresh):
    old=previous['dynasty']
    off=old.get('offseason')
    if lifecycle.league(previous) and lifecycle.league(previous).get('winter',{}).get('pending'):
        raise ValueError('먼저 선수의 진로를 결정하세요.')
    if old['status']!='active' or not off or not off['consumed']:
        raise ValueError('오프시즌에서 신인 지명을 마쳐 주세요.')
    data=deepcopy(old)
    fresh['dynasty']=data
    fresh['id']=next_id(previous)
    fresh['seed']=rng(previous,'season',old['number']+1).getrandbits(64)
    for key in ('names','player_positions','learned_positions','trades','origins','batting','rotation'):
        if key in previous:
            fresh[key]=deepcopy(previous[key])
    if previous.get('rival_team'):
        fresh['rival_team']=previous['rival_team']
    data['number']+=1
    world=lifecycle.league(fresh)
    unavailable=set(off['retiring'])
    signing=None
    if world:
        fresh['draft_classics']=False
        if off['pick']:
            row=next(row for row in off['choices'] if row['key']==off['pick'])
            world['players'][off['pick']]=league_career.prospect(fresh,off['pick'],fresh['team'],
                                                               row['bio']['primary'],row['bio']['age'])
        signing=league_career.close_winter(previous,fresh)
        unavailable.update(key for key in (*previous['roster'].values(),*old['bench'])
                           if world['players'][key]['owner']!=fresh['team'] or not lifecycle.available(world['players'][key]))
        if signing:unavailable.add(signing['release'])
        for player in (off.get('release'), signing['release'] if signing else None):
            if player:
                world['players'][player]['status']='released'
                league_career.move(fresh,player,None,'구단 방출')
    data['review_due']=rng(previous,'season-event',data['number']).randint(11,18)
    data.pop('evaluation')
    data.pop('offseason')
    data.pop('review',None)
    data['reunited']=False
    for key,bio in data['players'].items():
        if key in off['retiring']:
            bio['retired']=True
            bio['notes'].append({'year':old['number'],'day':144,'label':'현역 은퇴'})
        if world and key in world['players'] and world['players'][key]['owner']==fresh['team']:
            bio['age']=lifecycle.current_year(fresh)-world['players'][key]['birth']
        if bio['retired'] or key not in (*previous['roster'].values(),*old['bench']):
            continue
        if not world:bio['age']+=1
        if bio['age']>=31:
            resilience=1 if bio['revealed'] and bio['gift']=='durable' else 0
            rate=.83 if world and season.league()[0][key]['role']=='pitcher' else 1
            injury_load=sum(1 for item in bio['notes'] if '부상' in item['label'])
            decline=max(0,bio['age']-31-resilience)*rng(previous,'age',data['number'],key).uniform(.00035,.0011)*rate
            if world:decline*=1+min(.3,injury_load*.025)
            bio['decline']=round(min(.045,bio['decline']+decline),6)
    data['bench']=[key for key in old['bench'] if key not in unavailable and key!=off.get('release')]
    if off.get('release'):
        data['players'][off['release']]['notes'].append({'year':old['number'],'day':144,'label':'선수단 방출'})
    if off['pick']:
        key=off['pick']; bio=next(row['bio'] for row in off['choices'] if row['key']==key)
        data['players'][key]=deepcopy(bio)
        signed(fresh,key,bio['primary'])
        data['bench'].append(key)
    if signing:
        key=signing['player']
        signed(fresh,key,world['players'][key]['primary'],arrival='FA 영입',
               previous=season.TEAMS.get(world['players'][key]['former']))
        data['bench'].append(key)
    for slot,player in previous['roster'].items():
        if player in unavailable:
            primary=positions.slot_position(slot)
            compatible=[key for key in data['bench'] if slot in destinations(fresh,key)]
            if compatible:
                player=compatible[0]
                data['bench'].remove(player)
            else:
                primary='1루수' if primary==positions.DH else primary
                player=rng(previous,'vacancy',data['number'],slot).choice(candidates(fresh,primary))
                signed(fresh,player,primary,arrival='공석 보강')
        fresh['roster'][slot]=player
        fresh['player_slots'][player]=slot
    while len(data['bench'])<DEPTH:
        bats=sum(season.league()[0][key]['role']=='batter' for key in data['bench'])
        primary=('포수','유격수','중견수')[bats] if bats<3 else (positions.STARTER if
                 not any(data['players'][key]['primary']==positions.STARTER for key in data['bench']) else '중간계투')
        who=rng(previous,'depth',data['number'],len(data['bench'])).choice(candidates(fresh,primary))
        signed(fresh,who,primary,arrival='후보 보강')
        data['bench'].append(who)
    if signing and signing['role']=='role' and signing['player'] in data['bench']:
        key=signing['player']
        plan(fresh,key,destinations(fresh,key)[0],'starter')
    data['plans']={key:plan for key,plan in data['plans'].items() if key in data['bench']}
    data['coaching']=[key for key in data['coaching'] if key in (*data['bench'],*fresh['roster'].values())]
    old_prospect=previous.get('academy')
    if old_prospect and old_prospect['player'] in (*data['bench'],*fresh['roster'].values()):
        fresh['academy']=deepcopy(old_prospect)
        fresh['academy'].update(starts=0,events=[],mode='bench')
        fresh['academy']['development']['focus_until']=0
    last=data['history'][-1]
    data['goal']=({'rank':1,'title':True,'label':'한국시리즈 우승'} if last['champion'] else
                  {'rank':5,'label':'포스트시즌 진출'} if last['rank']<=7 else
                  {'rank':max(6,last['rank']-1),'label':f"{max(6,last['rank']-1)}위 이상 · 성적 개선"})
    return fresh


EVENT_LABELS={'mentor':'출전 면담','record':'기록 도전','slump':'타격 부진','awakening':'한계 돌파 도전',
              'position':'포지션 전향','injury':'타박상','veteran':'베테랑 재기','rival':'라이벌 연전',
              'training':'특별 훈련','club':'구단 목표','strain':'부상 관리','usage':'후보 출전 요청',
              'board':'성적 개선 요구','future':'잠재력 돌파'}


def player_view(state,key):
    data=state.get('dynasty')
    if not data or key not in data['players']:
        return None
    bio=data['players'][key]; label,potential,_=TYPES[bio['path']]
    raw=Counter()
    history=bio['history']
    for item in history:
        raw.update(item['raw'])
    if not data.get('evaluation'):
        raw.update(state['stats'].get(key,{}))
    role=season.league()[0][key]['role']
    ongoing=[{'year':data['number'],'day':event['day'],'label':EVENT_LABELS.get(event['kind'],event['kind'])}
             for event in state.get('season_events',()) if event['player']==key and event['status'] in ('offered','active')]
    return {'age':bio['age'],'hand':bio['hand'],'name':bio['name'],'path':label,'potential':potential,
            'gift':GIFTS.get(bio['gift']) if bio['revealed'] else None,'entry':bio['year'],'arrival':bio['arrival'],
            'previous':bio['previous'],'retired':bio['retired'],'coaching':key in data['coaching'],
            'role': '후보' if key in data['bench'] else '주전' if key in state['roster'].values() else '이전 선수단',
            'lifetime':records.display(raw,role,True),'experience':round(bio['experience']),
            'ability':ability(bio),'notes':[*bio['notes'],*ongoing],
            'seasons':[{k:v for k,v in item.items() if k!='raw'} for item in history]}
