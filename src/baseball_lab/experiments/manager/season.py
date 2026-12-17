"""KBO season scheduling and evidence-based plate appearance simulation."""
from collections import Counter
from contextvars import ContextVar
import json
from fractions import Fraction
from functools import lru_cache
from random import Random

from baseball_lab.data.compact import index, iter_players
from baseball_lab.matchup.event_schema import partition
from baseball_lab.matchup.models import generalized_log5

YEAR = 2026
GAMES = 144
BLOCK = 30
MAX_INNINGS = 11
# Opening weekend, Tuesday–Thursday/Friday–Sunday series, then shorter series.
SERIES_LENGTHS = (2,) + (3,) * 36 + (2,) * 17
TEAMS = {
    'KIA':'타이거즈', 'LG':'트윈스', '두산':'베어스', '롯데':'자이언츠', '삼성':'라이온즈',
    '한화':'이글스', 'SSG':'랜더스', 'NC':'다이노스', 'KT':'위즈', '키움':'히어로즈',
}
POSITIONS = ('포수', '1루수', '2루수', '3루수', '유격수', '좌익수', '중견수', '우익수', '지명타자')
SLOTS = (*POSITIONS, *(f'선발 {i}' for i in range(1,6)), '중간계투', '마무리')
RELIEF_2 = '중간계투 2'
EXTENDED_SLOTS = (*SLOTS[:-1], RELIEF_2, SLOTS[-1])
TRAINING = {'batter':{'contact':('hit_other',1,'컨택'), 'eye':('walk',1,'선구안'), 'power':('home_run',1,'장타력')},
            'pitcher':{'control':('walk',-1,'제구'), 'stuff':('strikeout',1,'탈삼진'), 'limit':('home_run',-1,'피홈런 억제')}}
FIELDS = ('HBP', 'HR')
# Asset-backed classic seasons, with birth year and representative position.
CLASSICS = {(2014,'강정호','batter'):(1987,'유격수'), (2015,'테임즈','batter'):(1986,'1루수'),
            (2015,'박병호','batter'):(1986,'1루수'), (2010,'이대호','batter'):(1982,'3루수'),
            (2010,'류현진','pitcher'):(1987,'선발투수'), (2011,'윤석민','pitcher'):(1986,'선발투수'),
            (2011,'오승환','pitcher'):(1982,'마무리')}


def slots(state):
    return EXTENDED_SLOTS if 'farm' in state.get('dynasty', {}) else SLOTS


def schedule(seed, *, by_series=True):
    ring=list(TEAMS)
    rng=Random(seed)
    rng.shuffle(ring)
    rounds=[]
    for turn in range(len(ring)-1):
        matchups=list(zip(ring[:5],reversed(ring[5:])))
        if by_series:
            rounds.append([(home,away) for away,home in matchups] if turn%2 else matchups)
        else:
            rounds.append([(home,away) if (turn+i)%2 else (away,home)
                           for i,(away,home) in enumerate(matchups)])
        ring=[ring[0],ring[-1],*ring[1:-1]]
    reversed_venues=[[(home,away) for away,home in matchups] for matchups in rounds]
    if not by_series:
        return (rounds+reversed_venues)*8
    # Every pair plays a two-game and two three-game series at each venue.
    three_game_rounds=(reversed_venues+rounds)*2
    series=rounds[:1]+three_game_rounds+rounds[1:]+reversed_venues
    return [matchups for size,matchups in zip(SERIES_LENGTHS,series,strict=True) for _ in range(size)]


def series_game(day):
    for size in SERIES_LENGTHS:
        if 1<=day<=size:
            return size,day
        day-=size
    raise ValueError('정규시즌 경기 번호를 확인하세요.')


