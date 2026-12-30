# Secondary title is per save. TS4 keeps the actual occupant's home_zone_id.
def property_lot(zid):
    from sims4.resources import Types
    from venues.venue_enums import VenueTypes
    if services.get_plex_service().is_zone_a_plex(zid):return
    if services.business_service().get_business_manager_for_zone(zid):return
    data=services.get_persistence_service()
    zone=data.get_zone_proto_buff(zid)
    if zone is None:return
    area=data.get_neighborhood_proto_buff(zone.neighborhood_id)
    if not area:return
    for lot in area.lots:
        if lot.zone_instance_id!=zid or not lot.lot_template_id:continue
        venue=services.get_instance_manager(Types.VENUE).get(lot.venue_key)
        if venue and venue.venue_type==VenueTypes.RESIDENTIAL:
            return zone,{o.household_id for o in lot.lot_owner if o.household_id}

def furnished_price(zid):
    import build_buy
    value=build_buy.get_lot_value(zid,True)
    if isinstance(value,(tuple,list)):value=value[0] if value else None
    return int(value) if value is not None else -1

def secondary_home(tx,heirs):
    src=tx['src']
    if str(src.id) in book.family.get('mortgage',{}).get('loans',{}):return False
    zid=src.home_zone_id
    if not zid or str(zid) in book.family.get('properties',{}):return False
    for p in heirs:
        if not grown(p):continue
        if not p.household.home_zone_id:return False
        if p.household is src or p.household.home_zone_id==zid:continue
        lot=property_lot(zid)
        if not lot or lot[0].household_id!=src.id or lot[1]-{src.id}:return False
        price=furnished_price(zid)
        if price<=0:price=int(src.get_home_lot_value() or 0)
        if price<=0:return False
        tx['property']=dict(zone=zid,owner=p.sim_id,previous=src.id,value=price,
            tenant=0,mode='',due=tx['time'],paid=0,wait=0,status='получен в наследство')
        tx['assets'].append((p.sim_id,'второй дом',zid))
        return True
    return False

