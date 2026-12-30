# EP15 owns the rental managers, lease terms, bills and payouts.
# This ledger only schedules purchases and vacancies for buildings we bought.
def rental_service():
    return getattr(services,'get_multi_unit_ownership_service',lambda:None)()

def rental_groups():
    plex=services.get_plex_service()
    seen=set()
    for zid,_ in plex.zone_to_master_map_gen():
        if zid in seen or not plex.is_zone_a_multi_unit(zid):continue
        group=plex.get_plex_zones_in_group(zid)
        seen.update(group)
        if not group or services.current_zone_id() in group:continue
        if any(str(i) in book.family.get('properties',{}) for i in group):continue
        units=sorted(i for i in group if not plex.is_shared_plex(plex.get_plex_id(i)))
        if units:yield units,sorted(group)

def rental_empty(zid):
    data=services.get_persistence_service()
    zone=data.get_zone_proto_buff(zid)
    return bool(zone is not None and not zone.household_id and not data.get_household_id_from_zone_id(zid)
                and not services.household_manager().get_by_home_zone_id(zid))

def rental_offer(units,group):
    from business.business_enums import BusinessType
    bs=services.business_service()
    data=services.get_persistence_service()
    for zid in group:
        if not rental_empty(zid):return
        m=bs.get_business_manager_for_zone(zid)
        if m is not None:
            if zid not in units or m.business_type!=BusinessType.RENTAL_UNIT:return
            if m.owner_household_id or m.is_open:return
            if m.due_rent or m.overdue_rent or m.paid_rent_awaiting_transfer:return
        if zid in units:
            try:cached=bs.get_cached_rental_unit_data(zid)
            except KeyError:cached=None
            if cached is not None:return
            desc=data.get_house_description_id(zid)
            if not desc:return
            rent=services.get_rent(desc)
            # MAX_UINT32 tells EP15 to calculate the first rent on zone load.
            if not rent or not 0<rent<=4294967295:return
    prices=[furnished_price(i) for i in group]
    if any(v<0 or (i in units and not v) for i,v in zip(group,prices)):return
    return sum(prices)

def rental_purchase(h,units,group,price,note):
    from business.business_enums import BusinessType
    kind=BusinessType.RENTAL_UNIT
    bs=services.business_service()
    funds=h.funds
    before=funds.money
    charge=note['down'] if note else price
    if not 0<charge<=price or before-charge<5000 or rental_offer(units,group)!=price:return False
    if not search_ready(h,True) or not mortgage_title(h,h.home_zone_id):return False
    plex=services.get_plex_service()
    if set(plex.get_plex_zones_in_group(units[0]))!=set(group):return False
    existing={z for z in units if bs.get_business_manager_for_zone(z) is not None}
    data=services.get_persistence_service()
    initial=[(z,data.get_house_description_id(z)) for z in units]
    unset=[(z,d,4294967295) for z,d in initial if services.get_rent(d)==4294967295]
    try:
        if not funds.try_remove(charge,reason=funds.funds_transfer_loss_reason) or funds.money!=before-charge:
            raise RuntimeError('EP15 debit not confirmed')
        owned=bs.make_owner(h.id,kind,units[0])
        if set(owned)!=set(units):raise RuntimeError('EP15 incomplete ownership')
        for zid in units:
            m=bs.get_business_manager_for_zone(zid)
            if not m or m.business_type!=kind or m.owner_household_id!=h.id or not rental_empty(zid):
                raise RuntimeError('EP15 unexpected unit owner')
            m.on_zone_load()
            if m.is_open or not m.rent or not 0<m.rent<4294967295:
                raise RuntimeError('EP15 unit not ready')
        if funds.money!=before-charge:raise RuntimeError('EP15 purchase amount changed')
        return True
    except Exception:
        # Unwind only our own newly acquired units. Never remove a third party.
        try:
            for zid in units:
                m=bs.get_business_manager_for_zone(zid)
                if m and m.owner_household_id==h.id and m.business_type==kind:
                    bs.remove_owner(zid,h.id,kind if zid in existing else BusinessType.INVALID)
                if zid in existing and bs.get_business_manager_for_zone(zid) is None:
                    bs.add_unowned_business(kind,zid)
            if unset:services.set_initial_unit_rent_prices(units[0],unset)
        finally:
            if funds.money<before:funds.add(before-funds.money,reason=funds.funds_transfer_gain_reason)
        raise

