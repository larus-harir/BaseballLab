"""Shared roster ownership, registration, and offseason transactions."""
from datetime import date, timedelta

from . import lifecycle as rules, positions, records, season, transactions


def award(state,code):
    world=rules.league(state)
    milestones=world.setdefault('milestones',[])
    item={'code':code,'year':rules.current_year(state)}
    if item not in milestones:
        milestones.append(item)


def enable(state):
    state['dynasty']['lifecycle']={'rules':rules.RULE_YEAR,'players':{},'teams':{},'days':{},'registered':[]}
    state['draft_classics']=False


def sign_opening(state,key,team,primary,identity,*,rookie=False,arrival='개막 선수단'):
    world=rules.league(state)
    if key in world['players']:
        return world['players'][key]
    imports=sum(bio['owner']==team and bio['nation']!='대한민국' for bio in world['players'].values())
    bio=rules.create_player(state,key,team,primary,identity,
                            debut=rules.current_year(state) if rookie else None,origin=arrival,
                            nation='대한민국' if rookie or imports>=2 else None)
    world['players'][key]=bio
    return bio


def pool(state,primary,excluded=()):
    world=rules.league(state)
    role='pitcher' if primary in (positions.STARTER,*season.SLOTS[9:]) else 'batter'
    native=positions.scouting_pools(state['dynasty']['seed']).get(primary,())
    profiles=season.league()[0]
    keys=[key for key in native if key not in world['players'] and key not in excluded]
    if keys:
        return keys
    return [key for key,profile in profiles.items() if profile['year']==rules.RULE_YEAR
            and profile['role']==role and key not in world['players'] and key not in excluded]


def player_key(state,slot,team):
    primary=positions.slot_position(slot)
    if primary==positions.DH:
        primary='1루수'
    return rules.random_for(state,'vacancy',rules.current_year(state),team,slot).choice(pool(state,primary)),primary


def add_middle(state,team,roster):
    key,primary=player_key(state,season.RELIEF_2,team)
    sign_opening(state,key,team,primary,transactions.identity(state,team,key),arrival='불펜 보강')
    roster[season.RELIEF_2]=key
    return key,primary


def assemble(state):
    world=rules.league(state)
    if world['teams']:
        return
    for team,template in transactions.default_rosters().items():
        if team==state['team']:
            continue
        roster={}
        for slot,key in template.items():
            primary=transactions.primary_position(state,team,key,slot)
            if key in world['players']:
                key,primary=player_key(state,slot,team)
            sign_opening(state,key,team,primary,transactions.identity(state,team,key))
            roster[slot]=key
        if season.RELIEF_2 in season.slots(state):
            add_middle(state,team,roster)
        world['teams'][team]=roster


def roster_pool(state, team):
    world=rules.league(state)
    return [key for key,bio in world['players'].items() if bio['owner']==team and rules.available(bio)]


def compatible(bio,slot):
    primary=bio['primary']
    return (primary==positions.slot_position(slot) or slot==positions.DH and primary in positions.FIELD)


def prospect(state,key,team,primary,age):
    return rules.create_player(state,key,team,primary,{'name':transactions.identity(state,team,key)['name'],'age':age},
                               debut=rules.current_year(state),origin='신인 지명',nation='대한민국')


def observe_day(state,day,own_lineup):
    world=rules.league(state)
    identities={key for roster in world['teams'].values() for key in roster.values()}
    identities.update(state['roster'].values())
    identities.update(own_lineup.values())
    identities.update(state['dynasty']['plans'])
    if 'farm' in state['dynasty']:
        identities.update(state['dynasty']['bench'])
    active={key for key in identities if rules.available(world['players'][key])}
    gap=(rules.game_date(state,day)-rules.game_date(state,day-1)).days-1 if day>1 else 0
    for key in active:
        world['days'][key]=world['days'].get(key,0)+1
    if gap:
        for key in world['registered']:
            world['days'][key]+=gap
    world['registered']=sorted(active)


