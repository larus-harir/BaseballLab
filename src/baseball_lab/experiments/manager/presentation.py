"""Fictional identities and scouting grades for the manager interface."""
from bisect import bisect_left, bisect_right
from functools import lru_cache
from random import Random

from . import season

SURNAMES = '김 이 박 최 정 강 조 윤 장 임 한 오 서 신 권 황 안 송 전 홍 유 문 양 손 백 노 진 주 남 고'.split()
GIVEN_NAMES = ('도윤 민준 서준 이준 시우 하준 지호 지후 예준 준우 유찬 하진 태오 지한 현우 '
               '재윤 재하 강우 연준 건우 준서 정후 서우 태윤 선우 도현 준혁 승우 현준 진우').split()
CLUB_GIVEN_NAMES = ('정훈 성호 재현 태훈 동욱 상현 민석 종훈 현수 규태 승현 진호 경수 성준 경민 '
                    '인수 성민 준호 종민 성우 명진 영준 동현 주현 태성 재훈 재성 상훈 기훈 남규 '
                    '병준 수현 대현 영환 경현 준형 성진 현진 병훈 준혁').split()


@lru_cache(maxsize=32)
def names(seed,classic=False):
    profiles=season.league()[0]
    current=sorted(key for key,p in profiles.items() if p['year']==season.YEAR)
    real_names={p['name'] for p in profiles.values() if classic or p['year']==season.YEAR}
    possibilities=[surname+given for surname in SURNAMES for given in (CLUB_GIVEN_NAMES if classic else GIVEN_NAMES)
                   if surname+given not in real_names]
    Random(f'{seed}:fictional-roster').shuffle(possibilities)
    if len(possibilities)<len(current):
        raise ValueError('가상 선수 이름 풀이 부족합니다.')
    return dict(zip(current,possibilities))


def trait_score(focus,profile,rates):
    event,direction,_=season.TRAINING[profile['role']][focus]
    if focus=='power':
        singles,doubles,triples=profile['hit_mix']
        extra=(doubles+triples)/(singles+doubles+triples)
        return rates['home_run']+rates['hit_other']*extra
    return direction*rates[event]


@lru_cache(maxsize=1)
def distributions():
    profiles,_,_,pools,_=season.league()
    return {role:{focus:sorted(trait_score(focus,profiles[key],profiles[key]['rates']) for key in pools[role])
                  for focus in choices} for role,choices in season.TRAINING.items()}


def grade(focus,profile,rates):
    values=distributions()[profile['role']][focus]
    score=trait_score(focus,profile,rates)
    # Midrank keeps tied abilities at the same grade.
    percentile=(bisect_left(values,score)+bisect_right(values,score))/(2*len(values))
    return grade_letter(percentile)


def grade_letter(percentile):
    if percentile is None:
        return '—'
    return next(letter for threshold,letter in ((.93,'S'),(.75,'A'),(.45,'B'),(.20,'C'),(0,'D'))
                if percentile>=threshold)


def scouting(profile,focus,fielding=None,running=None,*,growth=None,moves=()):
    current=season.adjusted(profile,focus)
    if growth:
        from .development import improve_batting
        current=improve_batting(current,growth)
    if moves:
        from .development import shift
        for move in moves:
            current=shift(current,*move)
    ratings=[];training=[]
    for key,(event,_,label) in season.TRAINING[profile['role']].items():
        rating=grade(key,profile,current)
        ratings.append({'id':key,'name':label,'grade':rating})
        preview=season.adjusted(profile,key)
        if preview[event]!=profile['rates'][event]:
            training.append({'id':key,'name':label,'before':grade(key,profile,profile['rates']),
                             'after':grade(key,profile,preview)})
    if fielding is not None:
        ratings.extend(({'id':'running','name':'주력','grade':grade_letter(running)},
                        {'id':'fielding','name':'수비력','grade':grade_letter(fielding)}))
    return ratings,training
