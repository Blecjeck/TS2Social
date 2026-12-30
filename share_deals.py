# Price the unpaid instalments separately from future pro-rata principal and fees.
def stake_prices(row,value):
    weights=row['shares']
    arrears=row.get('shareDue',{})
    note=row.get('finance')
    balance=note['total']-note['paid'] if note else 0
    future=balance-sum(arrears.values())
    if future<0:return {}
    gross=share_split(value,weights)
    debt=share_split(future,weights)
    return {sid:(gross[sid],debt[sid]+arrears.get(sid,0)) for sid in weights}

def stake_budget(h,row,new_weights,arrears,now):
    primary=book.family.get('mortgage',{}).get('loans',{}).get(str(h.id))
    if primary and portfolio_due(primary,now):return -1
    if buyout_late(h,now):return -1
    weekly=(primary['weekly'] if primary else 0)+buyout_weekly(h)
    for other in unit_records():
        note=other.get('finance')
        if not note:continue
        if other is row:
            parts=share_split(note['weekly'],new_weights,row.get('paymentTurn',0))
            for sid,part in parts.items():
                if estate_person(int(sid)).household is h:
                    if row.get('shareDue',{}).get(sid,0):return -1
                    weekly+=part
            continue
        if other.get('shares'):
            ids=[s for s,x in share_homes(other).items() if x is h]
            if any(other.get('shareDue',{}).get(s,0) for s in ids):return -1
        elif other['owner']==h.id and portfolio_due(note,now):return -1
        weekly+=share_weekly(other,h)
    return h.funds.money-5000-2*weekly-arrears

def stake_buyer(row,sid,homes,cash,now,people,external,divisor,arrears):
    weights=row['shares']
    excluded={t.id for z in row['units'] for t in (services.household_manager().get_by_home_zone_id(z),) if t}
    excluded.add(homes[sid].id)
    best=None
    for p in people:
        if not estate_live(p) or not grown(p) or pack_reserved(p):continue
        h=p.household
        bid=str(p.sim_id)
        if h.id in excluded or h.funds.money<5000+(cash+3)//4:continue
        if external and (h in homes.values() or not mortgage_title(h,h.home_zone_id)):continue
        if not block_party(h) or not story_allow(None,p):continue
        merged=merge_stake(weights,sid,bid,divisor)
        available=stake_budget(h,row,merged,arrears,now)
        credit=None
        if available<cash:
            if external:continue
            credit=buyout_terms(bid,cash,available,now)
            if not credit:continue
        rank=(credit is None,weights.get(bid,0),available,-p.sim_id)
        if not best or rank>best[0]:best=rank,bid,h,merged,credit,divisor,arrears
    return best