def date_change(state,day):
    world=rules.league(state)
    stamp=rules.game_date(state,day).isoformat()
    changed=False
    for key,bio in world['players'].items():
        if not rules.service_status(bio,stamp):
            continue
        team=bio['owner']
        if team==state['team']:
            world.setdefault('news',[]).append({'name':bio['name'],'label':'군 복무를 마치고 복귀했습니다.'})
        elif team in world['teams']:
            roster=world['teams'][team]
            if key in roster.values():
                continue
            fit=next((slot for slot in roster if compatible(bio,slot)),None)
            if fit:
                roster[fit]=key
                changed=True
    return changed


def call_back(state,key,release):
    world=rules.league(state)
    roster=state['roster']
    d=state['dynasty']
    bio=world['players'].get(key) if isinstance(key,str) else None
    if (not bio or bio['owner']!=state['team'] or not rules.available(bio) or
            key in (*roster.values(),*d['bench'],*d.get('farm',{}).get('players',()))):
        raise ValueError('복귀 또는 등록 대기 중인 선수를 선택하세요.')
    if release not in d['bench']:
        raise ValueError('등록할 후보 자리를 선택하세요.')
    d['bench'][d['bench'].index(release)]=key
    d['plans'].pop(release,None)
    d['coaching']=[player for player in d['coaching'] if player!=release]
    bio['notes'].append({'year':rules.current_year(state),'label':'복귀 후 선수단 등록','team':state['team']})


def move(state,key,team,label):
    bio=rules.league(state)['players'][key]
    former=bio['owner'] or bio.get('former')
    bio.update(owner=team,former=former)
    bio['notes'].append({'year':rules.current_year(state),'label':label,'team':team})


def traded(state,proposal):
    world=rules.league(state)
    mine=state['team']; other=proposal['team']
    key=proposal['in']; player=proposal['out']
    if world['players'][key]['owner']!=other or world['players'][player]['owner']!=mine:
        raise ValueError('현재 선수 소속과 트레이드 제안이 일치하지 않습니다.')
    move(state,key,mine,'트레이드 영입')
    move(state,player,other,'트레이드 이적')
    world['teams'][other][proposal['slot']]=player


def finish(state,awards):
    world=rules.league(state)
    year=rules.current_year(state)
    mine=state['team']
    all_awards={(row['team'],row['name']) for row in [awards['mvp'],*awards['titles'],*awards['gloves']] if row}
    scorebooks={**state['league_stats'],mine:state['stats']}
    won=state['postseason']['champion']
    for key,bio in world['players'].items():
        lines=[stats[key] for stats in scorebooks.values() if key in stats]
        days=world['days'].get(key,0)
        if bio['owner'] is None and not days:
            continue
        raw={stat:sum(line.get(stat,0) for line in lines) for stat in
             ('games','n','outs','single','double','triple','home_run','walk','hbp','ra','strikeout')}
        rules.close_service(bio,year,days,raw['games'],raw['outs'])
        role=season.league()[0][key]['role']
        line=records.display(raw,role,True)
        if role=='batter':
            quality=(line['obp'] or 0)+(line['slg'] or 0)-.22
        else:
            quality=.83-(line['era'] if raw['outs'] else 8)*.065+raw['strikeout']/max(1,raw['n'])*.18
        prize=(bio['owner'],bio['name']) in all_awards
        if raw['n'] or days:
            splits=[{'team':team,'line':records.display(stats[key],role,True)}
                    for team,stats in scorebooks.items() if key in stats]
            bio['history'].append({'year':year,'team':bio['owner'],'n':raw['n'],'quality':round(quality,5),
                                   'award':prize,'title':won==bio['owner'],'line':line,'splits':splits})
        promise=bio.pop('promise',None)
        if promise:
            previous=next((row for row in reversed(bio['history'][:-1]) if row['n']>=85),None)
            met=(won==bio['owner'] if promise=='title' else
                 raw['n']>=160 if promise=='role' else
                 raw['n']>=90 and (previous is None or quality>=previous['quality']-.03))
            bio['bond']=max(0,min(100,bio['bond']+(12 if met else -16)))
            bio['notes'].append({'year':year,'team':bio['owner'],'label':'잔류 약속 달성' if met else '잔류 약속 미달'})
        elif raw['n']>=160:
            bio['bond']=min(100,bio['bond']+3)
        if key in state['dynasty']['players'] and bio['owner']==mine:
            bio['experience']=state['dynasty']['players'][key]['experience']
            bio['decline']=state['dynasty']['players'][key]['decline']
        else:
            points=min(680,raw['n']*(.37 if role=='pitcher' else 1))
            bio['experience']=round(min(2200,bio['experience']+points*(.35 if year-bio['birth']>=31 else 1)),4)
        if bio['owner']==mine and raw['n']>=150:
            if bio.get('returned')==year:
                award(state,'return')
            if bio.get('fa_join')==year and (won==mine or prize):
                award(state,'fa_impact')


