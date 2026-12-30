# Tenant and guest offers use the same pricing rules. Guests split only at closing.
def market_buyers(now,auction=False,require_grace=True):
    from business.business_enums import BusinessType
    mgr=services.household_manager()
    blocked={z for r in unit_records() if r.get('layoutBlocked') for z in r['units']}
    for tracker in tuple(services.business_service().get_business_trackers_for_business_type(BusinessType.RENTAL_UNIT)):
        if not tracker.owner_household_id:continue
        for zid,m in tuple(tracker.business_managers.items()):
            if zid in blocked or zid==services.current_zone_id() or not m.is_open:continue
            if m.business_zone_id!=zid or m.owner_household_id!=tracker.owner_household_id:continue
            if (require_grace and not m.is_grace_period) or not m.rent or not 0<m.rent<4294967295:continue
            if m.due_rent or m.overdue_rent or m.paid_rent_awaiting_transfer or not m.is_unit_occupied():continue
            h=mgr.get_by_home_zone_id(zid)
            owner=mgr.get(m.owner_household_id)
            if not h or h is owner or h.home_zone_id!=zid or not unit_owner_ready(owner) or not search_ready(h):continue
            key=str(h.id)
            if not auction and awaiting_home_auction(key,now):continue
            if key in book.family.get('mortgage',{}).get('loans',{}):continue
            if key in book.family.get('landlords',{}).get('guests',{}):continue
            people=list(h.sim_info_gen())
            adult=next((p for p in people if grown(p) and estate_live(p)),None)
            if not adult or not story_allow('out',adult) or not story_allow('in',adult):continue
            budget=dict(book.family.get('homebuy',{}).get('plans',{}).get(key,{}))
            if budget.get('old')!=zid:budget=dict(old=zid)
            homebuy_budget(h,m,budget,now)
            if budget['saved']>0:yield h,m,owner,budget,sum(p.is_human for p in people)

    landlords=book.family.get('landlords',{})
    if auction:return
    for key in list(shared_contracts()):
        host=mgr.get(int(key))
        for plan in shared_exit_plans(host,now):
            if plan['saved']:yield host,None,None,plan,sum(p.is_human for p in plan['guests'])
    if landlords.get('stay'):return
    for key,row in list(landlords.get('guests',{}).items()):
        if awaiting_home_auction(key,now):continue
        host=mgr.get(int(key))
        candidate=guest_bid_plan(host,row,None,now)
        if not candidate:continue
        budget=candidate[1][2]
        yield host,None,None,budget,sum(p.is_human for p in budget['guests'])