def property_log(row,now,text):
    log=book.family.setdefault('propertyLog',[])
    log.append([now//DAY+1,row['zone'],row['owner'],text])
    del log[:-32]

def inherit_titles(tx):
    titles=book.family.setdefault('properties',{})
    if tx.get('property'):
        row=tx['property']
        titles[str(row['zone'])]=row
        property_log(row,tx['time'],'наследство')
    for key,row in list(titles.items()):
        if row['owner']!=tx['owner'].sim_id:continue
        successor=next((p for p in asset_heirs(tx) if grown(p) and p.household_id!=row['tenant']),None)
        if successor:
            row['owner']=successor.sim_id
            tx.setdefault('assets',[]).append((successor.sim_id,'второй дом',row['zone']))
            property_log(row,tx['time'],'смена наследника')
        else:
            property_log(row,tx['time'],'нет наследника, договор завершён')
            titles.pop(key)

def property_payment(buyer,owner,amount,zid=0):
    from sims.funds import transfer_funds
    src,dst=buyer.funds,owner.funds
    before,after=src.money,dst.money
    if amount<=0 or before-amount<1000 or after+amount>dst.MAX_FUNDS:return False
    if zid and buyer.home_zone_id:return False
    try:
        ok=transfer_funds(amount,from_funds=src,to_funds=dst)
        if not ok or src.money!=before-amount or dst.money!=after+amount:
            raise RuntimeError('Property payment rejected')
        if zid:
            buyer.move_into_zone(zid)
            zone=services.get_persistence_service().get_zone_proto_buff(zid)
            if buyer.home_zone_id!=zid or zone.household_id!=buyer.id:
                raise RuntimeError('Property move not confirmed')
        return True
    except Exception:
        if dst.money>after:dst.try_remove(dst.money-after,reason=dst.funds_transfer_loss_reason)
        if src.money<before:src.add(before-src.money,reason=src.funds_transfer_gain_reason)
        if zid:
            zone=services.get_persistence_service().get_zone_proto_buff(zid)
            if buyer.home_zone_id==zid and zone and zone.household_id in (0,buyer.id):
                buyer.clear_household_lot_ownership()
            elif not buyer.home_zone_id and zone and zone.household_id==buyer.id:
                services.get_zone_manager().clear_lot_ownership(zid)
            if not buyer.home_zone_id:
                for p in buyer.sim_info_gen():p.inject_into_inactive_zone(0)
        raise

def property_candidates(zid,owner,amount,people,daily_rent=None):
    from story_progression.story_progression_lot_selection import StoryProgressionLotSelection as Lots
    beds=Lots.get_household_templates_and_bed_data(zid)
    if not beds:return []
    coowners={h.id for r in unit_records() if zid in r['units'] for h in share_homes(r).values()}
    seen=set()
    now=int(services.time_service().sim_now.absolute_minutes())
    choices=[]
    for p in people:
        if not grown(p) or not p.household or p.household.home_zone_id or not estate_live(p):continue
        h=p.household
        if h is owner or h.id in seen or h.id in coowners:continue
        if str(h.id) in book.family.get('landlords',{}).get('search',{}):continue
        seen.add(h.id)
        if str(h.id) in shared_contracts() or awaiting_home_auction(str(h.id),now):continue
        if h.funds.money<amount+1000 or getattr(h,'is_dependent_household',False):continue
        if not h.available_to_populate_zone() or home_busy(h) or not story_allow('in',p):continue
        if str(h.id) in book.family.get('adoptPending',{}):continue
        if any(h.id in job['homes'] for job in book.family.get('housing',{}).values()):continue
        if daily_rent is not None:
            if str(h.id) in book.family.get('mortgage',{}).get('loans',{}):continue
            if daily_rent>address_budget(h):continue
            if not beds[0] or beds[0]<sum(s.is_human for s in h.sim_info_gen()):continue
        score=Lots.get_household_weight(h,*beds)
        if score and score>0:choices.append((score,h.funds.money,-h.id,h))
    return sorted(choices,reverse=True,key=lambda option:option[:3])

def property_customer(zid,owner,amount,people,daily_rent=None):
    choices=property_candidates(zid,owner,amount,people,daily_rent)
    if choices:return choices[0][-1]

def property_step(row,now,people):
    zid=row['zone']
    row['due']=now+DAY
    if services.current_zone_id()==zid:
        row['status']='участок на экране'
        return
    p=estate_person(row['owner'])
    if not p:return 'владелец отсутствует'
    if getattr(p,'is_dead',False):return 'владелец умер без передачи прав'
    if not grown(p) or not estate_live(p) or pack_reserved(p) or not story_allow(None,p):
        row['status']='пауза по правилам владельца'
        return
    owner=p.household
    if owner.home_zone_id==services.current_zone_id() or p.is_instanced():
        row['status']='владелец на экране'
        return
    if owner.home_zone_id==zid:return 'стал основным жильём'
    lot=property_lot(zid)
    if not lot:return 'изменился тип участка'
    zone,ids=lot
    mgr=services.household_manager()
    occupant=mgr.get_by_home_zone_id(zid)
    if row['tenant']:
        tenant=mgr.get(row['tenant'])
        if tenant is None or tenant.home_zone_id!=zid:
            row.update(previous=row['tenant'],tenant=0,mode='',wait=0,status='жильцы съехали')
        else:
            if tenant is owner:return 'объединение семей'
            if occupant is not tenant or zone.household_id!=tenant.id or ids-{tenant.id}:return 'смена жильцов'
            adult=next((q for q in tenant.sim_info_gen() if grown(q) and estate_live(q)),None)
            row['status']='аренда приостановлена'
            if not adult or home_busy(tenant) or not story_allow(None,adult):return
            row['due']=now+7*DAY
            if property_payment(tenant,owner,row['rent']):
                row['paid']+=row['rent']
                row['status']='сдан'
                property_log(row,now,'аренда +{} §'.format(row['rent']))
            else:row['status']='платёж пропущен'
            return
    if occupant or ids-{row['previous']} or zone.household_id not in (0,row['previous']):
        return 'участок занят другой семьёй'
    # Only clear stale ownership left by a deleted household, never a live one.
    if ids or zone.household_id:
        if mgr.get(row['previous']) is not None:
            row['status']='ожидает освобождения'
            return
        services.get_zone_manager().clear_lot_ownership(zid)
        lot=property_lot(zid)
        if not lot or lot[0].household_id or lot[1]:return 'не удалось подтвердить освобождение'
    value=row['value']
    if not row['mode']:
        traits=' '.join(label(t) for t in p.get_traits())
        reserve=max(5000,value//5)
        if 'materialistic' in traits or 'ambitious' in traits:reserve//=2
        if 'lazy' in traits or 'noncommittal' in traits:reserve*=2
        row.update(mode='sell' if owner.funds.money<reserve else 'rent',rent=max(50,value//100))
    selling=row['mode']=='sell'
    amount=value if selling else row['rent']
    buyer=property_customer(zid,owner,amount,people)
    if buyer is None:
        row['status']='ищет покупателя' if selling else 'ищет жильцов'
        row['wait']+=1
        if row['wait']>=7:
            row.update(mode='rent' if selling else 'sell',wait=0,status='смена плана')
        return
    if not property_payment(buyer,owner,amount,zid):
        row['status']='ограничение бюджета'
        return
    row['paid']+=amount
    if selling:return 'продажа +{} § семье #{}'.format(amount,buyer.id)
    row.update(tenant=buyer.id,due=now+7*DAY,status='сдан',wait=0)
    property_log(row,now,'заселение семьи #{} +{} §'.format(buyer.id,amount))

def process_properties(now,people):
    if not (enabled and changes_enabled and family_enabled and book.session is services.sim_info_manager()):return
    if book.status not in ('new','loaded','saved'):return
    titles=book.family.get('properties',{})
    for key,row in list(titles.items()):
        if now<row['due'] or row.get('failed'):continue
        book.family['stamp']=now
        try:
            end=property_step(row,now,people)
            if end:
                property_log(row,now,end)
                titles.pop(key)
        except Exception as exc:
            row.update(failed=True,status='ошибка, операции остановлены')
            error(exc)

def report_properties(out):
    clock()
    rows=book.family.get('properties',{})
    out('Вторые дома — '+str(len(rows)))
    for r in list(rows.values())[-8:]:
        p=estate_person(r['owner'])
        out('{} | #{} | {} | цена {} § | аренда {} §/нед. | получено {} §'.format(
            display_name(p) if p else r['owner'],r['zone'],r['status'],r['value'],r.get('rent',0),r['paid']))
    for day,zid,sid,event in reversed(book.family.get('propertyLog',[])[-6:]):
        out('День {} | #{} | {}'.format(day,zid,event))