def career_offer(state,key,bio,year):
    owner=bio['owner']
    if rules.military_due(bio,year):
        choices=['support','respect']
        if rules.can_defer(bio,year):
            choices.append('delay')
        return {'kind':'military','player':key,'choices':choices}
    if not rules.available(bio):
        return None
    gate=rules.eligibility(bio,year)
    interest=rules.market_interest(bio,year)
    draw=rules.random_for(state,'career-wish',year,key).random()
    informed=interest>=.45 and (bio['goal']=='overseas' or interest>=.59)
    if (gate['posting'] and bio.get('post_year')!=year and informed
            and not bio.get('international') and draw<.58
            and not any(player.get('post_year')==year and player.get('post_club')==owner
                        for player in rules.league(state)['players'].values())):
        return {'kind':'posting','player':key,'choices':['approve','retain','title'] if not bio['retention_used'] else ['approve','decline']}
    if gate['fa'] and (bio.get('fa_status') in (None,'new','renewed')
                       or draw < .34+(bio['goal'] not in ('loyal','win'))*.26):
        choices=['retain','market']
        if gate['overseas_fa'] and informed:
            choices.append('international')
        return {'kind':'fa','player':key,'choices':choices}
    return None


def winter(state):
    world=rules.league(state)
    year=rules.current_year(state)
    mine=state['team']
    off=state['dynasty']['offseason']
    world['winter']={'pending':[],'market':[],'signing':None,'attempted':False,'results':[]}
    for key,bio in world['players'].items():
        if bio['owner'] is None:
            if bio['status']=='free':
                if year-bio['birth']>=41:
                    bio['status']='retired'
                    bio['notes'].append({'year':year,'team':None,'label':'미계약 후 현역 은퇴'})
                else:
                    world['winter']['market'].append(key)
            continue
        gate=rules.eligibility(bio,year)
        old=bio.get('fa_status')
        if gate['deferred']:
            bio['fa_status']='deferred'
        elif gate['fa']:
            bio['fa_status']=('maintained' if old in ('new','renewed','maintained') else
                              'renewed' if gate['requalifying'] else 'new')
        elif old!='exercised':
            bio['fa_status']='waiting'
        if bio['owner']==mine:
            if key in off['retiring']:
                if year-bio['birth']<40 and not bio.get('farewell_used'):
                    world['winter']['pending'].append({'kind':'farewell','player':key,'choices':['respect','last']})
                continue
        elif rules.available(bio) and retirement(state,key,bio):
            bio['status']='retired'
            move(state,key,None,'현역 은퇴')
            continue
        offer=career_offer(state,key,bio,year)
        if not offer:
            continue
        if bio['owner']==mine:
            world['winter']['pending'].append(offer)
        else:
            choice={'military':'respect','posting':'approve','fa':'market'}[offer['kind']]
            if offer['kind']=='fa' and bio['goal']=='loyal' and bio['bond']>=57:
                choice='retain'
            resolve(state,offer,choice)
    world['winter']['pending'].sort(key=lambda row:(row['kind'],row['player']))