def rental_plan(units,owner,people):
    # Find a maximum matching before moving anyone. Reassign a provisional
    # choice when this frees the only suitable home for another family.
    from business.business_enums import BusinessType
    bs=services.business_service()
    choices={}
    options={}
    now=int(services.time_service().sim_now.absolute_minutes())
    for zid in units:
        if book.family.get('landlords',{}).get('units',{}).get(str(zid),{}).get('hold',0)>now:continue
        m=bs.get_business_manager_for_zone(zid)
        if not m or m.business_type!=BusinessType.RENTAL_UNIT or m.owner_household_id!=owner.id:continue
        if m.is_open or not rental_empty(zid) or not m.rent or not 0<m.rent<4294967295:continue
        if m.due_rent or m.overdue_rent or m.paid_rent_awaiting_transfer:continue
        choices[zid]=property_candidates(zid,owner,int(m.rent)*14,people,daily_rent=int(m.rent))
        for _,_,_,h in choices[zid]:options[h.id]=options.get(h.id,0)+1
    for choices_here in choices.values():
        choices_here.sort(key=lambda c:options[c[-1].id])
    assigned={}
    plan={}
    def place(zid,tried):
        for _,_,_,h in choices[zid]:
            if h.id in tried:continue
            tried.add(h.id)
            if h.id not in assigned or place(assigned[h.id],tried):
                assigned[h.id]=zid
                plan[zid]=h
                return True
        return False
    for zid in sorted(choices,key=lambda z:(len(choices[z]),z)):
        place(zid,set())
    return plan,{str(z):len(c) for z,c in choices.items()}

def start_ep15_lease(tenant,zid,owner,m,check_occupancy):
    mgr=services.household_manager()
    # Same move used by TenantApplicationService for an existing household.
    # Household.set_household_lot_ownership opens the unit and starts the lease.
    tenant.move_into_zone(zid)
    if tenant.home_zone_id!=zid or mgr.get_by_home_zone_id(zid) is not tenant:
        raise RuntimeError('EP15 move not confirmed')
    rental_service().refresh_relationships(zid)
    if not m.is_open or rental_service().get_property_owner_household_id(zid)!=owner.id:
        raise RuntimeError('EP15 lease not confirmed')
    if check_occupancy and not m.is_unit_occupied():
        raise RuntimeError('EP15 occupancy not confirmed')

def rental_fill(state,groups,people):
    from business.business_enums import BusinessType
    bs=services.business_service()
    mgr=services.household_manager()
    buildings=list(state['buildings'].items())
    keys=[key for key,_ in buildings]
    if state.get('lastFilled') in keys:
        start=keys.index(state['lastFilled'])+1
        buildings=buildings[start:]+buildings[:start]
    priority=state.pop('priority',None)
    if priority:buildings.sort(key=lambda pair:pair[0]!=priority)
    for key,record in buildings:
        if record.get('layoutBlocked'):continue
        units=record['units']
        if record.get('detached'):
            if not detached_ready(record):continue
        elif units not in groups:continue
        owner=mgr.get(record['owner'])
        if not estate_home(owner) or owner.home_zone_id==services.current_zone_id():continue
        adult=next((p for p in owner.sim_info_gen() if grown(p) and estate_live(p) and not pack_reserved(p)),None)
        if not adult or adult.is_instanced() or not story_allow(None,adult):continue
        plan,record['applicants']=rental_plan(units,owner,people)
        settled={resident.id for z in units for resident in (mgr.get_by_home_zone_id(z),) if resident}
        initial=len(settled)
        for zid,tenant in plan.items():
            m=bs.get_business_manager_for_zone(zid)
            if not m or m.business_type!=BusinessType.RENTAL_UNIT or m.owner_household_id!=owner.id:continue
            if m.is_open or not rental_empty(zid) or not m.rent or not 0<m.rent<4294967295:continue
            if tenant.id in settled or tenant.home_zone_id or not unit_owner_ready(owner):continue
            if m.due_rent or m.overdue_rent or m.paid_rent_awaiting_transfer:continue
            if property_customer(zid,owner,int(m.rent)*14,tuple(tenant.sim_info_gen()),daily_rent=int(m.rent)) is not tenant:continue
            if not rental_empty(zid):continue
            try:
                start_ep15_lease(tenant,zid,owner,m,True)
            except Exception as exc:
                if tenant.home_zone_id:settled.add(tenant.id)
                landlord_log(state,int(services.time_service().sim_now.absolute_minutes()),zid,
                    'договор не подтверждён | семья #{} | {}'.format(tenant.id,type(exc).__name__))
                error(exc)
                continue
            state['lastLease']='семья #{} | {} #{} | {} §/день'.format(
                tenant.id,'дом' if record.get('detached') else 'квартира',zid,m.rent)
            settled.add(tenant.id)
        if len(settled)>initial:
            state['lastFilled']=key
            return

