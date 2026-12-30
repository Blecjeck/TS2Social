# No proceeds from the retained home enter the buyer's budget.
def direct_options(seller,buyer,offers,now):
    if buyer['overdue'] or seller['beds']<buyer['size']:return
    if buyer['beds']>=buyer['size'] and seller['beds']!=buyer['size']+1:return
    if buyer['beds']>=seller['beds']:return
    price=owner_price(seller)
    plan=owner_finance(buyer,0,price,seller['zone'],now)
    if not plan:return
    proceeds=seller['cash']+price-seller['debt']
    if proceeds<3000:return
    # A seller who wants to downsize may rent the buyer's former home.
    if (buyer['beds']>=seller['size'] and proceeds<=seller['h'].funds.MAX_FUNDS
            and (seller['behind'] or seller['beds']>seller['size'])):
        yield price,plan,proceeds,None
    for offer in offers[0] if offers else ():
        cost,zid,desc,count=offer
        if proceeds-cost<3000:break
        if proceeds-cost>seller['h'].funds.MAX_FUNDS:continue
        if owner_fit(seller,count,cost,price) and rental_empty(zid):
            yield price,plan,proceeds-cost,offer
            return

def direct_close(s,b,terms,market,state,now):
    from business.business_enums import BusinessType
    price,plan,net,offer=terms
    seller,buyer=s['h'],b['h']
    sold,kept=s['zone'],b['zone']
    bs=services.business_service()
    if not owner_current(s) or not owner_current(b) or sold==kept:return False
    if offer and detached_offer(offer[1])!=(offer[0],offer[2]):return False
    desc=services.get_persistence_service().get_house_description_id(kept)
    if not desc or str(kept) in market['buildings']:return False
    rate=services.get_rent(desc)
    if rate is None:return False
    if not offer and 0<rate<4294967295 and net<1000+14*rate:return False
    registered=False
    unit=None
    try:
        market_balance(buyer,plan[0])
        market_balance(seller,net)
        if offer:seller.move_into_zone(offer[1])
        else:seller.clear_household_lot_ownership()
        if not rental_empty(sold) or (offer and not mortgage_title(seller,offer[1])):
            raise RuntimeError('seller release')
        buyer.move_into_zone(sold)
        if not mortgage_title(buyer,sold):raise RuntimeError('buyer title')
        vacant=detached_offer(kept)
        if not vacant or vacant[1]!=desc:raise RuntimeError('former home unavailable')
        registered=detached_purchase(buyer,kept,vacant[0],desc,retained=True)
        if not registered:raise RuntimeError('rental registration')
        unit=bs.get_business_manager_for_zone(kept)
        if not unit or unit.owner_household_id!=buyer.id:raise RuntimeError('rental ownership')
        if not offer:
            if seller.home_zone_id or net<1000+14*unit.rent:raise RuntimeError('rent budget')
            start_ep15_lease(seller,kept,buyer,unit,True)
        if buyer.funds.money!=plan[0] or seller.funds.money!=net:raise RuntimeError('closing balance')
        record=dict(units=[kept],owner=buyer.id,price=b['value'],detached=True,retained=True,acquired=now,
                    description=desc,lot=unit_lot(kept))
    except Exception as exc:
        def unregister():
            if not registered:return
            if seller.home_zone_id==kept:
                rental_service().evict_tenant(seller.id,lease_break=True)
            manager=bs.get_business_manager_for_zone(kept)
            if manager and manager.owner_household_id==buyer.id and not manager.is_open:
                bs.remove_owner(kept,buyer.id,BusinessType.INVALID)
            if bs.get_business_manager_for_zone(kept):raise RuntimeError('rental release')
            if services.get_rent(desc)!=rate:
                services.set_initial_unit_rent_prices(kept,[(kept,desc,rate)])
                if services.get_rent(desc)!=rate:raise RuntimeError('rate restore')
        for undo in (unregister,lambda:owner_restore(b),lambda:owner_restore(s)):
            try:undo()
            except Exception as failure:
                state['failure']='не удалось отменить покупку дома #{}'.format(sold)
                error(failure)
        landlord_log(state,now,sold,'прямая покупка отменена | {}'.format(str(exc)[:60]))
        return None
    market['buildings'][str(kept)]=record
    owner_finish(s,(net,None),state,now)
    owner_finish(b,plan,state,now)
    status='арендатор #{}'.format(seller.id) if not offer else 'поиск жильцов'
    landlord_log(state,now,sold,'#{} купила у #{} за {} § | прежний дом #{} | {} §/день | {}'.format(
        buyer.id,seller.id,price,kept,unit.rent,status))
    return True

def direct_market(profiles,offers,state,now):
    market=book.family.setdefault('ep15',dict(buildings={},next=now+DAY,buy=now+DAY))
    if state.get('noDirect') or market.get('noHouses'):return False
    for s in profiles:
        if s.get('buyerOnly'):continue
        for b in sorted(profiles,key=lambda p:p['cash']-p['debt'],reverse=True):
            if s is b:continue
            for terms in direct_options(s,b,offers,now):
                result=direct_close(s,b,terms,market,state,now)
                if result is None:
                    state['retryAfter']=now+DAY
                    return True
                if result:return True
    return False