def retirement(state,key,bio):
    age=rules.current_year(state)-bio['birth']
    if age>=41:
        return True
    resilience=min(2,int(bio['experience']/900))
    return age>=34 and rules.random_for(state,'retire',rules.current_year(state),key).random()<max(0,(age-33-resilience)*.102)


def record_move(state,bio,label):
    year=rules.current_year(state)
    bio['notes'].append({'year':year,'label':label,'team':bio['owner']})
    if bio['owner']==state['team'] or bio.get('former')==state['team']:
        rules.league(state)['winter']['results'].append({'name':bio['name'],'label':label})


def post(state,key,year):
    world=rules.league(state)
    bio=world['players'][key]; owner=bio['owner']
    if (not rules.eligibility(bio,year)['posting'] or bio.get('post_year')==year or
            any(row.get('post_club')==owner and row['post_year']==year for row in world['players'].values())):
        record_move(state,bio,'올해 포스팅 신청 기회 종료')
        return
    posted=date(year,11,15)
    bio.update(post_year=year,post_club=owner,post_date=posted.isoformat(),
               post_deadline=(posted+timedelta(days=30)).isoformat())
    if rules.random_for(state,'mlb-post',year,key).random()<min(.84,max(.13,rules.market_interest(bio,year)-.14)):
        move(state,key,None,'포스팅 해외 이적')
        bio['status']='overseas'
        bio['international']='포스팅'
        bio['overseas_start']=year+1
        if owner==state['team'] and bio['experience']>=150:
            award(state,'export')
        record_move(state,bio,'포스팅 계약 성사')
    else:
        bio['post_result']='failed'
        record_move(state,bio,'포스팅 계약 불발 · 구단 복귀')


def market_enter(state,key,bio):
    if not rules.eligibility(bio,rules.current_year(state))['fa']:
        raise ValueError('FA 권리 행사 요건을 충족하지 않았습니다.')
    world=rules.league(state)
    former=bio['owner']
    move(state,key,None,'FA 권리 행사')
    bio.update(status='free',fa_reset=bio['fa'],fragment=[0,0,0],fragment_count=0,fa_status='exercised',former=former)
    world['winter']['market'].append(key)


def resolve(state,offer,choice):
    world=rules.league(state)
    key=offer['player']; bio=world['players'][key]
    year=rules.current_year(state)
    kind=offer['kind']
    draw=rules.random_for(state,'negotiation',year,key,kind).random()
    if kind=='military':
        if choice=='delay':
            if not rules.can_defer(bio,year):
                raise ValueError('승인 가능한 재학 연기 조건을 충족하지 않았습니다.')
            if draw<bio['bond']/100+.12:
                bio.update(delays=1,return_to_duty=year+1,promise='growth')
                record_move(state,bio,'선수와 합의해 재학 연기 사용')
                return
        rules.enroll(bio,year)
        if choice=='support':
            bio['bond']=min(100,bio['bond']+4)
        record_move(state,bio,'11월 입영 예정')
    elif kind=='posting':
        if choice in ('retain','title') and not bio['retention_used']:
            bonus=.20 if choice=='title' and state['dynasty']['streak']>=2 else .03
            bio['retention_used']=True
            if draw<min(.86,bio['bond']/100+bonus):
                bio['promise']='title' if choice=='title' else 'role'
                record_move(state,bio,'한 시즌 잔류 약속')
                return
            record_move(state,bio,'잔류 제안을 거절했습니다.')
            return 'approval_due'
        if choice=='decline':
            bio['bond']=max(0,bio['bond']-12)
            record_move(state,bio,'구단 승인 보류')
        else:
            post(state,key,year)
    elif kind=='fa':
        gate=rules.eligibility(bio,year)
        if not gate['fa']:
            raise ValueError('FA 자격이 없거나 계약기간이 남았습니다.')
        if choice=='retain' and (draw < min(.96,bio['bond']/100+.24) or bio['owner']!=state['team']):
            bio.update(contract_end=year+2,promise='role',fa_status='deferred')
            record_move(state,bio,'2년 잔류 계약 · FA 행사 유보')
        elif choice=='international':
            if not gate['overseas_fa']:
                raise ValueError('해외 자유계약 요건을 충족하지 않았습니다.')
            if draw<rules.market_interest(bio,year)-.12:
                move(state,key,None,'해외 FA 계약')
                bio.update(status='overseas',international='FA',overseas_start=year+1,
                           fa_reset=bio['fa'],fragment=[0,0,0],fragment_count=0)
                record_move(state,bio,'해외 FA 계약 성사')
            else:
                record_move(state,bio,'해외 FA 계약 불발 · 국내 시장 진출')
                market_enter(state,key,bio)
        else:
            market_enter(state,key,bio)
    elif choice=='last':
        bio['farewell_used']=True
        if draw<bio['bond']/100+.1:
            state['dynasty']['offseason']['retiring'].remove(key)
            bio['promise']='role'
            record_move(state,bio,'한 시즌 더 현역으로')
        else:
            record_move(state,bio,'은퇴 결정 유지')


