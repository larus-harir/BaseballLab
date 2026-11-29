"""Select a short replay from recorded game transitions without affecting play."""


def observe(ledger, inning, side, event, batter, pitcher, before, after):
    ledger.append(dict(inning=inning,side=side,event=event,batter=batter,pitcher=pitcher,
                       before=list(before),after=list(after)))


def highlights(ledger, limit=8):
    selected={}
    first_run=True
    for i,play in enumerate(ledger):
        before,after=play['before'],play['after']
        side=play['side'];other=1-side
        if after[side]>before[side]:
            if side==1 and play['inning']>=9 and after[1]>after[0]:
                selected[i]=(6,'끝내기')
            elif first_run:
                selected[i]=(5,'선취점')
            elif after[side]>after[other] and before[side]<=before[other]:
                selected[i]=(4,'역전' if before[side]<before[other] else '균형을 깬 득점')
            elif after[0]==after[1]:
                selected[i]=(4,'동점')
            else:
                selected[i]=(2,'득점')
            first_run=False
        elif before[3]&6 and after[2]==3:
            selected[i]=(3,'득점권 위기 탈출')
        elif after[3]&6 and not before[3]&6 and after[2]<3:
            selected[i]=(1,'득점권 진입')
    if ledger:
        last=len(ledger)-1
        if selected.get(last,(0,''))[0]<6:selected[last]=(6,'경기 종료')
    ranked=sorted(selected,key=lambda i:(-selected[i][0],i))[:limit]
    return [{**ledger[i],'order':i+1,'label':selected[i][1]} for i in sorted(ranked)]