@lru_cache(maxsize=1)
def league():
    profiles={}
    teams={team:{'batter':[], 'pitcher':[]} for team in TEAMS}
    for row in iter_players():
        if row['league']!='KBO' or row['source_namespace']!='kaggle-netsong-kbo':
            continue
        role=row['role'];team=row['source_fields']['team_label']
        year=row['season'];name=row['source_fields']['Name']
        classic=CLASSICS.get((year,name,role))
        if (year!=YEAR or team not in teams) and classic is None:
            continue
        counts=row['counts']
        try:
            events=partition(counts,role,FIELDS)
        except ValueError:
            continue
        if role=='batter' and any(type(counts[key]) is not int for key in ('2B','3B')):
            continue
        n=sum(events.values());games=counts['G'] or 0
        key=row['entity_id']
        profile={'id':key,'name':name,'role':role,'team':team,'n':n,'events':events,'year':year,
                 'games':games,'ip_per_game':(counts['IP_OUTS'] or 0)/max(1,games)}
        if role=='batter':
            singles=events['hit_other']-counts['2B']-counts['3B']
            if singles<0:
                continue
            profile['hit_mix']=(singles,counts['2B'],counts['3B'])
            sb,cs=counts['SB'],counts['CS']
            profile['steal_attempt_rate']=(sb+cs)/n if n and sb is not None and cs is not None else None
            if sb is not None and cs is not None:
                profile['steals']=(sb,cs,singles+counts['BB']+counts['HBP'])
        if classic is not None:
            birth_year,position=classic
            profile.update(age=year-birth_year,position=position)
        profiles[key]=profile
        if year==YEAR:teams[team][role].append(key)
    total=Counter()
    for p in profiles.values():
        if p['role']=='batter' and p['year']==YEAR:total.update(p['events'])
    reference={event:n/sum(total.values()) for event,n in total.items()}
    hit_mix=tuple(sum(p['hit_mix'][i] for p in profiles.values() if p['role']=='batter' and p['year']==YEAR) for i in range(3))
    runners=[p for p in profiles.values() if p['year']==YEAR and p.get('steal_attempt_rate') is not None]
    attempt_prior=sum(p['steal_attempt_rate']*p['n'] for p in runners)/sum(p['n'] for p in runners) if runners else 0.
    for p in profiles.values():
        # Same relative-rate inputs and 100 PA shrinkage as the matchup screen.
        p['rates']={k:(p['events'][k]+100*prior)/(p['n']+100) for k,prior in reference.items()}
        if p['role']=='batter' and not sum(p['hit_mix']):p['hit_mix']=hit_mix
        if p.get('steal_attempt_rate') is not None:
            p['steal_attempt_rate']=(p['steal_attempt_rate']*p['n']+100*attempt_prior)/(p['n']+100)
    pools={role:sorted(p['id'] for p in profiles.values() if p['year']==YEAR and p['role']==role and p['n']>=100) for role in TRAINING}
    benchmarks={}
    for role,choices in TRAINING.items():
        for focus,(event,sign,_) in choices.items():
            values=sorted(sign*profiles[key]['rates'][event] for key in pools[role])
            upper=values[3*(len(values)-1)//4]
            median=values[(len(values)-1)//2]
            benchmarks[focus]=(upper,upper-median)
    for roster in teams.values():
        roster['batter'].sort(key=lambda k:(-profiles[k]['n'],k))
        starters=sorted(roster['pitcher'],key=lambda k:(-(profiles[k]['n']>=100),-profiles[k]['ip_per_game'],k))[:5]
        relief=sorted(set(roster['pitcher'])-set(starters),key=lambda k:(-profiles[k]['games'],k))[:2]
        roster['batter']=roster['batter'][:9]
        roster['pitcher']=starters+relief
        if len(roster['batter'])!=9 or len(roster['pitcher'])!=7:
            raise ValueError('10개 팀의 시즌 명단이 충분하지 않습니다.')
    return profiles,teams,reference,pools,benchmarks


def role_for(slot):
    return 'batter' if slot in POSITIONS else 'pitcher'


def adjusted(profile,focus,rates=None):
    base=profile['rates']
    if rates is None:rates=base
    if not focus:return rates
    event,sign,_=TRAINING[profile['role']][focus]
    target,minimum=league()[4][focus]
    # Keep the upper-quartile benchmark and give already-strong players a
    # smaller bonus based on the league's median-to-quartile gap.
    bonus=max(target-sign*base[event],minimum)/4
    if focus=='stuff':
        source,destination='hit_other',event
    elif sign>0:
        source,destination='other',event
    else:
        source,destination=event,'other'
    amount=min(bonus,rates[source]/4)
    return {**rates,source:rates[source]-amount,destination:rates[destination]+amount}


def matchup_rates(batter,pitcher,reference,batting_focus=None,pitching_focus=None):
    rates,_,_=generalized_log5(batter['rates'],pitcher['rates'],reference)
    # Apply the bonuses after Log5 so normalization cannot weaken other outcomes.
    return adjusted(pitcher,pitching_focus,adjusted(batter,batting_focus,rates))


movement_assets = ContextVar('movement_assets', default=None)


def movement_world():
    return _movements(movement_assets.get())


@lru_cache(maxsize=2)
def _movements(folder):
    from baseball_lab.experiments.match.pitch_game.modern_world import ModernWorld, ASSET_SHA256
    subset=None
    if folder is not None:
        subset=json.loads((folder/f'KBO-{YEAR}.json').read_bytes())
        if subset['_asset_sha256']!=ASSET_SHA256:
            raise ValueError('주자 진루 자료의 버전이 맞지 않습니다.')
        subset['_inventory']=json.loads((folder/'inventory.json').read_bytes())
    world=ModernWorld(['KBO'],[YEAR],season_data=subset)
    world.begin_game(0)
    return world


def play(away,home,seed,day,cache,player_stats,*,max_innings=MAX_INNINGS,innings=None,fielding=None,accounts=None,
         scorebook=False,ledger=None,improved_hitters=(),tactics=None,league_tactics=False,bullpen=None,usage_day=None,command=None):
    from . import bullpen as relief, development,moments,records,skills

    profiles,_,reference,_,_=league()
    world=movement_world()
    rng=Random(seed);scores=[0,0];positions=[0,0]
    teams=[away,home]
    tactics=tactics or {}
    if accounts is None:accounts=tuple(player_stats if roster[3] else None for roster in teams)
    speed=skills.running_ratings() if fielding is not None else {}
    expectancy=skills.run_expectancy() if fielding is not None else None
    steals=skills.steal_rates() if scorebook else {}
    decisions=records.PitchingDecisions(tuple(roster[1][(day-1)%5] for roster in teams),accounts) if scorebook else None
    batter_positions=[{key:f'pa:{slot}' for slot,key,_ in roster[4]} for roster in teams] if scorebook else None
    appearances=[set(),set()] if league_tactics else None
    use_day=day if usage_day is None else usage_day
    outings=({}, {})
    active=[None,None]
    used=([set(),set()]) if bullpen is not None else None

    def matchup(hitter, pitcher, offense, inning, bases):
        # Both the scouting line and the actual draw use these same rates.
        defense = 1-offense
        focuses, op_focus = teams[offense][2], teams[defense][2]
        growth=improved_hitters[hitter] if teams[offense][3] and hitter in improved_hitters else None
        shifts=tactics.get(hitter, ()) if league_tactics or teams[offense][3] else ()
        if league_tactics or teams[defense][3]:
            shifts=shifts+tactics.get(pitcher,())
        if shifts and any(len(move)==4 for move in shifts):
            close=inning>=7 and abs(scores[0]-scores[1])<=2
            pressure=bases in (2,3,4,5,6,7)
            shifts=tuple(move[:3] for move in shifts if len(move)==3 or
                         (pressure if move[3]=='pressure' else close))
        pair=(hitter,pitcher,focuses.get(hitter),op_focus.get(pitcher),growth,shifts)
        if pair not in cache:
            q=matchup_rates(profiles[hitter],profiles[pitcher],reference,pair[2],pair[3])
            if growth:q=development.improve_batting(q,growth)
            for shift in shifts:q=development.shift(q,*shift)
            mix=profiles[hitter]['hit_mix']
            single_to_out=q['hit_other']*mix[0]/sum(mix)/q['other']
            cache[pair]=(tuple(q),tuple(q.values()),single_to_out)
        return cache[pair]

    def preview(hitter, pitcher, offense, inning, bases):
        events, weights, odds = matchup(hitter, pitcher, offense, inning, bases)
        rates = dict(zip(events, weights))
        if fielding is not None:
            # Average the same single/out conversion over the uniform fielder draw.
            fielders = teams[1-offense][4]
            shift = 0.
            for _, fielder, fit in fielders:
                saved, allowed = skills.contact_adjustment(fielding[fielder]*fit, odds)
                shift += rates['other']*(allowed-odds*saved)
            rates['hit_other'] += shift/len(fielders)
            rates['other'] -= shift/len(fielders)
        return rates

    for inning in range(1,max_innings+1):
        frame=[0,None]
        if innings is not None:innings.append(frame)
        for offense in (0,1):
            defense=1-offense
            if offense==1 and inning>=9 and scores[1]>scores[0]:return decisions.finish(scores) if decisions else tuple(scores)
            frame[offense]=0
            batters=teams[offense][0]
            _,opponents,_,_,fielders=teams[defense]
            hit_account,pitch_account=accounts[offense],accounts[defense]
            if used is None:
                pitcher=opponents[(day-1)%5 if inning<=5 else 5 if inning<=7 else 6]
            else:
                pitcher=relief.select(opponents,day,inning,scores[defense]-scores[offense],profiles,
                                      active[defense],used[defense],outings[defense],bullpen,use_day)
                if command is not None and defense==command.side:
                    pitcher=command.select(inning,pitcher,opponents,active[defense],used[defense],
                                           outings[defense],batters,positions[offense],scores,innings,matchup)
                active[defense]=pitcher
                used[defense].add(pitcher)
            if decisions:decisions.enter(defense,pitcher,scores[defense]-scores[offense])
            prior_outs=0
            outs=bases=0;runner=None;runners=[None,None,None];steal_chance=False
            for _ in range(100):
                if steal_chance and runners[0] and bases in (1,5):
                    runner_id=runners[0][0]
                    if ledger is not None:before=(*scores,outs,bases)
                    outs,bases,steal_result=skills.steal(runner_id,outs,bases,rng,steals)
                    if steal_result:
                        if ledger is not None:
                            moments.observe(ledger,inning,offense,steal_result,runner_id,pitcher,before,(*scores,outs,bases))
                        if steal_result=='sb':runners[1]=runners[0]
                        elif pitch_account is not None:add_stat(pitch_account,pitcher,'outs')
                        runners[0]=None
                        if hit_account is not None:add_stat(hit_account,runner_id,steal_result)
                    if outs==3:break
                steal_chance=False
                hitter=batters[positions[offense]]
                if command and hasattr(command,'intervene'):
                    replacement=command.intervene(teams,inning,offense,positions[offense],pitcher,
                                                  used[defense],scores,outs,bases,preview)
                    if replacement and offense==command.side:
                        hitter=replacement
                        batters=teams[offense][0]
                        if scorebook:batter_positions[offense][hitter]='pa:'+command.sub[0]
                    elif replacement:
                        if decisions:
                            decisions.rotations[defense][-1].outs+=outs
                            prior_outs=outs
                            decisions.enter(defense,replacement,scores[defense]-scores[offense])
                        pitcher=active[defense]=replacement
                        used[defense].add(pitcher)
                positions[offense]=(positions[offense]+1)%9
                if used is not None:
                    outings[defense][pitcher]=outings[defense].get(pitcher,0)+1
                    relief.record(bullpen,pitcher,use_day,outings[defense][pitcher])
                events,weights,single_to_out=matchup(hitter,pitcher,offense,inning,bases)
                event=rng.choices(events,weights=weights,k=1)[0]
                if event=='hit_other':
                    event=rng.choices(('single','double','triple'),weights=profiles[hitter]['hit_mix'],k=1)[0]
                if fielding is not None and event in ('single','other'):
                    _,fielder,fit=rng.choice(fielders)
                    event,saved=skills.field_contact(event,fielding[fielder]*fit,single_to_out,rng)
                    if pitch_account is not None:
                        record_fielding(pitch_account,fielder,saved)
                old_outs,old_bases=outs,bases
                start=outs*8+bases
                terminal='out' if event=='other' else event
                if fielding is None:
                    outs,bases,runs=world.advance(outs,bases,terminal,rng)
                else:
                    outs,bases,runs=skills.advance(world,outs,bases,terminal,speed.get(runner),rng)
                    runner=first_base_runner(event,outs,bases,hitter,runner,start % 8)
                if scorebook:
                    runners,scored=skills.advance_runners(runners,(hitter,pitcher),old_bases,terminal,outs-old_outs,bases,runs,outs==3)
                    runner=runners[0][0] if runners[0] else None
                    steal_chance=runners[0]==(hitter,pitcher) and event in ('single','walk','hbp')
                    if pitch_account is not None:add_stat(pitch_account,pitcher,'outs',outs-old_outs)
                if offense==1 and inning>=9 and event!='home_run':
                    runs=min(runs,max(0,scores[0]-scores[1]+1))
                if scorebook:
                    for scorer,responsible in scored[:runs]:
                        if hit_account is not None:add_stat(hit_account,scorer,'runs')
                        if pitch_account is not None:add_stat(pitch_account,responsible,'ra')
                    if hit_account is not None and runs and event not in ('other','strikeout'):
                        add_stat(hit_account,hitter,'rbi',runs)
                value=runs+expectancy[min(24,outs*8+bases)]-expectancy[start] if expectancy is not None else None
                if hit_account is not None:
                    if appearances is not None and hitter not in appearances[offense]:
                        add_stat(hit_account,hitter,'games')
                        appearances[offense].add(hitter)
                    record_pa(hit_account,hitter,event,value)
                    if scorebook:add_stat(hit_account,hitter,batter_positions[offense].get(hitter,'pa:지명타자'))
                if pitch_account is not None:
                    if appearances is not None and pitcher not in appearances[defense]:
                        add_stat(pitch_account,pitcher,'games')
                        appearances[defense].add(pitcher)
                    record_pa(pitch_account,pitcher,event,-value if value is not None else None)
                if decisions and scores[offense]<=scores[defense]<scores[offense]+runs:
                    decisions.took_lead(offense)
                if ledger is not None:before=(*scores,old_outs,old_bases)
                scores[offense]+=runs
                frame[offense]+=runs
                if ledger is not None:
                    moments.observe(ledger,inning,offense,event,hitter,pitcher,before,(*scores,outs,bases))
                if offense==1 and inning>=9 and scores[1]>scores[0]:
                    if scorebook and pitch_account is not None:record_defense(pitch_account,fielders,outs)
                    if decisions:decisions.rotations[defense][-1].outs+=outs-prior_outs
                    return decisions.finish(scores) if decisions else tuple(scores)
                if outs==3:break
            else:raise ValueError('한 이닝의 진행 한도에 도달했습니다. 이번 구간은 저장하지 않았습니다.')
            if scorebook and pitch_account is not None:record_defense(pitch_account,fielders,outs)
            if decisions:decisions.rotations[defense][-1].outs+=outs-prior_outs
        if inning>=9 and scores[0]!=scores[1]:break
    return decisions.finish(scores) if decisions else tuple(scores)


def first_base_runner(event,outs,bases,hitter,runner,previous_bases):
    if outs==3 or not bases&1:return None
    if event in ('single','walk','hbp'):return hitter
    return runner if event=='strikeout' and bases==previous_bases else None


def record_fielding(records,player,saved):
    stats=records.setdefault(player,{})
    stats['field_chances']=stats.get('field_chances',0)+1
    stats['field_net']=stats.get('field_net',0)+saved


def record_pa(records,player,event,value):
    stats=records.setdefault(player,{})
    stats['n']=stats.get('n',0)+1
    stats[event]=stats.get(event,0)+1
    if value is not None:stats['value']=stats.get('value',0.)+value


def add_stat(records,player,key,amount=1):
    stats=records.setdefault(player,{})
    stats[key]=stats.get(key,0)+amount


def record_defense(records,fielders,outs):
    for slot,player,_ in fielders:
        add_stat(records,player,'field_outs',outs)
        add_stat(records,player,f'field_outs:{slot}',outs)


def record(standings,away,home,a,h):
    for team,for_runs,against in ((away,a,h),(home,h,a)):
        line=standings[team]
        line['w' if for_runs>against else 'l' if for_runs<against else 'd']+=1
        line['rf']+=for_runs;line['ra']+=against


def win_rate(line):
    return Fraction(line['w'],line['w']+line['l']) if line['w']+line['l'] else Fraction(0)


def table(standings):
    result=[];last=None;rank=0
    for team,line in sorted(standings.items(),key=lambda item:(-win_rate(item[1]),TEAMS[item[0]])):
        rate=win_rate(line)
        if rate!=last:rank=len(result)+1
        last=rate
        result.append({'team':team,'name':TEAMS[team],'rank':rank,'pct':float(rate),
                       'games':line['w']+line['l']+line['d'],**line})
    return result


def source_signature():
    try:
        from baseball_lab.experiments.match.pitch_game.modern_world import ASSET_SHA256
    except ModuleNotFoundError as error:
        if error.name != 'numpy':
            raise
        raise ValueError('감독 모드에는 학습 의존성이 필요합니다. python -m pip install -e ".[learning]" 실행 후 다시 열어 주세요.') from error
    return [index()['players_sha256'],ASSET_SHA256]