def choose(state,key,choice):
    pending=rules.league(state)['winter']['pending']
    if not pending or pending[0]['player']!=key or choice not in pending[0]['choices']:
        raise ValueError('현재 진로 결정의 선택지를 확인하세요.')
    offer=pending[0]
    result=resolve(state,offer,choice)
    pending.pop(0)
    if result=='approval_due':
        pending.insert(0,{**offer,'choices':['approve','decline']})
    bio=rules.league(state)['players'][key]
    if bio.get('post_year')==rules.current_year(state):
        pending[:]=[offer for offer in pending if offer['kind']!='posting']


def sign_fa(state,key,release,role):
    world=rules.league(state); winter_state=world['winter']
    if (winter_state['pending'] or winter_state['attempted'] or key not in winter_state['market']
            or state['dynasty']['offseason']['consumed'] or role not in ('role','growth')):
        raise ValueError('현재 교섭할 수 있는 FA와 역할을 확인하세요.')
    bio=world['players'][key]
    if bio['status']!='free':
        raise ValueError('이미 계약한 선수입니다.')
    bench=state['dynasty']['bench']
    if (release not in bench or not rules.available(world['players'][release])
            or world['players'][release]['owner']!=state['team']
            or release in state['dynasty']['offseason']['retiring']):
        raise ValueError('FA에게 내줄 후보 자리를 선택하세요.')
    year=rules.current_year(state)
    winter_state['attempted']=True
    rank=state['dynasty']['history'][-1]['rank']
    odds=.55+(.13 if rank<=5 else 0)+(.17 if role=='role' and bio['goal']=='play' else 0)
    if bio['former']==state['team']:
        odds+=.16
    odds-=.19 if rules.market_interest(bio,year)>=.57 else 0
    if rules.random_for(state,'market-offer',year,key).random()>=odds:
        winter_state['results'].append({'name':bio['name'],'label':'영입 제안을 거절했습니다.'})
        return
    move(state,key,state['team'],'FA 계약')
    bio.update(status='active',contract_end=year+2,promise=role,fa_join=year+1)
    winter_state['signing']={'player':key,'release':release,'role':role}
    winter_state['results'].append({'name':bio['name'],'label':'FA 2년 계약 확정'})


