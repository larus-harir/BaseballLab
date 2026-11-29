"""One playing-time development opportunity per manager season."""

MIN_APPEARANCES = 90
BONUSES = {'contact':('hit_other',0.008), 'power':('home_run',0.004)}


def eligible(state, profile):
    club=state.get('club_story')
    return (club is not None and 0<state['day']<=90 and not club.get('trial') and profile['role']=='batter'
            and 'position' not in profile)


def start_trial(state, key, incoming, end, skill):
    state['club_story']['trial']={'id':f'{state["day"]}:{key}','player':key,'name':incoming,
        'from':state['day']+1,'to':end,'initial_pa':state['stats'].get(key,{}).get('n',0),
        'target':min(MIN_APPEARANCES,3*(end-state['day'])),'status':'active','skill':skill}


def trial_progress(state):
    trial=state.get('club_story',{}).get('trial')
    if not trial or trial['status']!='active':
        return None
    appearances=state['stats'].get(trial['player'],{}).get('n',0)-trial['initial_pa']
    order=next((i for i,slot in enumerate(state['batting'],1) if state['roster'].get(slot)==trial['player']),None)
    return {**trial,'pa':appearances,'order':order}


def finish_trial(state):
    summary=trial_progress(state)
    if summary is None or state['day']<summary['to']:
        return None
    trial=state['club_story']['trial']
    appearances=summary['pa']
    trial['pa']=appearances
    trial['status']='earned' if appearances>=trial['target'] else 'missed'
    return trial.copy()


def improved_hitters(state):
    trial=state.get('club_story',{}).get('trial')
    return {trial['player']:trial.get('skill','contact')} if trial and trial['status']=='earned' else {}


def improve_batting(rates, skill):
    event,cap=BONUSES[skill] if isinstance(skill,str) else skill
    return shift(rates, 'other', event, cap)


def shift(rates, source, destination, cap):
    amount = min(cap, rates[source] / 4)
    return {**rates, source: rates[source] - amount, destination: rates[destination] + amount}
