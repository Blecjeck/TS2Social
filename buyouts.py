# A buyout note finances only the equity paid to the seller.
def buyout_notes(h):
    for row in unit_records():
        for note in row.get('buyouts',()):
            for sid,w in note['borrowers'].items():
                p=estate_person(int(sid))
                if p and p.household is h:yield note,sid,w

def buyout_weekly(h):
    return sum((n['weekly']*w+sum(n['borrowers'].values())-1)//sum(n['borrowers'].values())
               for n,sid,w in buyout_notes(h))

def buyout_late(h,now):
    return any(n['owed'].get(sid,0) or portfolio_due(n,now)>sum(n['owed'].values())
               for n,sid,w in buyout_notes(h))

def buyout_terms(sid,cash,available,now):
    state=book.family.get('ep15',{})
    if state.get('noBuyouts') or state.get('noFinance') or book.family.get('mortgage',{}).get('paused'):return
    down=(cash+3)//4
    principal=cash-down
    total=principal+(principal+9)//10
    weekly=(total+15)//16
    if weekly<=0 or available<down+2*weekly:return
    return dict(borrowers={sid:1},owed={},total=total,paid=0,weekly=weekly,down=down,
                start=now,last=now,next=now+7*DAY,turn=0)

def buyout_step(state,key,row,note,now,active):
    gap=max(0,now-note['last'])
    note['last']=now
    people={sid:estate_person(int(sid)) for sid in note['borrowers']}
    if (not active or gap>DAY or row.get('layoutBlocked') or
            any(not estate_live(p) or not grown(p) or not story_allow(None,p) for p in people.values())):
        note['start']+=gap
        note['next']+=gap
        return
    if now<note['next']:return
    note['next']=now+DAY
    owed=note['owed']
    new=portfolio_due(note,now)-sum(owed.values())
    if new>0:
        for sid,v in share_split(new,note['borrowers'],note['turn']).items():
            owed[sid]=owed.get(sid,0)+v
        note['turn']+=1
    for sid,p in people.items():
        if not owed.get(sid):continue
        before=note['paid']
        try:mortgage_payment(p.household,note,owed[sid])
        finally:
            taken=note['paid']-before
            owed[sid]-=taken
            if taken:landlord_log(state,now,int(key),'выкуп доли | {} −{} §'.format(display_name(p),taken))
    if note['paid']>=note['total']:
        row['buyouts'].remove(note)
        landlord_log(state,now,int(key),'ипотека на выкуп доли погашена')
    elif not any(owed.values()):
        note['next']=note['start']+(note['paid']//note['weekly']+1)*7*DAY

def process_buyouts(now):
    if book.session is not services.sim_info_manager() or book.status not in ('new','loaded','saved'):return
    state=book.family.get('ep15',{})
    active=rehousing_enabled() and not book.family.get('mortgage',{}).get('paused')
    for key,row in state.get('buildings',{}).items():
        for note in list(row.get('buyouts',())):
            book.family['stamp']=now
            guard_effect(buyout_step,state,key,row,note,now,active)

def inherit_buyouts(row,dead,ids):
    for note in row.get('buyouts',()):
        weights=note['borrowers']
        if dead not in weights:continue
        previous=weights.pop(dead)
        for sid in weights:weights[sid]*=len(ids)
        owed=note['owed']
        for sid,part in share_split(owed.pop(dead,0),{i:1 for i in ids}).items():
            weights[sid]=weights.get(sid,0)+previous
            owed[sid]=owed.get(sid,0)+part

def stake_fraction(row,sid,gross,debt,divisor):
    late=row.get('shareDue',{}).get(sid,0)
    # Leave indivisible remainders with the seller.
    return gross//divisor,(debt-late)//divisor+late//divisor,late//divisor

def merge_stake(weights,sid,bid,divisor):
    import math
    merged={k:w*divisor for k,w in weights.items()}
    merged[sid]-=weights[sid]
    if not merged[sid]:del merged[sid]
    merged[bid]=merged.get(bid,0)+weights[sid]
    factor=0
    for w in merged.values():factor=math.gcd(factor,w)
    return {k:w//factor for k,w in merged.items()}
