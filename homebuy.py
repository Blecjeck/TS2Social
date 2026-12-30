# Savings are a claim on existing household funds, never a second wallet.
def homebuy_budget(h,m,row,now):
    cash=h.funds.money
    reserve=max(3000,14*int(m.rent))
    available=max(0,cash-reserve)
    if 'cash' not in row:
        row.update(saved=available,cash=cash,review=now+DAY,weekly=now+7*DAY)
    elif now>=row['review']:
        growth=max(0,cash-row['cash'])
        row.update(saved=row['saved']+growth//2,cash=cash,review=now+DAY)
    if now>=row['weekly']:
        row.update(saved=available,weekly=now+7*DAY)
    row.update(saved=min(row['saved'],available),reserve=reserve)

def homebuy_deal(h,m,owner,offer,row,now,loan=None):
    price,zid,desc=offer
    charge=loan['down'] if loan else price
    old=h.home_zone_id
    mgr=services.household_manager()
    bs=services.business_service()
    svc=rental_service()
    funds=h.funds
    before=funds.money
    if (charge<=0 or charge>row['saved'] or before-charge<row['reserve']
            or detached_offer(zid)!=(price,desc) or unit_reserved(zid)
            or old!=row['old'] or mgr.get_by_home_zone_id(old) is not h
            or bs.get_business_manager_for_zone(old) is not m
            or svc.get_property_owner_household_id(old)!=owner.id
            or not m.is_open or not m.is_grace_period or not m.is_unit_occupied()
            or m.due_rent or m.overdue_rent or m.paid_rent_awaiting_transfer):
        return False
    try:
        if not funds.try_remove(charge,reason=funds.funds_transfer_loss_reason) or funds.money!=before-charge:
            raise RuntimeError('debit')
        svc.evict_tenant(h.id,lease_break=True)
        if h.home_zone_id or m.is_open or mgr.get_by_home_zone_id(old):
            raise RuntimeError('lease')
        if detached_offer(zid)!=(price,desc):raise RuntimeError('listing')
        h.move_into_zone(zid)
        if h.home_zone_id!=zid or mgr.get_by_home_zone_id(zid) is not h:
            raise RuntimeError('address')
        if funds.money!=before-charge:raise RuntimeError('balance')
        return True
    except Exception:
        # A confirmed new address is a commit point, even if a later notification fails.
        if h.home_zone_id==zid:
            row['committed']=zid
            raise
        try:
            if funds.money<before:
                funds.add(min(charge,before-funds.money),reason=funds.funds_transfer_gain_reason)
        finally:
            if not h.home_zone_id:
                try:
                    if rental_empty(old) and bs.get_business_manager_for_zone(old) is m and m.owner_household_id==owner.id:
                        start_ep15_lease(h,old,owner,m,True)
                finally:
                    if not h.home_zone_id:queue_evicted(h,old,now)
            elif h.home_zone_id==old:
                for p in h.sim_info_gen():p.inject_into_inactive_zone(old)
        raise
    finally:
        if loan and h.home_zone_id==zid:mortgage_open(h,loan,now)

def homebuy_tenant(h,m,now,state,offers):
    from story_progression.story_progression_lot_selection import StoryProgressionLotSelection as Lots
    old=h.home_zone_id
    key=str(h.id)
    if awaiting_home_auction(key,now):return
    if key in book.family.get('mortgage',{}).get('loans',{}):return
    owner=services.household_manager().get(m.owner_household_id)
    if not unit_owner_ready(owner) or owner is h or not search_ready(h):return
    if key in book.family.get('landlords',{}).get('guests',{}):return
    if not m.rent or not 0<m.rent<4294967295 or not m.is_unit_occupied():return
    people=list(h.sim_info_gen())
    adult=next((p for p in people if grown(p) and estate_live(p)),None)
    if not adult or not story_allow('out',adult) or not story_allow('in',adult):return
    rows=state['plans']
    if key not in rows or rows[key]['old']!=old:
        rows[key]=dict(old=old,since=now)
    row=rows[key]
    row.pop('ready',None)
    homebuy_budget(h,m,row,now)
    if m.due_rent or m.overdue_rent or m.paid_rent_awaiting_transfer:
        row['status']='ожидание расчёта по аренде'
        return
    if not offers:
        market=book.family.get('ep15',{})
        offers.append(sorted(detached_candidates(dict(buildings=market.get('buildings',{})))))
    size=sum(p.is_human for p in people)
    row['status']='нет свободного дома по размеру семьи'
    for offer in offers[0]:
        price,zid,desc=offer
        beds=Lots.get_household_templates_and_bed_data(zid)
        if not beds or not beds[0] or beds[0]<size or not rental_empty(zid):continue
        loan=mortgage_offer(h,m,price,row,zid,now)
        if price>row['saved'] and not loan:
            row['status']='дом за {} § | не хватает {} §'.format(price,price-row['saved'])
            return
        if not m.is_grace_period:
            row['ready']=True
            row['status']='накопили на дом за {} § | ждут окончания договора'.format(price)
            if loan:row['status']='ипотека {} §/нед. | ждут окончания договора'.format(loan['weekly'])
            return
        row['status']='предложение изменилось'
        if homebuy_deal(h,m,owner,offer,row,now,loan):
            del rows[key]
            book.family.setdefault('resale',{}).setdefault('cooldown',{})[key]=now+28*DAY
            previous=book.family.get('landlords',{}).get('units',{}).get(str(old))
            if previous is not None:previous['hold']=now+DAY
            landlord_log(state,now,zid,'семья #{} купила дом за {} § | прежнее жильё #{}'.format(key,price,old))
        return

def process_homebuy(now):
    if not rehousing_enabled() or rental_service() is None:return
    stories=services.get_story_progression_service()
    if not stories or not stories.story_progression_enabled:return
    state=book.family.setdefault('homebuy',{})
    if state.get('paused'):return
    if now<state.get('next',0):
        offers=[]
        for key,row in list(state.get('plans',{}).items()):
            if not row.get('ready'):continue
            m=services.business_service().get_business_manager_for_zone(row['old'])
            if not m or not m.is_open or not getattr(m,'is_grace_period',False):continue
            h=services.household_manager().get_by_home_zone_id(row['old'])
            if not h or str(h.id)!=key:continue
            if any(r.get('layoutBlocked') and row['old'] in r['units'] for r in unit_records()):continue
            book.family['stamp']=now
            try:homebuy_tenant(h,m,now,state,offers)
            except Exception as exc:
                row.pop('ready',None)
                row['status']='сделка не подтверждена'
                landlord_log(state,now,row.get('committed',row['old']),'семья #{} | {} | {}'.format(key,row['status'],type(exc).__name__))
                error(exc)
        return
    from business.business_enums import BusinessType
    mgr=services.household_manager()
    rows=state.setdefault('plans',{})
    state['next']=now+DAY
    book.family['stamp']=now
    for key,row in list(rows.items()):
        h=mgr.get(int(key))
        if not estate_home(h) or h.home_zone_id!=row['old']:del rows[key]
        else:row['status']='семья занята или переезд ограничен'
    blocked={z for r in unit_records() if r.get('layoutBlocked') for z in r['units']}
    offers=[]
    for tracker in tuple(services.business_service().get_business_trackers_for_business_type(BusinessType.RENTAL_UNIT)):
        if not tracker.owner_household_id:continue
        for zid,m in tuple(tracker.business_managers.items()):
            if zid in blocked or zid==services.current_zone_id() or not m.is_open:continue
            if m.business_zone_id!=zid or m.owner_household_id!=tracker.owner_household_id:continue
            h=mgr.get_by_home_zone_id(zid)
            if not h or h.home_zone_id!=zid:continue
            try:homebuy_tenant(h,m,now,state,offers)
            except Exception as exc:
                row=rows.get(str(h.id),{})
                row['status']='сделка не подтверждена'
                landlord_log(state,now,row.get('committed',zid),'семья #{} | {} | {}'.format(h.id,row['status'],type(exc).__name__))
                error(exc)

def report_homebuy(out,mode):
    now=clock()
    if rental_service() is None:return out('Служба «Сдаётся!» недоступна')
    if book.status not in ('new','loaded','saved'):return out('Журнал недоступен')
    state=book.family.setdefault('homebuy',{})
    if mode in ('on','off'):
        state['paused']=mode=='off'
        book.family['stamp']=now
    plans=state.get('plans',{})
    active=rehousing_enabled() and not state.get('paused')
    out('Свой дом {} | семей {}'.format('ON' if active else 'OFF',len(plans)))
    for key,row in list(plans.items())[:8]:
        out('#{} | накоплено {} § | резерв {} § | {}'.format(key,row.get('saved',0),row.get('reserve',0),row.get('status','')))
    for day,zid,msg in reversed(state.get('actions',[])[-5:]):
        out('День {} | #{} | {}'.format(day,zid,msg))
