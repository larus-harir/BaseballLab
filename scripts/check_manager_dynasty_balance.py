"""Run deterministic postseason, firing and ten-year career balance scenarios."""
import argparse

from baseball_lab.experiments.manager import league_career, lifecycle
from baseball_lab.experiments.manager.store import apply,dynasty,season,new_season,draft_slot,transactions
from baseball_lab.experiments.manager.season_events import pending

OPTIONS={'mentor':'field','record':'chase','slump':'patient','awakening':'push','position':'convert','injury':'rest','veteran':'rebuild',
         'rival':'discipline','training':'work','club':'invest','strain':'recover','usage':'audition','board':'play_youth','future':'lift',
         'farm_outlook':'reshape'}


def quality(key):
    profile=season.league()[0][key]
    rates=profile['rates']
    value=rates['hit_other']+2*rates['home_run']+.55*rates['walk']
    return value if profile['role']=='batter' else -value


def offseason(state,strategy):
    world=lifecycle.league(state)
    winter=world['winter']
    while winter['pending']:
        event=winter['pending'][0]
        choice={'military':'support','posting':'approve','fa':'retain' if strategy in ('win_now','balanced') else 'market',
                'farewell':'respect'}[event['kind']]
        league_career.choose(state,event['player'],choice)
    releases=league_career.view(state)['winter']['releases']
    if winter['market'] and releases and strategy!='rebuild':
        league_career.sign_fa(state,winter['market'][0],releases[0]['id'],'role')
    return {item['id'] for item in league_career.view(state)['winter']['releases']}


def develop_farm(state,strategy):
    d=state['dynasty']
    youth=d['farm']['players'][:]
    trained=sorted(youth,key=lambda key:d['players'][key].get('farm_experience',0),reverse=True)
    slots=2 if strategy in ('develop','rebuild') else 1 if strategy=='balanced' else 0
    for key in trained[:slots]:
        bio=d['players'][key]
        if bio.get('farm_experience',0)>=100:
            reserves=[player for player in d['bench'] if season.league()[0][player]['role']==season.league()[0][key]['role']]
            if reserves:
                outgoing=min(reserves,key=quality)
                apply(state,'farm_callup',{'player':key,'demote':outgoing})
                role=max(dynasty.destinations(state,key),key=lambda slot:quality(key)-quality(state['roster'][slot]))
                apply(state,'bench_plan',{'player':key,'slot':role,'mode':'starter'})
                continue
        role=season.league()[0][key]['role']
        apply(state,'farm_plan',{'player':key,'skill':'power' if role=='batter' else 'control'})


