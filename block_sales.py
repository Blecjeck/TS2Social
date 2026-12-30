# Transfer the live RentalUnitManagers, not newly issued leases.
def block_contract(m):
    return (m.rent,m.signed_lease_length,m.is_open,m._open_time,m._total_open_hours,
            m.due_rent,m.overdue_rent,m.paid_rent_awaiting_transfer,m.dynamic_unit_rating)

def block_party(h):
    if not h or not h.home_zone_id or not search_ready(h,True):return False
    if str(h.id) in book.family.get('landlords',{}).get('guests',{}):return False
    return any(grown(p) and estate_live(p) and story_allow(None,p) for p in h.sim_info_gen())

def block_snapshot(row,seller,inherit=False):
    from business.business_enums import BusinessType
    bs=services.business_service()
    mgr=services.household_manager()
    svc=rental_service()
    tracker=bs.get_business_tracker_for_household(seller.id,BusinessType.RENTAL_UNIT)
    if not tracker:return
    units=[]
    for z in row['units']:
        m=bs.get_business_manager_for_zone(z)
        if not m or m.business_zone_id!=z or m.business_type!=BusinessType.RENTAL_UNIT:return
        if tracker.business_managers.get(z) is not m or m.owner_household_id!=seller.id:return
        if (m.paid_rent_awaiting_transfer and not inherit) or getattr(m.funds,'money',0):return
        tenant=mgr.get_by_home_zone_id(z)
        if bool(tenant)!=bool(m.is_open):return
        if tenant:
            if not estate_home(tenant) or tenant is seller or tenant.home_zone_id!=z:return
            if not inherit and any(p.is_instanced() for p in tenant.sim_info_gen()):return
            if not m.is_unit_occupied() or svc.get_property_owner_household_id(z)!=seller.id:return
        elif not rental_empty(z):return
        units.append((z,m,tenant,block_contract(m),m._funds))
    if inherit or any(t for _,_,t,_,_ in units):return tracker,units

def block_buyer(state,people,now,price,note,seller,units,row):
    excluded={t.id for _,_,t,_,_ in units if t}
    excluded.add(seller.id)
    excluded.update(h.id for h in share_homes(row).values())
    best=None
    for p in people:
        if not p or not grown(p) or not p.is_npc or not p.household:continue
        h=p.household
        if h.id in excluded or h.funds.money<price+5000:continue
        excluded.add(h.id)
        if not block_party(h) or not mortgage_title(h,h.home_zone_id):continue
        terms=portfolio_terms(h,state,price,now,assume=note)
        if not terms:continue
        rank=(terms[0]>0,h.funds.money,-h.id)
        if not best or rank>best[0]:best=rank,h
    if best:return best[1]

def block_verify(tracker,units,owner):
    bs=services.business_service()
    mgr=services.household_manager()
    for z,m,t,contract,_ in units:
        if tracker.business_managers.get(z) is not m or bs.get_business_manager_for_zone(z) is not m:return False
        if m.owner_household_id!=owner or block_contract(m)!=contract:return False
        if mgr.get_by_home_zone_id(z) is not t:return False
        if t and (t.home_zone_id!=z or rental_service()._get_property_owner_hh_id(z)!=owner):return False
    return True

