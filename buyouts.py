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

def buyout_step(state,key,row,note,now,active,population):
    gap=max(0,now-note['last'])
    note['last']=now
    people={sid:estate_person(int(sid)) for sid in note['borrowers']}
    if (not active or gap>DAY or row.get('layoutBlocked') or
            any(not estate_live(p) or not grown(p) or not story_allow(None,p) for p in people.values())):
        note['start']+=gap
        note['next']+=gap
        if 'listed' in note:note['listed']+=gap
        return
    if now>=note.get('review',note['start']+DAY):
        note['review']=now+DAY
        if buyout_early(state,key,row,note,people,now):return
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
    else:
        oldest=buyout_oldest(note)
        if now-oldest<21*DAY:
            note.pop('saleStatus',None)
            note.pop('listed',None)
            note.pop('auction',None)
        elif note.get('pledge'):buyout_foreclose(state,key,row,note,now,population)
        if not any(owed.values()):note['next']=oldest

def process_buyouts(now,population):
    if book.session is not services.sim_info_manager() or book.status not in ('new','loaded','saved'):return
    state=book.family.get('ep15',{})
    active=rehousing_enabled() and not book.family.get('mortgage',{}).get('paused')
    for key,row in state.get('buildings',{}).items():
        for note in list(row.get('buyouts',())):
            book.family['stamp']=now
            guard_effect(buyout_step,state,key,row,note,now,active,population)

def inherit_buyouts(row,dead,ids):
    for note in list(row.get('buyouts',())):
        weights=note['borrowers']
        if dead not in weights:continue
        if note.get('pledge') and len(weights)==1:
            split_pledge(row,note,ids)
            continue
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

def buyout_schedule(note):
    return note.get('schedule') or [min(note['weekly'],note['total']-i)
                                   for i in range(0,note['total'],note['weekly'])]

def buyout_oldest(note):
    paid=note['paid']
    for i,amount in enumerate(buyout_schedule(note),1):
        if amount>paid:return note['start']+i*7*DAY
        paid-=amount
    return note['start']+16*7*DAY

def split_pledge(row,note,ids):
    # Preserve each original due date and split only this borrower's collateral.
    equal={sid:1 for sid in ids}
    pieces={sid:[] for sid in ids}
    paid={sid:0 for sid in ids}
    remaining=note['paid']
    for i,amount in enumerate(buyout_schedule(note)):
        instalments=share_split(amount,equal,i)
        credits=share_split(min(remaining,amount),equal,i)
        remaining=max(0,remaining-amount)
        for sid in ids:
            pieces[sid].append(instalments[sid])
            paid[sid]+=credits[sid]
    num,den=note['pledge']
    children=[]
    for sid,schedule in pieces.items():
        total=sum(schedule)
        if total<=paid[sid]:continue
        child=dict(note,borrowers={sid:1},pledge=[num,den*len(ids)],schedule=schedule,
                   total=total,paid=paid[sid],weekly=max(schedule),owed={},turn=0)
        child['owed'][sid]=portfolio_due(child,child['last'])
        child['next']=min(child['next'],buyout_oldest(child))
        for field in ('auction','listed','saleStatus'):child.pop(field,None)
        children.append(child)
    row['buyouts'].remove(note)
    row['buyouts'].extend(children)

