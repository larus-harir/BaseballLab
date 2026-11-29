"""Bench roles and playing-time growth within one manager season."""

from random import Random

from . import positions, season, talents, transactions

PROGRAMS = (
    {'name':'빠른 적응','skill':'컨택','event':'hit_other','first':32,'second':96,'base':.006,'cap':.010},
    {'name':'장타 유망주','skill':'장타력','event':'home_run','first':44,'second':112,'base':.004,'cap':.007},
    {'name':'돌파 후보','skill':'컨택','event':'hit_other','first':36,'second':84,'base':.004,'cap':.014},
)
MODES = ('bench','series','daily')


def candidates(state):
    if state.get('academy') or state['day'] not in (0,30,60):
        return []
    excluded=set(state['names'])
    if event:=transactions.checkpoint(state):
        excluded.update(event['reserves'])
        if event['offer']:excluded.add(event['offer']['in'])
    draw=f'{state["seed"]}:academy:{state["day"]}'
    pools=positions.scouting_pools(state['seed'])
    team=state['team']
    available=[(slot,[key for key in pools[slot] if key not in excluded and
                      transactions.identity(state,team,key)['age']<=24]) for slot in positions.FIELD]
    groups=[(slot,keys) for slot,keys in available if keys]
    rng=Random(draw)
    result=[]
    for program,(slot,keys) in enumerate(rng.sample(groups,min(3,len(groups)))):
        if talents.enabled(state) and program==2 and talents.draw(state,'special-scout',state['day']).randrange(8)==0:
            profiles=season.league()[0]
            weakest=sorted(keys,key=lambda key:profiles[key]['rates']['hit_other']+profiles[key]['rates']['home_run'])
            keys=weakest[:max(1,len(weakest)//3)]
        result.append((rng.choice(keys),slot,program))
    return result


def slots(state, player):
    primary=state['player_positions'][player]
    return (primary,*talents.secondary(state,player,primary),positions.DH)


def sign(state, player, primary, program):
    state['player_positions'][player]=primary
    state['names'][player]=transactions.identity(state,state['team'],player)['name']
    state['academy']={'player':player,'program':program,'slot':primary,'mode':'bench',
                      'starts':0,'level':0,'promoted':None,'events':[]}
    if talents.enabled(state):talents.initialize(state,state['academy'])


def plan(state, slot, mode):
    prospect=state.get('academy')
    if not prospect or prospect['promoted'] is not None or state['day']>=season.GAMES:
        raise ValueError('육성 선수의 출전 계획을 바꿀 수 없습니다.')
    if mode not in MODES or slot not in slots(state,prospect['player']):
        raise ValueError('출전 빈도와 맡을 수비 자리를 고르세요.')
    prospect.update(slot=slot,mode=mode)


def starts_on(prospect, day):
    if not prospect or prospect['promoted'] is not None:
        return False
    return prospect['mode']=='daily' or (prospect['mode']=='series' and season.series_game(day)[1]==1)


def log_start(state, prospect, slot):
    prospect['starts']+=1
    state.setdefault('player_slots',{})[prospect['player']]=slot


def develop(state, prospect, day, line=None):
    if 'development' in prospect:
        talents.progress(state,prospect,day,line)
        return
    pa=state['stats'].get(prospect['player'],{}).get('n',0)
    program=PROGRAMS[prospect['program']]
    if not prospect['level'] and pa>=program['first']:
        prospect['level']=1
        prospect['events'].append({'day':day,'pa':pa,'kind':'growth'})
    if prospect['level']==1 and pa>=program['second']:
        rare=prospect['program']==2
        broke_through=not rare or Random(f'{state["seed"]}:breakthrough:{prospect["player"]}').randrange(3)==0
        prospect['level']=2 if broke_through else 3
        kind='breakthrough' if rare and broke_through else 'growth' if broke_through else 'plateau'
        prospect['events'].append({'day':day,'pa':pa,'kind':kind})


def bonuses(state):
    prospect=state.get('academy')
    if not prospect or not prospect['level']:
        return {}
    if 'development' in prospect:return {prospect['player']:talents.bonus(prospect)}
    program=PROGRAMS[prospect['program']]
    return {prospect['player']:(program['event'],program['cap'] if prospect['level']==2 else program['base'])}