def run(team,seed,strategy,*,life=False,farm=False):
    s=new_season(team,'MOCK_TEST_ONLY')
    s['seed']=seed
    dynasty.start(s)
    if life:league_career.enable(s)
    if farm:dynasty.enable_farm(s)
    if strategy=='win_now' or farm and team!='KT':
        while slot:=draft_slot(s):
            key=max((key for key,_ in transactions.draft_choices(s,slot)),key=quality)
            apply(s,'draft',{'player':key})
    else:
        apply(s,'quick_draft',{})
    while True:
        d=s['dynasty']
        opening=set(s['roster'].values())
        if farm:
            develop_farm(s,strategy)
            assert len(opening)==17 and not set(d['farm']['players']).intersection((*s['roster'].values(),*d['bench']))
        if life:
            league_career.validate_lineups(s,s['roster'])
        for key in d['bench'][:]:
            if strategy=='develop' and len(d['coaching'])<2 and d['players'][key]['age']<=25:
                apply(s,'coach',{'player':key})
                if len(d['plans'])<2 and dynasty.destinations(s,key)[0] not in {item['slot'] for item in d['plans'].values()}:
                    apply(s,'bench_plan',{'player':key,'slot':dynasty.destinations(s,key)[0],'mode':'daily'})
            if strategy=='win_now':
                slot=max(dynasty.destinations(s,key),key=lambda slot:quality(key)-quality(s['roster'][slot]))
                if quality(key)>quality(s['roster'][slot]):
                    apply(s,'bench_plan',{'player':key,'slot':slot,'mode':'starter'})
        while s['day']<144:
            if e:=pending(s):
                choice=OPTIONS[e['kind']] if strategy in ('develop','rebuild') else {
                    'strain':'limited','usage':'keep_role','board':'push_table','farm_outlook':'refine'
                }.get(e['kind'],'skip')
                apply(s,'event_choice',{'day':s['day'],'choice':choice})
            apply(s,'advance',{})
        while not s['postseason']['champion']:
            apply(s,'playoff',{})
        print(team,seed,strategy,d['number'],d['history'][-1]['rank'],d['trust'],d['status'],d['streak'],
              [(e['day'],e['kind'],e.get('reward')) for e in s.get('season_events',[])],
              'retiring',len(d.get('offseason',{}).get('retiring',[])),flush=True)
        if life:
            year=lifecycle.current_year(s)
            for bio in lifecycle.league(s)['players'].values():
                if bio['starts'] and bio['starts']<f'{year}-03-28' and bio['ends']>f'{year}-09-30':
                    assert not any(row['year']==year and (row['days'] or row['games']) for row in bio['service_records'])
        if farm:
            rookies=[bio for bio in d['players'].values() if bio.get('farm_scout')]
            arms=[s['roster'][slot] for slot in ('중간계투',season.RELIEF_2)]
            print('farm-summary',team,seed,strategy,d['number'],s['standings'][team]['w'],
                  sum(bool(bio.get('farm_called')) for bio in rookies),
                  sum(bool(bio.get('farm_established')) for bio in rookies),
                  round(sum(sum(bio.get('farm_gains',{}).values()) for bio in rookies),4),
                  [s['stats'].get(key,{}).get('games',0) for key in arms],flush=True)
        if d['status']!='active':
            return d['status'], d['number']
        off=d['offseason']
        releases=offseason(s,strategy) if life else set(d['bench'])
        if off['choices']:
            choice=max(off['choices'],key=lambda item:quality(item['key']) if strategy=='win_now' else
                       dynasty.TYPES[item['bio']['path']][2])
            kept=[key for key in d['bench'] if key not in off['retiring'] and key in releases]
            if farm:
                available=dynasty.farm_draft_pool(s)
                release=min(available,key=lambda key:d['players'][key]['experience']) if len(available)>=dynasty.FARM_LIMIT else None
                dynasty.draft(s,choice['key'],release)
            else:
                try:
                    dynasty.draft(s,choice['key'],None)
                except ValueError:
                    dynasty.draft(s,choice['key'],min(kept,key=quality))
        else:
            dynasty.draft(s,None,None)
        s=dynasty.successor(s,new_season(team,s['name']))
        assert len(s['dynasty']['bench'])==5
        if farm:
            players=lifecycle.league(s)['players']
            lost=[identity for identity in opening if players[identity]['owner']!=team or not lifecycle.available(players[identity])]
            print('departures',team,seed,strategy,d['number'],len(lost),flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--lifecycle',action='store_true')
    parser.add_argument('--farm',action='store_true')
    args=parser.parse_args()
    cases=[('삼성',41,'win_now'),('KIA',6,'develop'),('KT',22,'develop'),('LG',13,'win_now')]
    cases+= [('SSG',81,'win_now'),('롯데',68,'win_now')] if args.lifecycle else [
        ('삼성',14,'develop'),('SSG',81,'win_now'),('롯데',68,'win_now')]
    if args.farm:
        cases=[(team,seed,mode) for team,seed in [('삼성',41),('LG',13)]
               for mode in ('win_now','develop','balanced','rebuild')]
        cases.extend([('KT',22,'balanced'),('KT',22,'rebuild')])
    outcomes=[run(*case,life=args.lifecycle or args.farm,farm=args.farm) for case in cases]
    print('Career outcomes:',outcomes)
    assert ('limit',10) in outcomes
    if not args.lifecycle and not args.farm:
        assert {status for status,_ in outcomes}=={'dynasty','fired','limit'},outcomes


if __name__=='__main__':
    main()