def market_negotiate(seller,listing,buyers,beds,minimum,now):
    value=listing['value']
    ask=listing['ask']
    best=None
    listing.update(bids=0,status='нет подходящих покупателей')
    for buyer,m,owner,budget,size in buyers:
        if size>beds or buyer is seller or owner is seller:continue
        guest='guests' in budget
        if budget.get('neighbor'):
            if str(buyer.id) not in shared_contracts() or buyer.home_zone_id!=budget['old'][0]:continue
            if buyer.funds.money!=budget['remaining']+budget['amount']:continue
        elif guest:
            row=book.family.get('landlords',{}).get('guests',{}).get(str(buyer.id))
            if not row or budget['old']!=[buyer.home_zone_id,sorted(row['ids'])]:continue
            if budget['amount']>min(row['saved'],buyer.funds.money-row['reserve']):continue
        elif budget.get('unhoused'):
            if buyer.home_zone_id or buyer.funds.money<budget['saved']+5000:continue
        elif buyer.home_zone_id!=budget['old'] or not m.is_open or not m.is_grace_period:continue
        if buyer.funds.money<budget['saved']+budget['reserve']:continue
        # Maximum principal under the down-payment and weekly payment limits.
        cap=budget['saved']
        if not book.family.get('mortgage',{}).get('paused'):
            weekly=max(0 if m is None else 7*int(m.rent),budget['reserve']//3)
            cap+=min(4*cap,weekly*16*10//11)
        cap=min(cap,value*(102 if size==beds else 98)//100)
        if cap<=0:continue
        first=min(cap,ask*91//100)
        counter=max(minimum,(ask+first+1)//2)
        # A buyer can improve once, but will not exceed its financing limit.
        final=min(cap,counter,first+max(1,ask*6//100))
        listing['bids']+=1
        if final<minimum:
            listing['status']='предложение {} § ниже минимума {} §'.format(final,minimum)
            continue
        loan=mortgage_offer(None if guest else buyer,m,final,budget,listing['zone'],now)
        if final>budget['saved'] and not loan:continue
        rank=(final,loan is None,-buyer.id)
        if best is not None and rank<=best[0]:continue
        if budget.get('unhoused') and not unhoused_ready(buyer,listing['zone'],final,loan,now):continue
        best=(rank,buyer,m,owner,budget,loan,first,counter)
    return best

def market_balance(h,target):
    f=h.funds
    change=target-f.money
    if change>0:f.add(change,reason=f.funds_transfer_gain_reason)
    if change<0 and not f.try_remove(-change,reason=f.funds_transfer_loss_reason):
        raise RuntimeError('debit rejected')
    if f.money!=target:raise RuntimeError('balance mismatch')

def market_close(seller,listing,bid,offer,debt,state,now,link=None):
    rank,buyer,m,owner,budget,loan,first,counter=bid
    price=rank[0]
    if 'guests' in budget:
        target=link[0]['zone'] if link else listing['zone']
        if state.get('failure') or not mortgage_title(seller,listing['zone']):return False
        if link and not owner_current(link[0]):return False
        if unit_reserved(offer[1]) or detached_offer(offer[1])!=(offer[0],offer[2]):return False
        def close(dst):
            personal=dict(old=0,reserve=budget['reserve'],fromHost=buyer.id)
            own_bid=(rank,dst,None,None,personal,loan,first,counter)
            return market_close(seller,listing,own_bid,offer,debt,state,now,link)
        if budget.get('neighbor'):return shared_move(buyer,budget,target,price,loan,now,close)
        return guest_purchase(buyer,budget,target,price,loan,now,close,seller)
    no_lease='fromHost' in budget or budget.get('unhoused')
    charge=loan['down'] if loan else price
    old=listing['zone']
    rental=budget['old']
    cost,zid,desc=offer
    cash=buyer.funds.money
    balance=seller.funds.money
    net=balance+price-debt-cost
    if link:
        middle,agreed,plan=link
        target=middle['zone']
        net=balance+agreed-debt-cost
        if not owner_current(middle):return False
    else:target=old
    svc=rental_service()
    mgr=services.household_manager()
    if not 3000<=net<=seller.funds.MAX_FUNDS or cash-charge<budget['reserve']:return False
    if not mortgage_title(seller,old) or furnished_price(old)!=listing['value']:return False
    if unit_reserved(zid) or detached_offer(zid)!=(cost,desc):return False
    if budget.get('unhoused') and not unhoused_ready(buyer,target,price,loan,now):return False
    if no_lease:
        if buyer.home_zone_id or not search_ready(buyer):return False
    elif (buyer.home_zone_id!=rental or mgr.get_by_home_zone_id(rental) is not buyer
        or services.business_service().get_business_manager_for_zone(rental) is not m
        or svc.get_property_owner_household_id(rental)!=owner.id or not m.is_open
        or not m.is_grace_period or m.due_rent or m.overdue_rent or m.paid_rent_awaiting_transfer):return False
    try:
        market_balance(buyer,cash-charge)
        market_balance(seller,net)
        seller.move_into_zone(zid)
        if not mortgage_title(seller,zid) or not rental_empty(old):raise RuntimeError('seller move')
        if link:
            market_balance(middle['h'],plan[0])
            middle['h'].move_into_zone(old)
            if not mortgage_title(middle['h'],old) or middle['h'].funds.money!=plan[0]:
                raise RuntimeError('owner purchase')
        if not no_lease:
            svc.evict_tenant(buyer.id,lease_break=True)
            if buyer.home_zone_id or m.is_open or mgr.get_by_home_zone_id(rental):raise RuntimeError('lease')
        if not rental_empty(target):raise RuntimeError('title changed')
        buyer.move_into_zone(target)
        if not mortgage_title(buyer,target) or seller.funds.money!=net or buyer.funds.money!=cash-charge:
            raise RuntimeError('closing')
    except Exception as exc:
        if buyer.home_zone_id!=target:
            def restore_seller():
                if seller.home_zone_id!=old:
                    if not rental_empty(old):raise RuntimeError('seller title unavailable')
                    seller.move_into_zone(old)
                if not mortgage_title(seller,old):
                    lot=property_lot(old)
                    if lot and not lot[0].household_id and not lot[1]:
                        seller.set_household_lot_ownership(zone_id=old)
                    if not mortgage_title(seller,old):raise RuntimeError('seller title')
                for p in seller.sim_info_gen():p.inject_into_inactive_zone(old)
            def restore_buyer():
                if no_lease:return
                if not buyer.home_zone_id and rental_empty(rental):
                    start_ep15_lease(buyer,rental,owner,m,True)
                if buyer.home_zone_id!=rental or not m.is_open:raise RuntimeError('tenant title')
                for p in buyer.sim_info_gen():p.inject_into_inactive_zone(rental)
            def restore_middle():
                if link:owner_restore(middle)
            for undo in (restore_buyer,restore_middle,restore_seller,lambda:market_balance(buyer,cash),lambda:market_balance(seller,balance)):
                try:undo()
                except Exception as failure:
                    state['failure']='не удалось полностью отменить сделку #{}'.format(old)
                    error(failure)
            if not no_lease and not buyer.home_zone_id:queue_evicted(buyer,rental,now)
            raise
        state['failure']='адрес изменён, требуется проверка сделки #{}'.format(old)
        error(exc)
    if loan:mortgage_open(buyer,loan,now)
    if budget.get('unhoused'):
        unhoused_finish(buyer,target,price,loan,now,'у собственника')
    else:
        book.family.get('homebuy',{}).get('plans',{}).pop(str(buyer.id),None)
        state.setdefault('cooldown',{})[str(buyer.id)]=now+28*DAY
    previous=book.family.get('landlords',{}).get('units',{}).get(str(rental))
    if previous is not None:previous['hold']=now+DAY
    source=middle if link else listing
    landlord_log(state,now,target,'#{} → #{} | запрос {} §, ставка {} §, ответ {} §, итог {} § | {}'.format(
        middle['h'].id if link else seller.id,buyer.id,source['ask'],first,counter,price,'ипотека {} §/нед.'.format(loan['weekly']) if loan else 'без кредита'))
    return True