def process_rentals(now,people):
    if not (enabled and changes_enabled and family_enabled and rental_service() is not None):return
    if book.session is not services.sim_info_manager() or book.status not in ('new','saved','loaded'):return
    state=book.family.setdefault('ep15',dict(buildings={},next=now+DAY,buy=now+DAY))
    if state.get('paused') or state.get('failure') or now<state['next']:return
    state['next']=now+DAY
    book.family['stamp']=now
    try:
        stories=services.get_story_progression_service()
        if stories is None or not stories.story_progression_enabled:
            state['status']='Соседские истории выключены'
            return
        groups=list(rental_groups())
        reconcile_buildings(state,groups)
        if now>=state['buy']:
            state['status']='нет свободного здания с известной ценой и ставками'
            houses=not state.get('noHouses')
            first=houses and state.get('preferHouse',False)
            if first:buy_detached(state,now,people)
            for units,group in sorted(groups,key=lambda item:len(item[0])<2):
                if now<state['buy']:break
                if any(unit_reserved(zid) or str(zid) in state['buildings'] for zid in group):continue
                if any(r.get('lot') and r['lot']==unit_lot(units[0]) for r in unit_records()):continue
                price=rental_offer(units,group)
                if not price:continue
                key=str(units[0])
                if state.get('houseRetry',{}).get(key,0)>now:continue
                choice=portfolio_buyer(people,state,price,now,multi=True)
                if not choice:
                    state['status']='нет подходящего покупателя'
                    continue
                buyer,note=choice
                record=dict(units=units,owner=buyer.id,price=price,lot=unit_lot(units[0]),
                            acquired=now,apartments=True)
                if note:record['finance']=note
                if rental_purchase(buyer,units,group,price,note):
                    state['buildings'][key]=record
                    state.update(preferHouse=True,buy=now+7*DAY,status='покупка подтверждена',priority=key)
                    landlord_log(state,now,units[0],'семья #{} | квартир {} | цена {} § | взнос {} §'.format(
                        buyer.id,len(units),price,note['down'] if note else price))
                    break
            if now>=state['buy'] and houses and not first:
                buy_detached(state,now,people)
        rental_fill(state,[units for units,group in groups],people)
    except Exception as exc:
        state['failure']=str(exc)[:120] or type(exc).__name__
        error(exc)

def report_rentals(out,mode):
    now=clock()
    if rental_service() is None:return out('Служба «Сдаётся!» недоступна')
    if book.status not in ('new','saved','loaded'):return out('Журнал недоступен')
    state=book.family.setdefault('ep15',dict(buildings={},next=now+DAY,buy=now+DAY))
    if mode in ('on','off'):
        state['paused']=mode=='off'
        book.family['stamp']=now
    if mode in ('housesoff','houseson'):
        state['noHouses']=mode=='housesoff'
        book.family['stamp']=now
    active=enabled and changes_enabled and family_enabled and not state.get('paused') and not state.get('failure')
    out('Сдаётся! '+('ON' if active else 'OFF')+' | '+state.get('failure',state.get('status','ожидание проверки')))
    out('Покупка обычных домов '+('ON' if active and not state.get('noHouses') else 'OFF'))
    if state.get('lastLease'):out('Последнее заселение | '+state['lastLease'])
    for row in list(state['buildings'].values())[-6:]:
        for zid in row['units']:
            m=services.business_service().get_business_manager_for_zone(zid)
            if m and m.owner_household_id==row['owner']:
                tenant=services.household_manager().get_by_home_zone_id(zid)
                lease='сдано | срок {} дн.'.format(m.signed_lease_length) if m.is_open else 'свободно'
                if tenant:lease+=' | жильцы #{}'.format(tenant.id)
                out('Семья #{} | {} {} § | #{} | {} §/день | {}'.format(
                    row['owner'],'дом' if row.get('detached') else 'здание',row['price'],zid,m.rent,lease))