def block_transfer(state,row,src,units,seller,buyer,cash,now,inherit=False,auction_charge=None):
    from business.business_enums import BusinessType
    bs=services.business_service()
    svc=rental_service()
    dst=bs._get_or_create_tracker_for_household(buyer.id,BusinessType.RENTAL_UNIT)
    if not dst or dst is src or dst.owner_household_id!=buyer.id:return False
    if not block_verify(src,units,seller.id):return False
    if any(z in dst.business_managers for z,_,_,_,_ in units):return False
    if not all(callable(getattr(svc,k,None)) for k in ('_remove_tenant','_add_tenant','_apply_relationship_between_households')):return False
    before=seller.funds.money,buyer.funds.money
    if inherit and cash:return False
    payouts=[(seller,before[0],cash)]
    if not inherit and row.get('shares'):
        payouts=share_sale(row,buyer,cash)
        if not payouts:return False
    charge=cash if auction_charge is None else auction_charge
    if not inherit and (any(v+a>h.funds.MAX_FUNDS for h,v,a in payouts) or before[1]-charge<5000):return False
    touched=[]
    try:
        if auction_charge is not None:market_balance(buyer,before[1]-charge)
        for recipient,original,amount in payouts:
            if auction_charge is not None:market_balance(recipient,original+amount)
            elif amount and not property_payment(buyer,recipient,amount):raise RuntimeError('seller payment failed')
        for z,m,t,contract,funds in units:
            touched.append((z,m,t,funds))
            del src.business_managers[z]
            dst.business_managers[z]=m
            m.set_owner_household_id(buyer.id)
            if t:
                svc._remove_tenant(seller.id,t.id)
                svc._apply_relationship_between_households(seller.id,t.id,False)
                svc._add_tenant(buyer.id,t.id)
                svc._apply_relationship_between_households(buyer.id,t.id,True)
        if not block_verify(dst,units,buyer.id):raise RuntimeError('lease transfer mismatch')
        if buyer.funds.money!=before[1]-charge or any(h.funds.money!=v+a for h,v,a in payouts):
            raise RuntimeError('sale balance mismatch')
    except Exception:
        def restore(z,m,t,funds):
            dst.business_managers.pop(z,None)
            src.business_managers[z]=m
            m.set_owner_household_id(seller.id)
            m._funds=funds
            if t:
                svc._remove_tenant(buyer.id,t.id)
                svc._remove_tenant(seller.id,t.id)
                svc._add_tenant(seller.id,t.id)
                svc._apply_relationship_between_households(buyer.id,t.id,False)
                svc._apply_relationship_between_households(seller.id,t.id,True)
        failed=False
        for args in reversed(touched):
            try:restore(*args)
            except Exception as exc:
                failed=True
                error(exc)
        for h,amount in [(h,v) for h,v,_ in payouts]+[(buyer,before[1])]:
            try:market_balance(h,amount)
            except Exception as exc:
                failed=True
                error(exc)
        try:failed=failed or not block_verify(src,units,seller.id)
        except Exception:failed=True
        if failed:
            state['failure']='не подтверждён откат продажи здания #{}'.format(row['units'][0])
        raise
    # Auction settlement replaces the loan in the caller after a confirmed transfer.
    row.update(owner=buyer.id,acquired=now)
    if not inherit:
        row['lastSale']=now
        if auction_charge is not None:
            for field in ('heirs','inherited'):row.pop(field,None)
        for field in ('shares','rentPending','shareDue','rentTurn','paymentTurn','stakeOffer','stakeAfter','lastStake'):row.pop(field,None)
    for z,m,t,_,_ in units:
        entry=book.family.get('landlords',{}).get('units',{}).get(str(z))
        if entry and entry.get('owner')==seller.id:entry['owner']=buyer.id
    return True

def process_block_sales(now,people):
    if not rehousing_enabled() or rental_service() is None:return
    state=book.family.get('ep15',{})
    resale=book.family.get('resale',{})
    if not state or state.get('noSales') or state.get('nextSale',0)>now:return
    if resale.get('paused') or resale.get('noOwners') or resale.get('failure'):return
    stories=services.get_story_progression_service()
    if not stories or not stories.story_progression_enabled:return
    state['nextSale']=now+DAY
    book.family['stamp']=now
    groups={tuple(u):g for u,g in rental_groups() if len(u)>1}
    for key,row in list(state['buildings'].items()):
        if (row.get('finance') or {}).get('auction') or any(n.get('auction') for n in row.get('buyouts',())):continue
        if row.get('detached') or row.get('layoutBlocked'):continue
        if row.get('buyouts') or row.get('stakeOffer') or now<row.get('lastStake',-28*DAY)+28*DAY:continue
        group=groups.get(tuple(row['units']))
        if not group or now<row.get('lastSale',-28*DAY)+28*DAY:continue
        seller=services.household_manager().get(row['owner'])
        if not block_party(seller):continue
        note=row.get('finance',{})
        if note and (book.family.get('mortgage',{}).get('paused') or state.get('noFinance') or state.get('noBlockCredit')):continue
        debt=note['total']-note['paid'] if note else 0
        urgent=seller.funds.money<5000 or (note and portfolio_due(note,now)>0)
        age=now-row.setdefault('acquired',now)
        if age<(7 if urgent else 28)*DAY:continue
        # Stagger routine listings instead of forcing every property onto the market at once.
        if not urgent and (now//DAY+int(key)+seller.id)%7:continue
        try:
            snap=block_snapshot(row,seller)
            if not snap:continue
            src,units=snap
            values=[furnished_price(z) for z in group]
            if any(v<0 or (z in row['units'] and not v) for z,v in zip(group,values)):continue
            value=sum(values)
            cash=value-debt
            if cash<0 or value<=0:continue
            buyer=block_buyer(state,people,now,cash,note,seller,units,row)
            if not buyer:continue
            if not block_transfer(state,row,src,units,seller,buyer,cash,now):continue
            row['price']=value
            state['nextSale']=now+7*DAY
            state['buy']=max(state.get('buy',0),now+7*DAY)
            msg='продажа #{} → #{} | семей {} | цена {} § | выплата {} § | долг {} §'.format(
                seller.id,buyer.id,sum(bool(t) for _,_,t,_,_ in units),value,cash,debt)
            landlord_log(state,now,int(key),msg)
            landlord_log(book.family.setdefault('resale',{}),now,int(key),msg)
            return
        except Exception as exc:
            landlord_log(state,now,int(key),'продажа не подтверждена | '+type(exc).__name__)
            error(exc)
            return
