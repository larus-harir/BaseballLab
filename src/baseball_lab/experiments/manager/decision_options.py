"""Presentation of the choices the manager can actually submit."""
from . import dynasty_events, opportunities, season

STANDARD_TIMES={'support':15,'field':30,'chase':8,'patient':12,'power':12}


def duration(choice, extended=False):
    if choice in dynasty_events.TIMES:
        return dynasty_events.duration(choice,extended)
    if choice in opportunities.TIMES:
        return opportunities.TIMES[choice]
    return STANDARD_TIMES[choice]


def options(event, *, extended=False):
    kind=event['kind']
    goal=event.get('goal',0)
    pitcher=event.get('slot') in season.EXTENDED_SLOTS[9:]
    unit='타자 상대' if pitcher else '타석'
    partner=event.get('partner_name','동료 선수')
    reserve=event.get('reserve_name','백업')
    support=('support',[f'{partner} 컨택 향상'],[],[])
    keep=('keep_role',['현재 출전 계획 유지'],[],[])
    metric='홈런' if event.get('metric')=='hr' else '안타'
    position=event.get('position','')
    growth='장타' if event.get('skill')=='power' else '컨택'
    goal_avg=f"{event.get('goal',0):.3f}".lstrip('0')
    choose={
        'strain': [('recover',[f'{reserve} 대체 기용','부상 선수 휴식'],[],[]),
                   ('limited',['현재 선수 계속 기용'],[],['제구 저하' if pitcher else '컨택 저하'])],
        'usage': [('audition',['백업 우선 기용'],[f'{48 if pitcher else 36}{unit} 달성 시 성장'],['기존 주전 출전 감소']),keep],
        'future': [('lift',['선수 우선 기용'],[f'{goal}{unit} 달성 시 잠재력 돌파 도전'],['실패 시 성장 한계 유지']),keep],
        'board': [('push_table',['현재 라인업 유지'],[f'{goal}승 달성 시 구단 신뢰 +5'],[]),
                  ('play_youth',['젊은 선수 우선 기용'],[f'{62 if pitcher else 52}{unit} 달성 시 구단 신뢰 +5'],['주전 출전 감소'])],
        'mentor': [('field',['현재 출전 계획 유지'],[f'{goal}타석 달성 시 시즌 끝까지 {growth} 향상'],[]),support],
        'record': [('chase',[f'{metric}에 집중'],[f'{goal}{metric} 달성 시 기록 도전 성공'],[]),support],
        'slump': [('patient',['볼넷 기회 증가'],['반등 기준 20타석·타율 .250'],['안타 기회 감소']),
                  ('power',['홈런 기회 증가'],['반등 기준 20타석·타율 .250'],['볼넷 기회 감소'])],
        'awakening': [('push',['지금 출전 계획 유지'],
                       [f'{goal}타석·6안타 달성 시 한계 돌파 도전'],['실패 시 능력 상한 유지']),support],
        'position': [('convert',[f'출전 시 {position} 배치'],
                      [f'{position} {goal}경기 선발 시 겸업 획득'],['낯선 수비 위치']) ,support],
        'veteran': [('rebuild',['컨택 향상'],
                     [f'35타석·타율 {goal_avg} 달성 시 시즌 끝까지 컨택 향상'],[]),support],
        'injury': [('rest',[f'{reserve} 임시 선발','부상 선수 휴식'],[],[]),
                   ('managed',['현재 선수 계속 기용'],[],['컨택 저하'])],
        'rival': [('attack',['맞대결 홈런 기회 증가'],[f'맞대결 {goal}승 도전'],['볼넷 기회 감소']),
                  ('discipline',['맞대결 볼넷 기회 증가'],[f'맞대결 {goal}승 도전'],['홈런 기회 감소'])],
        'training': [('work',['선구안 향상','출전 시 성장 빨라짐'],
                       [f'{goal}타석 달성 시 훈련 수료'],[]),support],
        'club': [('contend',[f'{partner} 컨택 향상'],
                   [f'{event.get("win_goal",0)}승 달성 시 구단 목표 성공'],[]),
                 ('invest',['감독이 출전 계획 결정'],[f'{goal}타석 달성 시 구단 목표 성공'],[])],
        'farm_outlook': [('refine',[f'{event.get("skill_name","")} 향상'],[],[]),
                         ('reshape',['특별 훈련'],
                          [f'성공률 {event.get("odds",0)*20}% · 성장 한계 돌파와 추가 향상'],
                          ['기간 중 일반 훈련·콜업 중단','실패 시 추가 성장 없음'])],
    }[kind]
    return [{'id':key,'games':min(duration(key,extended),season.GAMES-event['day']),
             'now':now,'goal':reward,'risk':risk} for key,now,reward,risk in choose]
