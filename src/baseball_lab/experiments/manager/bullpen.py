"""Inning-break bullpen decisions for both clubs, with recent game workloads."""


def workload(history, key, day):
    recent=history.get(key, ())
    return sum(faced * (4-(day-date))/3 for date,faced in recent if 0<day-date<=3)


def record(history, key, day, faced):
    row=history.setdefault(key, [])
    if row and row[-1][0]==day:
        row[-1][1]=faced
    else:
        row[:]=[entry for entry in row if day-entry[0]<=3]
        row.append([day,faced])


def select(order, rotation_day, inning, lead, profiles, current, used, outings, history, day):
    starter=order[(rotation_day-1)%5]
    if inning==1:
        return starter
    # Inning boundaries are the decision points. Pitchers who have left cannot re-enter.
    if current==starter:
        recorded_innings=profiles[starter]['ip_per_game']/3
        starter_target=min(7,max(5,round(5.5+(recorded_innings-3)*.45)))
        faced=outings.get(starter,0)
        if inning<=starter_target and faced<29 and not (inning>=5 and lead<=-4 and faced>=23):
            return starter
    two_middle=order[5:7]
    closer=order[7]
    fresh=[key for key in (*two_middle,closer) if key not in used or key==current]
    if not fresh:
        return current
    close=abs(lead)<=3
    save=(inning>=9 and 0<=lead<=3) or (inning>=8 and 0<lead<=3 and current!=starter
                                        and all(key in used for key in two_middle))
    if save and closer in fresh and (workload(history,closer,day)<20 or len(fresh)==1):
        return closer
    middle=[key for key in fresh if key!=closer]
    if not middle:
        return closer
    if current==closer and outings.get(closer,0)<=10:
        return closer
    if current in middle:
        # One middle reliever can bridge several innings. A fresh second arm matters
        # chiefly when the innings are long or the game is still within reach.
        recent=workload(history,current,day)
        limit=(14 if close else 17)-(2 if recent>=18 else 0)
        if outings.get(current,0)<limit or len(middle)==1:
            return current
        middle.remove(current)

    def preference(key):
        rates=profiles[key]['rates']
        prevention=1-rates['hit_other']-2*rates['home_run']-.55*rates['walk']
        fresh_penalty=(workload(history,key,day)+outings.get(key,0)*1.5)*.004
        return prevention*(1 if close else .35)-fresh_penalty

    return max(middle,key=preference)
