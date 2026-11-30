"""Irregular decisions about the actual depth chart and the board's expectations."""
from . import dynasty, season

CHOICES={
    'strain':('recover','limited'),
    'usage':('audition','keep_role'),
    'board':('push_table','play_youth'),
    'future':('lift','keep_role'),
}


def proposal(state, used, before):
    data=state['dynasty']; day=state['day']
    draw=dynasty.rng(state,'decision',data['number'],day)
    if not 11<=day<=119:
        return None
    slots=state['roster']
    lineup={key:slot for slot,key in slots.items()}
    own=state['standings'][state['team']]
    rank=next(row['rank'] for row in season.table(state['standings']) if row['team']==state['team'])
    def offer(kind,player,**details):
        return dict(kind=kind,player=player,target=player,day=day,status='offered',**details)

    if 'board' not in used and day>=55 and (data.get('warned') or rank>=data['goal']['rank']+2):
        key=next((player for player in data['bench'] if data['players'][player]['age']<=25),None)
        if key:
            dest=dynasty.destinations(state,key)[0]
            return offer('board',key,slot=dest,goal=8 if rank<=7 else 7,initial_w=own['w'],rank=rank)
    if 'strain' not in used and draw.randrange(3)==0:
        availability=[]
        for bench in data['bench']:
            for slot in dynasty.destinations(state,bench):
                key=slots[slot]
                exposure=state['stats'].get(key,{}).get('n',0)-before.get(key,{}).get('n',0)
                bio=data['players'][key]
                durable=bio['revealed'] and bio['gift']=='durable'
                minimum=(45 if slot in dynasty.ARMS else 38)+(12 if durable else 0)
                if exposure>=minimum:
                    availability.append((slot in dynasty.ARMS and draw.randrange(3)!=0,exposure,slot,key,bench))
        if availability:
            _, exposure, slot, key, bench=max(availability)
            return offer('strain',key,slot=slot,reserve=bench,pa=exposure)
    if 'usage' not in used and day>=25 and draw.randrange(3)==0:
        unused=[key for key in data['bench'] if key not in data['plans'] and state['stats'].get(key,{}).get('n',0)<12]
        if unused:
            key=draw.choice(unused)
            return offer('usage',key,slot=dynasty.destinations(state,key)[0],goal=36)
    if 'future' not in used and data['number']>=2 and day>=42 and draw.randrange(2)==0:
        rising=[key for key in (*lineup,*data['bench']) if
                (bio:=data['players'][key])['history'] and bio['age']<=28 and
                bio['experience']>=680 and not bio['extra'] and bio['path']!='veteran']
        if rising:
            key=max(rising,key=lambda player:data['players'][player]['experience'])
            slot=lineup[key] if key in lineup else dynasty.destinations(state,key)[0]
            return offer('future',key,slot=slot,goal=62 if slot in dynasty.ARMS else 52)
    if state.get('rival_team') and 'rival' not in used and not data.get('reunited') and draw.randrange(5)==0:
        rival=state['rival_team']
        opponent=next((key for key,name in season.TEAMS.items() if name==rival),None)
        schedule=season.schedule(state['seed'])
        count=sum(any(state['team'] in fixture and opponent in fixture for fixture in series)
                  for series in schedule[day:day+15])
        if count>=2:
            player=max((key for key in lineup if lineup[key] in season.POSITIONS),
                       key=lambda key:state['stats'].get(key,{}).get('n',0))
            opposing=next(row['rank'] for row in season.table(state['standings']) if row['team']==opponent)
            return offer('rival',player,opponent=rival,rival_rank=opposing,goal=2,partner=player)
    return None


def start(state,event,choice):
    key=event['player']; slot=event['slot']
    pitcher=slot in dynasty.ARMS
    if choice=='recover':
        return key,8,None
    if choice=='limited':
        return key,8,('other','walk',.010) if pitcher else ('hit_other','other',.010)
    if choice=='audition':
        event['goal']=48 if pitcher else 36
        return key,15,None
    if choice=='play_youth':
        event['goal']=62 if pitcher else 52
        return key,15,None
    if choice=='lift':
        return key,18,None
    return key,15,None


def lineup(state,roster,day):
    data=state['dynasty']
    for event in state.get('season_events',()):
        choice=event.get('choice')
        if event['status']!='active' or not event['day']<day<=event['end']:
            continue
        slot=event.get('slot')
        if choice=='recover':
            key=event['player']
            reserve=event['reserve']
            actual=next((field for field,player in roster.items() if player==key),None)
            if not actual or reserve not in (*data['bench'],*state['roster'].values()):
                break
            if reserve not in roster.values():
                roster[actual]=reserve
            elif roster[actual]!=reserve and actual in dynasty.destinations(state,reserve):
                cover=next(field for field,player in roster.items() if player==reserve)
                roster[actual]=reserve
                if state['roster'][cover]!=key and state['roster'][cover] not in roster.values():
                    roster[cover]=state['roster'][cover]
                else:
                    roster[actual]=key
            if key not in roster.values():
                return {'out':key,'in':reserve}
        if choice in ('audition','play_youth','lift') and event['player'] in data['bench'] and event['player'] not in roster.values():
            roster[slot]=event['player']
            return {'slot':slot,'player':event['player']}
    return None


def progress(state,event):
    if event['choice']=='push_table':
        return {'wins':state['standings'][state['team']]['w']-event['initial_w']}
    return {}


def settle(state,event,result,day,game):
    choice=event['choice']
    data=state['dynasty']
    if choice=='recover' and game.get('assignment',{}).get('out')==event['player']:
        event['rested']=event.get('rested',0)+1
    if day!=event['end']:
        return None
    if choice=='audition' and result['n']>=event['goal']:
        data['players'][event['target']]['experience']+=28
        return 'audition'
    if choice=='lift' and result['n']>=event['goal']:
        key=event['target']
        bio=data['players'][key]
        chance=3 if bio['path'] in ('late','genius') else 2
        if dynasty.rng(state,'late-breakthrough',data['number'],key).randrange(5)<chance:
            bio['extra']=.006 if event['slot'] in dynasty.ARMS else .004
            bio['experience']=min(2200,bio['experience']+240)
            bio['notes'].append({'year':data['number'],'day':day,'label':'잠재력 돌파'})
            return 'future'
    if choice=='play_youth' and result['n']>=event['goal'] or choice=='push_table' and result['wins']>=event['goal']:
        data['trust']=min(100,data['trust']+5)
        return 'board'
    return None
