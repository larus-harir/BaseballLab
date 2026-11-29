"""One playing-time development opportunity per manager season."""

MIN_APPEARANCES = 90
CONTACT_BONUS = 0.008


def eligible(state, profile):
    club=state.get('club_story')
    return (club is not None and 0<state['day']<=90 and not club.get('trial') and profile['role']=='batter'
            and 'position' not in profile)


def start_trial(state, key, incoming, end):
    state['club_story']['trial']={'id':f'{state["day"]}:{key}','player':key,'name':incoming,
        'from':state['day']+1,'to':end,'initial_pa':state['stats'].get(key,{}).get('n',0),
        'target':min(MIN_APPEARANCES,3*(end-state['day'])),'status':'active'}


def finish_trial(state):
    trial=state.get('club_story',{}).get('trial')
    if not trial or trial['status']!='active' or state['day']<trial['to']:
        return None
    appearances=state['stats'].get(trial['player'],{}).get('n',0)-trial['initial_pa']
    trial['pa']=appearances
    trial['status']='earned' if appearances>=trial['target'] else 'missed'
    return trial.copy()


def improved_hitters(state):
    trial=state.get('club_story',{}).get('trial')
    return frozenset((trial['player'],)) if trial and trial['status']=='earned' else frozenset()


def improve_contact(rates):
    amount=min(CONTACT_BONUS,rates['other']/4)
    return {**rates,'other':rates['other']-amount,'hit_other':rates['hit_other']+amount}