def buyout_early(state,key,row,note,people,now):
    if state.get('noBuyoutEarly') or book.family.get('resale',{}).get('noEarly'):return False
    balance=note['total']-note['paid']
    if balance<=0 or portfolio_due(note,now)>=balance:return False
    future=balance-sum(note['owed'].values())
    if future<0:return False
    by_home={}
    for sid,part in share_split(future,note['borrowers']).items():
        h=people[sid].household
        by_home[h.id]=(h,by_home.get(h.id,(None,0))[1]+part+note['owed'].get(sid,0))
    for h,amount in by_home.values():
        if not search_ready(h,True):return False
        primary=book.family.get('mortgage',{}).get('loans',{}).get(str(h.id))
        if primary and portfolio_due(primary,now):return False
        weekly=primary['weekly'] if primary else 0
        weekly+=sum(share_weekly(r,h) for r in unit_records() if r.get('finance'))
        weekly+=buyout_weekly(h)
        if h.funds.money<amount+5000+2*weekly:return False
    before=[(h,h.funds.money,amount) for h,amount in by_home.values()]
    try:
        for h,cash,amount in before:market_balance(h,cash-amount)
    except Exception:
        for h,cash,_ in before:
            try:market_balance(h,cash)
            except Exception as exc:
                state['failure']='не удалось вернуть платёж за долю #{}'.format(key)
                error(exc)
        raise
    row['buyouts'].remove(note)
    msg='досрочный выкуп | {} | {} §'.format(', '.join(display_name(p) for p in people.values()),balance)
    landlord_log(state,now,int(key),msg)
    log=state.setdefault('stakeLog',[])
    log.append([now//DAY+1,int(key),msg])
    del log[:-32]
    return True

def pledge_weights(weights,sid,bid,num,den):
    import math
    result={s:w*den for s,w in weights.items()}
    moved=num*sum(weights.values())
    if moved<=0 or moved>result.get(sid,0):return
    result[sid]-=moved
    if not result[sid]:del result[sid]
    result[bid]=result.get(bid,0)+moved
    factor=0
    for w in result.values():factor=math.gcd(factor,w)
    return {s:w//factor for s,w in result.items()}

def buyout_foreclose(state,key,row,note,now,population):
    resale=book.family.get('resale',{})
    if (state.get('noBuyoutLoss') or book.family.get('mortgage',{}).get('noLoss')
            or state.get('noStakes') or state.get('noSales') or resale.get('paused')
            or resale.get('noOwners') or resale.get('failure')):return
    if len(note['borrowers'])!=1 or any(row.get('rentPending',{}).values()):return
    sid=next(iter(note['borrowers']))
    homes=share_homes(row)
    if sid not in homes or not block_party(homes[sid]):return
    registered=services.household_manager().get(row['owner'])
    if not block_party(registered):return
    group=next((g for u,g in rental_groups() if u==row['units']),None)
    if not group:return
    snapshot=block_snapshot(row,registered,inherit=True)
    if not snapshot or any(m.paid_rent_awaiting_transfer for _,m,_,_,_ in snapshot[1]):return
    values=[furnished_price(z) for z in group]
    if any(v<0 or (z in row['units'] and not v) for z,v in zip(group,values)):return
    finance=row.get('finance')
    if finance and portfolio_due(finance,now)!=sum(row.get('shareDue',{}).values()):return
    weights=row['shares']
    num,den=note['pledge']
    moved=num*sum(weights.values())
    whole=den*weights[sid]
    if not 0<moved<=whole:return
    prices=stake_prices(row,sum(values))
    if not prices:return
    gross,liability=prices[sid]
    arrears=row.get('shareDue',{}).get(sid,0)
    late=arrears*moved//whole
    debt=(liability-arrears)*moved//whole+late
    value=gross*moved//whole-debt
    priority=set(weights)|set(note.get('priority',()))|set(row.get('heirs',()))
    excluded={t.id for _,_,t,_,_ in snapshot[1] if t}
    excluded.add(homes[sid].id)
    if book.family.get('auctions',{}).get('paused'):return
    public=now-note.setdefault('listed',now)>=7*DAY
    note['saleStatus']='открытая продажа' if public else 'приоритет наследников'
    def candidates():
        for p in population:
            if not estate_live(p) or not grown(p) or pack_reserved(p):continue
            family=str(p.sim_id) in priority
            if not family and not public:continue
            h=p.household
            if not h or h.id in excluded or not block_party(h) or not story_allow(None,p):continue
            if not family and not mortgage_title(h,h.home_zone_id):continue
            yield p
    def terms(p,cash):
        h=p.household
        bid=str(p.sim_id)
        merged=pledge_weights(weights,sid,bid,num,den)
        if not merged:return
        available=stake_budget(h,row,merged,late,now)
        credit=None
        if available<cash:
            credit=buyout_terms(bid,cash,available,now)
            if not credit:return
        return (),bid,h,merged,credit,1,late
    win=auction_round(note,now,int(key),'доля {}/{}'.format(num,den),value,candidates(),terms)
    if not win:return
    price,p,best=win
    if stake_close(state,key,row,sid,homes,best,price+debt,debt,snapshot,now,foreclosure=note):
        auction_sold(now,int(key),p,price,best[4])