def stake_close(state,key,row,sid,homes,offer,gross,debt,snapshot,now,foreclosure=None):
    _,bid,buyer,merged,credit,divisor,arrears=offer
    seller=homes[sid]
    registered=services.household_manager().get(row['owner'])
    tracker,units=snapshot
    cash=gross-debt
    payoff=foreclosure['total']-foreclosure['paid'] if foreclosure else 0
    proceeds=cash-payoff
    if cash<=0 or proceeds<0 or seller.funds.money+proceeds>seller.funds.MAX_FUNDS:return False
    if not block_verify(tracker,units,registered.id):return False
    if not block_party(registered) or not block_party(seller) or not block_party(buyer):return False
    before=seller.funds.money,buyer.funds.money
    overdue=dict(row.get('shareDue',{}))
    overdue[bid]=overdue.get(bid,0)+arrears
    overdue[sid]=overdue.get(sid,0)-arrears
    if not overdue[sid]:del overdue[sid]
    old_weight=row['shares'][sid]
    total=sum(row['shares'].values())*divisor
    if foreclosure:old_weight,total=foreclosure['pledge']
    if credit:
        credit['pledge']=[old_weight,total]
        credit['priority']=list(dict.fromkeys(list(row.get('heirs',()))+list(row['shares'])))
    # If the registered family exits entirely, move the live leases to the buyer.
    transfer=registered is not buyer and not any(estate_person(int(i)).household is registered for i in merged)
    try:
        if credit or foreclosure:
            market_balance(buyer,before[1]-(credit['down'] if credit else cash))
            market_balance(seller,before[0]+proceeds)
        elif not property_payment(buyer,seller,cash):return False
        if transfer and not block_transfer(state,row,tracker,units,registered,buyer,0,now,inherit=True):
            raise RuntimeError('manager transfer rejected')
    except Exception:
        for h,amount in ((seller,before[0]),(buyer,before[1])):
            try:market_balance(h,amount)
            except Exception as exc:
                state['failure']='не подтверждён возврат денег за долю #{}'.format(key)
                error(exc)
        raise
    if foreclosure:row['buyouts'].remove(foreclosure)
    if credit:row.setdefault('buyouts',[]).append(credit)
    row.update(shares=merged,shareDue=overdue,lastStake=now,stakeAfter=now+14*DAY)
    row.pop('stakeOffer',None)
    msg='{} → {} | доля {}/{} | цена {} § | долг {} § | выплата {} §'.format(
        display_name(estate_person(int(sid))),display_name(estate_person(int(bid))),old_weight,total,gross,debt,proceeds)
    if foreclosure:msg='Взыскание | '+msg+' | погашено {} §'.format(payoff)
    if credit:msg+=' | взнос {} § | кредит {} §'.format(credit['down'],credit['total'])
    landlord_log(state,now,int(key),msg)
    log=state.setdefault('stakeLog',[])
    log.append([now//DAY+1,int(key),msg])
    del log[:-32]
    landlord_log(book.family.setdefault('resale',{}),now,int(key),msg)
    return True

def stake_step(state,key,row,group,now,people):
    homes=share_homes(row)
    if len(homes)<2 or len({h.id for h in homes.values()})<2:return
    note=row.get('finance')
    if note:
        if book.family.get('mortgage',{}).get('paused') or state.get('noFinance') or state.get('noBlockCredit'):return
        if portfolio_due(note,now)!=sum(row.get('shareDue',{}).values()):return
    if any(row.get('rentPending',{}).values()):return
    registered=services.household_manager().get(row['owner'])
    if not block_party(registered):return
    snapshot=block_snapshot(row,registered,inherit=True)
    if not snapshot or any(m.paid_rent_awaiting_transfer for _,m,_,_,_ in snapshot[1]):return
    values=[furnished_price(z) for z in group]
    if any(v<0 or (z in row['units'] and not v) for z,v in zip(group,values)):return
    prices=stake_prices(row,sum(values))
    listing=row.get('stakeOffer')
    if listing and listing['sid'] not in homes:
        row.pop('stakeOffer',None)
        row['stakeAfter']=now+7*DAY
        return
    if not listing:
        candidates=[]
        for sid,h in homes.items():
            if any(sid in n['borrowers'] for n in row.get('buyouts',())):continue
            if sid not in prices or prices[sid][0]<=prices[sid][1]:continue
            if not block_party(h) or not story_allow(None,estate_person(int(sid))):continue
            late=row.get('shareDue',{}).get(sid,0)
            low=h.funds.money<5000+2*share_weekly(row,h)
            if not (late or low or (now//DAY+int(sid)+int(key))%28==0):continue
            candidates.append((late,-h.funds.money,sid))
        if not candidates:return
        chosen=max(candidates)[2]
        # Offer the full interest for arrears, otherwise try selling half first.
        divisor=1 if row.get('shareDue',{}).get(chosen) or (now//(28*DAY)+int(chosen))%3==0 else 2
        if row['shares'][chosen]*64<sum(row['shares'].values())*divisor:divisor=1
        listing=row['stakeOffer']=dict(sid=chosen,since=now,divisor=divisor)
    sid=listing['sid']
    if sid not in prices or any(sid in n['borrowers'] for n in row.get('buyouts',())):return
    if not block_party(homes[sid]) or not story_allow(None,estate_person(int(sid))):return
    divisor=listing.get('divisor',1)
    while divisor<=4:
        gross,debt,arrears=stake_fraction(row,sid,*prices[sid],divisor)
        cash=gross-debt
        if cash<=0:return
        listing.update(cash=cash,debt=debt,divisor=divisor)
        peers=(estate_person(int(i)) for i in homes if i!=sid)
        offer=stake_buyer(row,sid,homes,cash,now,peers,False,divisor,arrears)
        if offer:return stake_close(state,key,row,sid,homes,offer,gross,debt,snapshot,now)
        if divisor==4 or row['shares'][sid]*64<sum(row['shares'].values())*divisor*2:break
        divisor*=2
    if now-listing['since']>=7*DAY:
        offer=stake_buyer(row,sid,homes,cash,now,people,True,divisor,arrears)
        if offer:return stake_close(state,key,row,sid,homes,offer,gross,debt,snapshot,now)

def process_stakes(now,people):
    if not rehousing_enabled() or rental_service() is None:return
    state=book.family.get('ep15',{})
    resale=book.family.get('resale',{})
    if state.get('noStakes') or state.get('noSales') or resale.get('paused') or resale.get('noOwners') or resale.get('failure'):return
    if now<state.get('nextStake',0):return
    stories=services.get_story_progression_service()
    if not stories or not stories.story_progression_enabled:return
    rows=[(k,r) for k,r in state.get('buildings',{}).items() if len(r.get('shares',{}))>1]
    if not rows:return
    state['nextStake']=now+DAY
    book.family['stamp']=now
    groups={tuple(u):g for u,g in rental_groups() if len(u)>1}
    for key,row in rows:
        if (row.get('finance') or {}).get('auction') or any(n.get('auction') for n in row.get('buyouts',())):continue
        if row.get('stakeOffer') and now-row['stakeOffer']['since']>=21*DAY:
            row.pop('stakeOffer')
            row['stakeAfter']=now+7*DAY
        group=groups.get(tuple(row['units']))
        if not group or row.get('layoutBlocked') or now<row.get('stakeAfter',0):continue
        if now<row.get('inherited',0)+7*DAY:continue
        try:stake_step(state,key,row,group,now,people)
        except Exception as exc:
            landlord_log(state,now,int(key),'не удалось передать долю | '+type(exc).__name__)
            error(exc)
        if state.get('failure'):break
