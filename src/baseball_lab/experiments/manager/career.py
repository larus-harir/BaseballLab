"""Read-only career rollup from completed manager saves."""
from . import records, season, talents, transactions

MEDALS = {
    'farm_graduate': ('1군에 자리 잡다','콜업한 육성 선수가 한 시즌 140타석 또는 상대 100타자에 도달합니다.','gold'),
    'export': ('세계로 가는 제자','육성한 선수가 포스팅 계약을 맺습니다.','rare'),
    'return': ('다시 그라운드로','복무에서 돌아온 선수가 150타석 또는 150타자를 상대합니다.','gold'),
    'fa_impact': ('새 구단의 주역','영입한 FA가 첫 시즌에 우승 또는 수상에 기여합니다.','gold'),
    'farewell': ('한 구단의 역사','세 시즌 이상 함께 출전한 선수가 은퇴합니다.','gold'),
    'repeat': ('정상을 지키다', '한국시리즈 2연패를 달성하세요.', 'gold'),
    'dynasty': ('왕조 건설', '10시즌 이내 한국시리즈 3연패를 달성하세요.', 'rare'),
    'renovation': ('재건의 결실', '8위 이하로 마친 다음 시즌들에서 우승하세요.', 'rare'),
    'franchise': ('프랜차이즈 스타', '같은 드래프트 입단 선수를 3시즌 동안 기용하고 개인 타이틀을 받으세요.', 'rare'),
    'champion': ('한국시리즈 우승', '한국시리즈에서 우승하세요.', 'gold'),
    'legend': ('전설적인 시즌', '우승과 우리 선수 MVP를 한 시즌에 달성하세요.', 'rare'),
    'starter': ('원석을 발견하다', '육성 선수를 승격하고 이후 12경기에 선발로 내보내세요.', 'silver'),
    'breakthrough': ('한계를 넘어서', '잠재력 상한에 닿은 선수의 한계 돌파에 성공하세요.', 'rare'),
    'mvp': ('스타 메이커', '직접 선발한 선수로 정규시즌 MVP를 받으세요.', 'gold'),
    'title': ('리그의 얼굴', '소속 선수가 정규시즌 개인 타이틀을 차지하도록 하세요.', 'silver'),
    'comeback': ('기적의 가을', '30경기 이후 8위 이하를 경험하고 포스트시즌에 진출하세요.', 'rare'),
    'trust': ('믿음의 야구', '부진 면담이나 베테랑 재기의 목표를 달성하세요.', 'silver'),
    'gift': ('숨겨진 재능', '육성 과정에서 숨은 재능을 발견하세요.', 'gold'),
    'position': ('새로운 자리', '새 수비 위치에서 8경기 선발을 채워 겸업을 익히세요.', 'silver'),
    'record': ('기록을 새기다', '8경기 기록 도전을 달성하세요.', 'silver'),
    'rival': ('연전의 주인', '라이벌과의 맞대결에서 2승을 거두세요.', 'gold'),
    'club': ('구단과의 약속', '구단 목표로 택한 승수 또는 유망주 타석을 채우세요.', 'silver'),
    'classic': ('그라운드의 전설', '영입한 클래식 선수를 정규시즌에 기용하세요.', 'gold'),
}


def medals(codes):
    return [{'id':code,'name':MEDALS[code][0],'guide':MEDALS[code][1],'tier':MEDALS[code][2]}
            for code in codes]


def snapshot(state, awards=None):
    team = state['team']
    champion = state['postseason']['champion']
    standings = season.table(state['standings'])
    rank = next(row['rank'] for row in standings if row['team']==team)
    low = max(state.get('lowest_rank',0), rank,
              *(item['rank'] for item in state.get('club_story',{}).get('checkpoints',())))
    if awards is None and state.get('league_stats'):
        awards = records.season_awards(records.league_rows(state),bool(state.get('scorebook')))
    mvp = awards and awards['mvp']
    own_mvp = mvp['name'] if mvp and mvp['mine'] and mvp['name'] in state['names'].values() else None
    win = champion==team
    prospect = state.get('academy')
    development = prospect and prospect.get('development')
    prizes, discoveries = [], []
    if win:
        prizes.append('champion')
    data=state.get('dynasty')
    if data:
        prizes.extend(item['code'] for item in data.get('lifecycle',{}).get('milestones',())
                      if item['year']==2026+data['number']-1)
        if data['status']=='dynasty':
            prizes.append('dynasty')
        if data['streak']>=2:
            prizes.append('repeat')
        if win and any(item['rank']>=8 for item in data['history']):
            prizes.append('renovation')
        awards_names={item['name'] for item in awards['titles'] if item['mine']} if awards else set()
        if any(bio['arrival']=='신인 지명' and bio['name'] in awards_names and
               sum(item['raw'].get('n',0)>=50 for item in bio['history'] if item['year']<data['number'])>=2 and
               state['stats'].get(key,{}).get('n',0)>=50 for key,bio in data['players'].items()):
            prizes.append('franchise')
    if own_mvp:
        prizes.append('mvp')
        if win:
            prizes.append('legend')
    if awards and any(item['mine'] for item in awards['titles']):
        prizes.append('title')
    if low>=8 and team in state['postseason']['seeds']:
        prizes.append('comeback')
    if prospect:
        player = prospect['player']
        name = transactions.identity(state,team,player)['name']
        after = prospect['promoted']
        if after is not None and sum(game['day']>after and game.get('academy_start',{}).get('player')==player
                                     for game in state['results'])>=12:
            prizes.append('starter')
        if any(event['kind']=='breakthrough' for event in prospect['events']):
            prizes.append('breakthrough')
        if development and development['revealed']:
            prizes.append('gift')
            discoveries.append({'player':name,'label':talents.GIFTS[development['gift']]})
        if development and development['path']=='genius':
            discoveries.append({'player':name,'label':'천재 유망주'})
    for event in state.get('season_events',()):
        reward = event.get('reward')
        if reward in ('rebound','veteran'):
            prizes.append('trust')
        elif reward=='future':
            prizes.append('breakthrough')
        elif reward in ('position','record','rival','club'):
            prizes.append(reward)
            if reward=='position':
                discoveries.append({'player':transactions.identity(state,team,event['player'])['name'],
                                    'label':event['position']+' 전향'})
    for key in state['stats']:
        if state['stats'][key].get('n',0) and (identity:=transactions.identity(state,team,key))['classic_year']:
            prizes.append('classic')
            discoveries.append({'player':identity['name'],'label':'클래식 선수'})
    mine = state['standings'][team]
    return {'id':state['id'],'name':state['name'],'team':team,'rank':rank,'low':low,
            **({'run':data['id'],'number':data['number'],'streak':data['streak'],'ending':data['status']} if data else {}),
            'w':mine['w'],'l':mine['l'],'d':mine['d'],'champion':win,'mvp':own_mvp,
            'achievements':list(dict.fromkeys(prizes)),'discoveries':discoveries}


def book(seasons):
    by_date = sorted(seasons,key=lambda row:(row['finished'],row['id']))
    earned = {}
    for row in by_date:
        for code in row['achievements']:
            earned.setdefault(code,row['id'])
    achievements = medals(earned)
    for item in achievements:
        item['season'] = earned[item['id']]
        if item['id']=='champion':
            item['name']='왕조의 시작'
    suggest=('starter','gift','comeback','mvp','legend','position','rival','club','trust','breakthrough','record','champion')
    return {'seasons':list(reversed(by_date)), 'achievements':achievements,
            'next_goals':medals([code for code in suggest if code not in earned][:3])}