def close_winter(previous, fresh):
    """Resolve outstanding CPU bids, then update exclusive club rights before lineup construction."""
    data=fresh['dynasty']
    world=rules.league(fresh)
    winter_state=world.pop('winter',None)
    world['days']={};world['registered']=[]
    if not winter_state:
        return
    mine=fresh['team']; year=rules.current_year(fresh)
    external=set()
    for key in winter_state['market']:
        bio=world['players'][key]
        if bio['status']!='free':
            continue
        teams=[team for team in world['teams'] if team not in external]
        teams.sort(key=lambda team:(season.win_rate(previous['standings'][team]) if bio['goal']=='win' else 0,
                                    rules.random_for(fresh,'cpu-market',key,team).random()),reverse=True)
        if teams:
            target=teams[0]
            external.add(target)
            move(fresh,key,target,'FA 이적')
            bio.update(status='active',contract_end=year+1,promise='role')
            roster=world['teams'][target]
            slot=next((slot for slot,player in roster.items() if player==key),None)
            if slot is None:
                slot=next((slot for slot in roster if compatible(bio,slot)),None)
            if slot:
                roster[slot]=key
    for key in previous['dynasty']['offseason']['retiring']:
        bio=world['players'][key]
        if bio['owner']==mine:
            if sum(row['team']==mine and row['n']>=120 for row in bio['history'])>=3:
                award(fresh,'farewell')
            bio['status']='retired'
            move(fresh,key,None,'현역 은퇴')
    for key,bio in world['players'].items():
        if bio['owner'] is None:
            continue
        rules.service_status(bio,rules.game_date(fresh,1).isoformat())
        age=year-bio['birth']
        if age==25 and bio['goal']=='improve':
            bio['goal']='overseas' if rules.form(bio)>=.55 else 'play'
        if age==33 and bio['goal'] in ('improve','play','overseas'):
            bio['goal']='loyal' if bio['owner']==bio['origin'] and bio['bond']>=60 else 'win'
        if age>=31 and bio['owner']!=mine:
            coefficient=.00065 if season.league()[0][key]['role']=='pitcher' else .0008
            bio['decline']=round(min(.045,bio['decline']+max(0,age-31)*coefficient*
                                      rules.random_for(fresh,'aging',key,year).uniform(.6,1.3)),6)
    order=sorted(world['teams'],key=lambda team:(season.win_rate(previous['standings'][team]),team))
    for team in order:
        roster=world['teams'][team]
        unfilled=[slot for slot,key in roster.items()
                  if not rules.available(world['players'][key]) or world['players'][key]['owner']!=team]
        role=positions.slot_position(unfilled[0]) if unfilled else rules.random_for(fresh,'cpu-draft',team).choice(
            [*positions.FIELD,positions.STARTER])
        role='1루수' if role==positions.DH else role
        key=rules.random_for(fresh,'cpu-rookie',team).choice(pool(fresh,role))
        world['players'][key]=prospect(fresh,key,team,role,rules.random_for(fresh,'cpu-age',team).randint(19,22))
        for slot in unfilled:
            possible=[key for key in roster_pool(fresh,team) if key not in roster.values() and compatible(world['players'][key],slot)]
            if possible:
                roster[slot]=max(possible,key=lambda player:rules.market_interest(world['players'][player],year))
            else:
                reserve,primary=player_key(fresh,slot,team)
                sign_opening(fresh,reserve,team,primary,transactions.identity(fresh,team,reserve),rookie=True,
                             arrival='육성선수 보강')
                roster[slot]=reserve
    world['news']=winter_state['results']
    return winter_state['signing']


def opponent_development(bio, role):
    delta=min(.018,bio['experience']*.000018)-bio['decline']
    if not delta:
        return ()
    bank,skill=('walk','other') if role=='pitcher' else ('other','hit_other')
    return ((bank,skill,delta),) if delta>0 else ((skill,bank,-delta),)


def cpu_effects(state):
    mine=state['team']
    outcomes={}
    for key,bio in rules.league(state)['players'].items():
        if bio['owner'] in (mine,None):
            continue
        if moves:=opponent_development(bio,season.league()[0][key]['role']):
            outcomes[key]=moves
    return outcomes


def validate_lineups(state,own):
    world=rules.league(state)
    seen=set()
    for team,roster in (*world['teams'].items(),(state['team'],own)):
        for key in roster.values():
            bio=world['players'][key]
            if key in seen or bio['owner']!=team or not rules.available(bio):
                raise ValueError('리그 명단의 소속 또는 출전 자격이 일치하지 않습니다.')
            seen.add(key)


