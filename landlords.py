# EP15 is the only source of debt, lease status and rent payments.
def landlord_log(state,now,zid,text):
    rows=state.setdefault('actions',[])
    rows.append([now//DAY+1,zid,text])
    del rows[:-48]

def landlord_work(owner,cost,job):
    funds=owner.funds
    before=funds.money
    if before<cost+1000:return False
    try:
        if not funds.try_remove(cost,reason=funds.funds_transfer_loss_reason) or funds.money!=before-cost:
            if funds.money<before:funds.add(before-funds.money,reason=funds.funds_transfer_gain_reason)
            return False
        if job():return True
    except Exception:
        if funds.money<before:funds.add(before-funds.money,reason=funds.funds_transfer_gain_reason)
        raise
    if funds.money<before:funds.add(before-funds.money,reason=funds.funds_transfer_gain_reason)
    return False

def landlord_repair(m,owner,tenant,zid,now,state,row):
    from business.unit_rating.unit_rating_tuning import UnitRatingTuning as Rating
    if now<row.get('repairAfter',0):return
    # Actual objects exist only for the loaded lot. Ignore shared rooms,
    # inventories and anything belonging to a visitor.
    if zid==services.current_zone_id():
        from server_commands.object_commands import ObjectCommandTuning
        from objects.components.state import StateComponent
        commodity=ObjectCommandTuning.BROKEN_COMMODITY
        plex=services.get_plex_service()
        for obj in tuple(services.object_manager().values()):
            sc=getattr(obj,'state_component',None)
            if not sc or not any(sc.state_value_active(s) for s in StateComponent.BROKEN_STATE_SET):continue
            if obj.get_household_owner_id() not in (owner.id,tenant.id if tenant else owner.id):continue
            if not services.active_lot().is_position_on_lot(obj.position):continue
            in_bag=getattr(obj,'is_in_inventory',False)
            if (in_bag() if callable(in_bag) else in_bag):continue
            if plex.is_zone_a_plex(zid) and plex.get_plex_zone_at_position(obj.position,obj.level)!=zid:continue
            tracker=obj.commodity_tracker
            if not tracker or not tracker.has_statistic(commodity):continue
            def fix():
                tracker.set_max(commodity)
                return not any(sc.state_value_active(s) for s in StateComponent.BROKEN_STATE_SET)
            if landlord_work(owner,100,fix):
                row['repairAfter']=now+DAY
                landlord_log(state,now,zid,'предмет отремонтирован за 100 §')
            return
    baseline=Rating.MAINTENANCE_RATING_START_VALUE
    current=m.dynamic_unit_rating
    if current>=baseline:return
    cost=min(600,100+int((baseline-current)*10))
    def maintain():
        try:
            m.dynamic_unit_rating=baseline
            m.on_dynamic_rating_change()
            if m.dynamic_unit_rating<=current:
                m.dynamic_unit_rating=current
                return False
            m.send_venue_business_data_update_message()
            return True
        except Exception:
            m.dynamic_unit_rating=current
            raise
    if landlord_work(owner,cost,maintain):
        row['repairAfter']=now+7*DAY
        landlord_log(state,now,zid,'обслуживание жилья за {} §'.format(cost))

def landlord_price(m,zid,now,state,row,tenant):
    if now<row['review'] or not m.rent or not 0<m.rent<4294967295:return
    if tenant and (not m.is_grace_period or m.due_rent or m.overdue_rent):return
    if not tenant and (now-row['since']<3*DAY or m.overdue_rent or m.due_rent):return
    old=int(m.rent)
    desc=m.house_description_id
    if not desc or services.get_rent(desc)!=old:return
    m.calculate_max_rent()
    ceiling=int(m.max_rent or 0)
    if not 0<ceiling<4294967295:return
    if tenant:
        # A lease renewal may increase rent by at most 5%. Respect liquidity.
        target=min(ceiling*9//10,max(1,(tenant.funds.money-1000)//14))
        new=min(ceiling,max(target,max(1,old*90//100)),old+old//20)
    else:
        new=min(ceiling,max(ceiling//3,old*90//100),old)
    row['review']=now+7*DAY
    if new<=0 or new==old:return
    try:
        services.set_initial_unit_rent_prices(zid,[(zid,desc,new)])
        if services.get_rent(desc)!=new:
            landlord_log(state,now,zid,'игра не подтвердила новую ставку')
            return
        m.set_rent(new)
        if m.rent!=new:raise RuntimeError('EP15 rent not confirmed')
    finally:
        if m.rent!=new and services.get_rent(desc)!=old:
            services.set_initial_unit_rent_prices(zid,[(zid,desc,old)])
    landlord_log(state,now,zid,'ставка {} → {} §/день'.format(old,new))

def landlord_unit(m,now,state):
    zid=m.business_zone_id
    mgr=services.household_manager()
    owner=mgr.get(m.owner_household_id)
    if not owner or not unit_owner_ready(owner):return
    if getattr(owner,'is_dependent_household',False):return
    tenant=mgr.get_by_home_zone_id(zid)
    tid=tenant.id if tenant else 0
    if tenant is owner or bool(tenant)!=bool(m.is_open):return
    if tenant and (getattr(tenant,'is_dependent_household',False) or not estate_home(tenant) or not m.is_unit_occupied()):return
    if not tenant and not rental_empty(zid):return
    rows=state.setdefault('units',{})
    key=str(zid)
    row=rows.get(key)
    if not row or (row['owner'],row['tenant'])!=(owner.id,tid):
        row=rows[key]=dict(owner=owner.id,tenant=tid,since=now,review=now+(7 if tenant else 3)*DAY)
    if row.get('hold',0)>now:return
    if tenant:
        adult=next((p for p in tenant.sim_info_gen() if grown(p) and estate_live(p) and not pack_reserved(p)),None)
        if not adult or not story_allow(None,adult):return
        if rental_service().get_property_owner_household_id(zid)!=owner.id:return
    debt=max(0,int(m.overdue_rent or 0))
    last=row.get('checked',-10*DAY)
    if not tenant or not debt or m.paid_rent_awaiting_transfer or state.get('noEvictions'):
        row.pop('late',None)
    elif 'late' not in row or debt<row.get('debt',0) or now-last>DAY+180:
        row['late']=now
        landlord_log(state,now,zid,'семья #{} | просрочка {} §, отсрочка 7 дней'.format(tid,debt))
    row.update(checked=now,debt=debt)
    if tenant and 'late' in row and now-row['late']>=7*DAY:
        if zid==services.current_zone_id() or home_busy(tenant) or not story_allow('out',adult):return
        if any(tenant.id in j['homes'] for j in book.family.get('housing',{}).values()):return
        if str(tid) in book.family.get('adoptPending',{}):return
        if m.overdue_rent<=0 or m.paid_rent_awaiting_transfer or tenant.home_zone_id!=zid:return
        if services.business_service().get_business_manager_for_zone(zid) is not m:return
        row['hold']=now+DAY
        row.pop('late',None)
        rental_service().evict_tenant(tid)
        if not tenant.home_zone_id and not m.is_open and not mgr.get_by_home_zone_id(zid):
            queue_evicted(tenant,zid,now)
            landlord_log(state,now,zid,'семья #{} выселена, долг {} §'.format(tid,debt))
        else:landlord_log(state,now,zid,'игра не подтвердила выселение #{}'.format(tid))
        return
    landlord_repair(m,owner,tenant,zid,now,state,row)
    if zid!=services.current_zone_id() and not debt:
        landlord_price(m,zid,now,state,row,tenant)
    if tenant:solo_search(tenant,m,now,state)

def manage_rentals(now):
    if not (enabled and changes_enabled and family_enabled and rental_service() is not None):return
    if book.session is not services.sim_info_manager() or book.status not in ('new','loaded','saved'):return
    market=book.family.get('ep15',{})
    state=book.family.setdefault('landlords',{})
    if market.get('paused') or market.get('failure') or state.get('paused') or now<state.get('next',0):return
    stories=services.get_story_progression_service()
    if not stories or not stories.story_progression_enabled:return
    from business.business_enums import BusinessType
    state['next']=now+DAY
    book.family['stamp']=now
    blocked={z for r in unit_records() if r.get('layoutBlocked') for z in r['units']}
    trackers=services.business_service().get_business_trackers_for_business_type(BusinessType.RENTAL_UNIT)
    for tracker in tuple(trackers):
        if not tracker.owner_household_id:continue
        for zid,m in tuple(tracker.business_managers.items()):
            if zid in blocked or str(zid) in book.family.get('properties',{}):continue
            if m.owner_household_id!=tracker.owner_household_id or zid!=m.business_zone_id:continue
            try:landlord_unit(m,now,state)
            except Exception as exc:
                landlord_log(state,now,zid,'ошибка '+type(exc).__name__)
                error(exc)

def report_landlords(out,mode):
    now=clock()
    if rental_service() is None:return out('Служба «Сдаётся!» недоступна')
    if book.status not in ('new','loaded','saved'):return out('Журнал недоступен')
    state=book.family.setdefault('landlords',{})
    if mode in ('guestson','guestsoff'):
        state['stay']=mode=='guestsoff'
        book.family['stamp']=now
    if mode in ('on','off','evicton','evictoff'):
        if mode in ('on','off'):state['paused']=mode=='off'
        else:state['noEvictions']=mode=='evictoff'
        if mode in ('off','evictoff'):
            for row in state.get('units',{}).values():row.pop('late',None)
            for row in shared_contracts().values():
                for item in row.get('arrears',{}).values():item['since']=None
        book.family['stamp']=now
    active=enabled and changes_enabled and family_enabled and not state.get('paused') and not book.family.get('ep15',{}).get('paused')
    out('Управление '+('ON' if active else 'OFF')+' | выселение '+('ON' if active and not state.get('noEvictions') else 'OFF'))
    out('Совместная аренда | договоров {}'.format(len(shared_contracts())))
    queue=state.get('search',{})
    out('После выселения ищут жильё | {}'.format(len(queue)))
    summary=state.get('addressSummary')
    if summary:
        out('Без адреса | день {day} | проверено {checked} | аренда {rented} | к родным {hosted} | ждут {waiting} | ошибки {errors}'.format(**summary))
    for key,row in list(queue.items())[:6]:
        out('Семья #{} | {}'.format(key,row['reason']))
    guests=state.get('guests',{})
    out('Выезд от родных {} | семей {}'.format('ON' if active and not state.get('stay') else 'OFF',len(guests)))
    for key,row in list(guests.items())[:6]:
        out('У семьи #{} | учтено {} § | {}'.format(key,row['saved'],row['reason']))
    for day,zid,msg in reversed(state.get('actions',[])[-8:]):
        out('День {} | #{} | {}'.format(day,zid,msg))
