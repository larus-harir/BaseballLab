"""Run deterministic postseason, firing and ten-year career balance scenarios."""
from baseball_lab.experiments.manager.store import apply,dynasty,season,new_season,draft_slot,transactions
from baseball_lab.experiments.manager.season_events import pending

OPTIONS={'mentor':'field','record':'chase','slump':'patient','awakening':'push','position':'convert','injury':'rest','veteran':'rebuild',
         'rival':'discipline','training':'work','club':'invest','strain':'recover','usage':'audition','board':'play_youth','future':'lift'}


def quality(key):
    profile=season.league()[0][key]
    rates=profile['rates']
    value=rates['hit_other']+2*rates['home_run']+.55*rates['walk']
    return value if profile['role']=='batter' else -value


def run(team,seed,strategy):
    s=new_season(team,'MOCK_TEST_ONLY')
    s['seed']=seed
    dynasty.start(s)
    if strategy=='win_now':
        while slot:=draft_slot(s):
            key=max((key for key,_ in transactions.draft_choices(s,slot)),key=quality)
            apply(s,'draft',{'player':key})
    else:
        apply(s,'quick_draft',{})
    while True:
        d=s['dynasty']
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
                choice=OPTIONS[e['kind']] if strategy=='develop' else {
                    'strain':'limited','usage':'keep_role','board':'push_table'
                }.get(e['kind'],'skip')
                apply(s,'event_choice',{'day':s['day'],'choice':choice})
            apply(s,'advance',{})
        while not s['postseason']['champion']:
            apply(s,'playoff',{})
        print(team,seed,strategy,d['number'],d['history'][-1]['rank'],d['trust'],d['status'],d['streak'],
              [(e['day'],e['kind'],e.get('reward')) for e in s.get('season_events',[])],
              'retiring',len(d.get('offseason',{}).get('retiring',[])),flush=True)
        if d['status']!='active':
            return d['status'], d['number']
        off=d['offseason']
        if off['choices']:
            choice=max(off['choices'],key=lambda item:quality(item['key']) if strategy=='win_now' else
                       dynasty.TYPES[item['bio']['path']][2])
            kept=[key for key in d['bench'] if key not in off['retiring']]
            try:
                dynasty.draft(s,choice['key'],None)
            except ValueError:
                dynasty.draft(s,choice['key'],min(kept,key=quality))
        else:
            dynasty.draft(s,None,None)
        s=dynasty.successor(s,new_season(team,s['name']))


outcomes=[]
for team,seed,style in [('삼성',41,'win_now'),('KIA',6,'develop'),('KT',22,'develop'),('삼성',14,'develop'),
                       ('SSG',81,'win_now'),('LG',13,'win_now'),('롯데',68,'win_now')]:
    outcomes.append(run(team,seed,style))

assert {status for status,_ in outcomes}=={'dynasty','fired','limit'},outcomes
assert ('limit',10) in outcomes
print('Career outcomes:',outcomes)
