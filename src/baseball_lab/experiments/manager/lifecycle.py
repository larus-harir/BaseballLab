"""Eligibility and calendar rules for the 2026-based fictional KBO career."""
from calendar import monthrange
from datetime import date
from random import Random

from . import season, transactions

RULE_YEAR = 2026
FULL = 145
POSTING = 7
FA_REQUALIFY = 4
SERVICE_MONTHS = 18
SERVICE_LABELS = {'due':'미필','scheduled':'복무 예정','serving':'복무 중','done':'군필',
                  'exempt':'병역면제','sports':'체육요원','foreign':'해당 없음'}


def league(state):
    return state.get('dynasty', {}).get('lifecycle')


def current_year(state):
    return RULE_YEAR + state['dynasty']['number'] - 1


def game_date(state, day):
    base = transactions.calendar()[day-1]
    return base.replace(year=current_year(state))


def random_for(state, *parts):
    return Random(':'.join(map(str,(state['dynasty']['seed'], 'lifecycle', *parts))))


def add_months(day, months):
    total = day.year*12 + day.month - 1 + months
    year, index = divmod(total,12)
    month = index+1
    return date(year,month,min(day.day,monthrange(year,month)[1]))


def eligibility(bio, year):
    """KBO arts. 104, 162–166. Recognized full seasons and FA credits differ."""
    total, reset = bio['fa'], bio.get('fa_reset')
    need = FA_REQUALIFY if reset is not None else (7 if bio['education']=='college' else 8)
    credit = total-(reset or 0)
    domestic = bio['nation']=='대한민국'
    active = available(bio) and bio['owner'] is not None
    travel = bio['military']!='due' or year-bio['birth']<25
    qualified = domestic and credit>=need
    deferred = qualified and bio['contract_end']>year
    return {'fa':qualified and active and not deferred,'qualified':qualified,
            'deferred':deferred,'fa_credit':credit,'fa_need':need,'requalifying':reset is not None,
            'posting':domestic and active and travel and bio['posting']>=POSTING,
            'foreign_activity':travel and active,
            'posting_credit':bio['posting'],'posting_need':POSTING,
            'overseas_fa':qualified and active and travel and not deferred,
            'bonus_exempt':year-bio['birth']>=25 and bio.get('played_seasons',bio['posting'])>=6}


def close_service(bio, year, days, games, outs):
    """Modern full seasons use days. Article 163 also counts aggregates of short seasons."""
    previous = bio.get('fragment', [0,0,0])
    full = days>=FULL
    if full:
        bio['posting']+=1
        bio['fa']+=1
    elif days:
        combined = [previous[0]+days, previous[1]+games, previous[2]+outs]
        count=bio.get('fragment_count',0)+1
        if count>=2 and (combined[0]>=FULL or combined[1]>=96 or combined[2]>=288):
            bio['fa']+=1
            combined = [0,0,0]
            count=0
        bio['fragment']=combined
        bio['fragment_count']=count
    if games:
        bio['played_seasons']=bio.get('played_seasons',bio['opening_credit'])+1
    bio['service_records'].append({'year':year,'days':days,'games':games,'outs':outs,
                                   'fa':bio['fa'],'posting':bio['posting']})
    return full


def form(bio):
    """Game-only performance index using up to three observed seasons."""
    lines=[row for row in bio['history'][-3:] if row['n']>=85]
    if not lines:
        return 0
    weights=range(1,len(lines)+1)
    score=sum(row['quality']*weight for row,weight in zip(lines,weights))/sum(weights)
    trend=(lines[-1]['quality']-lines[0]['quality'])*.15
    return score+trend+min(.08,.03*sum(row['award'] for row in lines))


def market_interest(bio, year):
    age=year-bio['birth']
    strength=form(bio)+min(.06,max(0,bio.get('experience',0))*.000035)
    return strength + (.06 if bio['goal']=='overseas' else 0) - max(0,age-32)*.014


def create_player(state, key, team, primary, identity, *, debut=None, origin='개막 선수단', nation=None):
    year=current_year(state)
    age=identity['age']
    draw=random_for(state,'player',key)
    foreign = nation or ('미국' if debut is None and age>=25 and draw.randrange(14)==0 else '대한민국')
    if foreign!='대한민국':
        education='import'
        entry_age = min(age,draw.randint(24,30))
    elif age>=22 and draw.randrange(4)==0:
        education='college'
        entry_age=22
    elif age in (20,21) and draw.randrange(5)==0:
        education='early'
        entry_age=age
    else:
        education='school'
        entry_age=19
    began=debut if debut is not None else year-(age-entry_age)
    prior=year-began
    military='foreign' if foreign!='대한민국' else 'done' if age>=29 or (
        age>=23 and draw.random()<(.32 if age<26 else .70)) else 'due'
    prior_full = max(0,prior-(2 if military=='done' else 0)-draw.randrange(2)) if prior else 0
    # These opening credits describe the fictional person. No past game scores are generated.
    due_age=draw.randint(23,27)
    graduate=began+3 if education=='early' else None
    if graduate and military=='due':
        due_age=min(due_age,age+1)
    goal=draw.choice(('play','improve','overseas','loyal','win')) if age<29 else draw.choice(('loyal','win','play'))
    return {'name':identity['name'],'birth':year-age,'debut':began,'entry_age':age-(year-began),'education':education,
            'nation':foreign,'owner':team,'origin':team,'primary':primary,'status':'active',
            'military':military,'due_age':due_age,'starts':None,'ends':None,'graduate':graduate,
            'delays':0,'fa':prior_full,'posting':prior_full,'opening_credit':prior_full,'fragment':[0,0,0],
            'contract_end':year,'fa_reset':None,'post_year':None,'retention_used':False,
            'goal':goal,'bond':55,'history':[],'service_records':[],'notes':[{'year':began,'label':origin,'team':team}],
            'experience':0,'decline':0}


def available(bio):
    return bio['status']=='active' and bio['military'] not in ('scheduled','serving')


def can_defer(bio, year):
    """A retained documented re-enrollment window is the game's only deferral basis."""
    return (bio['nation']=='대한민국' and bio['military']=='due' and bio['education']=='early'
            and bio['graduate'] is not None and year+1<bio['graduate']
            and year+1-bio['birth']<=24 and bio['delays']==0)


def military_due(bio, year):
    return (available(bio) and bio['nation']=='대한민국' and bio['military']=='due' and
            (year-bio['birth']>=bio['due_age'] or bio.get('return_to_duty')==year))


def enroll(bio, year):
    if not military_due(bio,year):
        raise ValueError('입영 대상 선수를 확인하세요.')
    starts=date(year,11,15)
    bio.update(military='scheduled',starts=starts.isoformat(),ends=add_months(starts,SERVICE_MONTHS).isoformat())
    bio['notes'].append({'year':year,'label':'현역 입영','team':bio['owner']})


def service_status(bio, stamp):
    if bio['military'] not in ('serving','scheduled'):
        return False
    if stamp>=bio['ends']:
        bio['military']='done'
        bio['returned']=int(stamp[:4])
        bio['notes'].append({'year':int(stamp[:4]),'label':'군 복무 종료','team':bio['owner']})
        return True
    if stamp>=bio['starts']:
        bio['military']='serving'
    return False


def draftable(league_state,key):
    return key not in league_state['players']