def player_view(state,key):
    world=rules.league(state)
    if not world or key not in world['players']:
        return None
    bio=world['players'][key]
    year=rules.current_year(state)
    gate=rules.eligibility(bio,year)
    owner=bio['owner']
    goal={'play':'꾸준한 출전','improve':'기량 성장','loyal':'한 구단에서 오래 뛰기',
          'win':'우승 도전','overseas':'해외 진출'}[bio['goal']]
    return {**gate,'id':key,'name':bio['name'],'birth':bio['birth'],'nation':bio['nation'],'age':year-bio['birth'],
            'career_year':year-bio['debut']+1,'debut':bio['debut'],'entry_age':bio['entry_age'],
            'education':{'import':'외국인 계약','school':'고교 출신','college':'4년제 대학 졸업',
                         'early':'대학 재학 중 지명'}[bio['education']],
            'goal':goal,'contract_end':bio['contract_end'],'status':bio['status'],
            'military':rules.SERVICE_LABELS[bio['military']],'starts':bio['starts'],'ends':bio['ends'],
            'owner':state['name'] if owner==state['team'] else season.TEAMS.get(owner),
            'previous':season.TEAMS.get(bio.get('former')),'registered':world['days'].get(key,0),
            'fa_status':bio.get('fa_status','waiting'),'international':bio.get('international'),
            'overseas_years':max(0,year-bio.get('overseas_start',year)+1) if bio.get('international') else 0,
            'interest':rules.market_interest(bio,year)>=.56,'post_date':bio.get('post_date'),
            'post_deadline':bio.get('post_deadline'),'promise':bio.get('promise'),
            'primary':bio['primary'],'history':bio['history'],'service_records':bio['service_records'],
            'notes':bio['notes']}


def departures(state):
    """Show approaching milestones without revealing next winter's random decisions."""
    world=rules.league(state)
    roster=state['roster']
    year=rules.current_year(state)
    soon=[]
    for slot,key in roster.items():
        bio=world['players'][key]
        gate=rules.eligibility(bio,year)
        reasons=[]
        if bio['military'] in ('scheduled','serving'):
            reasons.append('입대 확정')
        elif bio['military']=='due' and year-bio['birth']>=bio['due_age']-1:
            reasons.append('입대 가능')
        if rules.available(bio) and bio['nation']=='대한민국' and gate['fa_credit']>=gate['fa_need']-1 and bio['contract_end']<=year:
            reasons.append('FA 가능')
        if gate['posting'] and rules.market_interest(bio,year)>=.56:
            reasons.append('해외 구단 관심')
        if year-bio['birth']>=34:
            reasons.append('은퇴 가능')
        if reasons:
            soon.append({'id':key,'slot':slot,'name':bio['name'],'reasons':reasons})
    return soon


def view(state):
    world=rules.league(state)
    if not world:
        return None
    mine=state['team']
    active=set((*state['roster'].values(),*state['dynasty']['bench'],*state['dynasty'].get('farm',{}).get('players',())))
    names=world['players']
    result={'year':rules.current_year(state),'news':world.get('news',[])[-8:],
            'service':[player_view(state,key) for key,bio in names.items()
                       if bio['owner']==mine and bio['military'] in ('scheduled','serving')],
            'waiting':[player_view(state,key) for key,bio in names.items()
                       if bio['owner']==mine and key not in active and rules.available(bio)]}
    if winter_state:=world.get('winter'):
        queue=winter_state['pending']
        pending={**queue[0], 'bio':player_view(state,queue[0]['player'])} if queue else None
        market=[key for key in winter_state['market'] if names[key]['status']=='free']
        market.sort(key=lambda key:rules.market_interest(names[key],result['year']),reverse=True)
        result['winter']={'pending':pending,'remaining':len(queue),'attempted':winter_state['attempted'],
                          'market':[player_view(state,key) for key in market],
                          'results':winter_state['results'],
                          'releases':[{'id':key,'name':names[key]['name']} for key in state['dynasty']['bench']
                                      if names[key]['owner']==mine and rules.available(names[key])
                                      and key!=(winter_state['signing'] or {}).get('release')
                                      and key not in state['dynasty']['offseason']['retiring']]}
    return result
