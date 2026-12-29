# Only Build/Buy supplies the room assignments and persistent unit addresses.
# Follow those addresses across a remodel without creating synthetic zones.
def unit_lot(zid):
    zone=services.get_persistence_service().get_zone_proto_buff(zid)
    return getattr(zone,'lot_id',0)

def unit_records():
    return book.family.get('ep15',{}).get('buildings',{}).values()

def unit_reserved(zid):
    return any(zid in row['units'] for row in unit_records())

def unit_owner_ready(h):
    if not estate_home(h) or h.home_zone_id==services.current_zone_id():return False
    return any(grown(p) and estate_live(p) and not p.is_instanced() and not pack_reserved(p)
               and story_allow(None,p) for p in h.sim_info_gen())

def unit_venue(row,group,units):
    from venues.venue_enums import VenueTypes
    from sims4.resources import Types
    data=services.get_persistence_service()
    venues=services.get_instance_manager(Types.VENUE)
    area=data.get_neighborhood_proto_buf_from_zone_id(units[0])
    lots=[l for l in area.lots if l.zone_instance_id in group] if area else []
    if not lots:return 'нет сведений об участке'
    residential=[]
    for lot in lots:
        tuning=venues.get(lot.venue_key)
        if not tuning:return 'тип участка неизвестен'
        if tuning.venue_type==VenueTypes.RESIDENTIAL:residential.append((lot,tuning))
        elif tuning.venue_type!=VenueTypes.MULTI_UNIT:return 'другой тип участка'
    if not residential:
        if row.get('venueRequest'):
            venue=services.venue_service().get_venue_tuning(row['venueRequest'])
            if not venue or venue.venue_type!=VenueTypes.MULTI_UNIT:return 'игра не подтвердила тип участка'
            row.pop('venueRequest')
        return
    if row.get('venueRequest'):return 'ожидание подтверждения смены типа'
    if len(residential)!=1 or not all(rental_empty(z) for z in units):
        return 'смена типа отложена, проверьте участок и жильцов'
    lot,previous=residential[0]
    if getattr(lot,'sub_venue_infos',()):return 'на участке есть другие варианты назначения'
    if any(o.household_id and o.household_id!=row['owner'] for o in lot.lot_owner):
        return 'на участке другой владелец'
    targets=[t for t in venues.types.values() if getattr(t,'venue_type',None)==VenueTypes.MULTI_UNIT]
    if len(targets)!=1:return 'не удалось однозначно выбрать тип арендного жилья'
    zid=lot.zone_instance_id
    zone=data.get_zone_proto_buff(zid)
    if not zone or not zone.lot_id or not zone.world_id:return 'адрес участка неполный'
    # A subvenue request alone cannot create a unit. Require an existing EP15
    # layout first, and check the actual venue on a subsequent simulation day.
    row['venueRequest']=zid
    if not services.venue_game_service().change_venue_type(zid,targets[0]):
        if lot.venue_key==targets[0].guid64:
            services.venue_game_service().change_venue_type(zid,previous)
        return 'игра отклонила смену типа'
    return 'запрошена смена типа, ожидается подтверждение'

def unit_attach(owner,missing):
    from business.business_enums import BusinessType,BusinessOriginTelemetryContext
    bs=services.business_service()
    kind=BusinessType.RENTAL_UNIT
    attempted=[]
    try:
        for zid,old in missing:
            if not rental_empty(zid) or bs.get_business_manager_for_zone(zid) is not old:
                raise RuntimeError('Unit changed during registration')
            attempted.append((zid,old))
            # make_owner would replace every lease in the building. Use the
            # same per-zone operation as the game's Build/Buy callback.
            m=bs._make_owner(owner,kind,zid,telemetry_context=BusinessOriginTelemetryContext.BB,
                             from_load=False,business_data=None)
            if not m or m is not bs.get_business_manager_for_zone(zid) or m.owner_household_id!=owner or m.business_type!=kind:
                raise RuntimeError('EP15 new unit ownership not confirmed')
            m.on_zone_load()
            if m.is_open or not m.rent or not 0<m.rent<4294967295:raise RuntimeError('EP15 new unit rent invalid')
    except Exception:
        for zid,old in reversed(attempted):
            m=bs.get_business_manager_for_zone(zid)
            if m and m.owner_household_id==owner and m.business_type==kind:
                bs.remove_owner(zid,owner,kind if old is not None else BusinessType.INVALID)
            if old is not None and bs.get_business_manager_for_zone(zid) is None:bs.add_unowned_business(kind,zid)
        raise

def unit_reconcile(row,units,group):
    from business.business_enums import BusinessType
    bs=services.business_service()
    data=services.get_persistence_service()
    owner=row['owner']
    current=services.current_zone_id()
    if current in group or (row.get('lot') and unit_lot(current)==row['lot']):return 'здание на экране'
    if not unit_owner_ready(services.household_manager().get(owner)):return 'семья владельца недоступна'
    if len(units)<2:return 'нужны две отдельные квартиры'
    if any(not services.get_plex_service().is_zone_a_multi_unit(z) for z in units):return 'нет разметки EP15'
    if any(not rental_empty(z) for z in set(row['units'])-set(units) if data.get_zone_proto_buff(z) is not None):
        return 'прежний адрес занят'
    anchored=False
    missing=[]
    for zid in units:
        m=bs.get_business_manager_for_zone(zid)
        if m and (m.business_type!=BusinessType.RENTAL_UNIT or m.owner_household_id not in (None,owner)):
            return 'другой владелец или бизнес'
        if m and m.owner_household_id==owner:
            if m.is_open and rental_empty(zid):return 'проверка действующего договора'
            anchored=True
            continue
        if not rental_empty(zid) or (m and (m.is_open or m.due_rent or m.overdue_rent or m.paid_rent_awaiting_transfer)):
            return 'новая квартира занята или есть расчёты'
        try:cached=bs.get_cached_rental_unit_data(zid)
        except KeyError:cached=None
        if cached is not None:return 'есть незавершённый договор'
        desc=data.get_house_description_id(zid)
        rent=services.get_rent(desc) if desc else None
        if not rent or not 0<rent<4294967295:return 'ожидание ставки EP15'
        missing.append((zid,m))
    if not anchored:return 'игра не подтвердила владельца'
    reason=unit_venue(row,group,units)
    if reason:return reason
    if missing:unit_attach(owner,missing)
    row.update(units=units,detached=False,lot=unit_lot(units[0]),remodeled=True)
    row.pop('description',None)
    return 'квартир подтверждено — '+str(len(units))

def reconcile_buildings(state,groups):
    for row in state['buildings'].values():
        if not row.get('lot'):row['lot']=unit_lot(row['units'][0])
        matches=[(u,g) for u,g in groups if set(g).intersection(row['units']) or
                 (row['lot'] and any(unit_lot(z)==row['lot'] for z in u))]
        if len(matches)>1:
            row.update(layoutBlocked=True,layout='неоднозначный адрес')
            continue
        if not matches:continue
        units,group=matches[0]
        if units==row['units'] and not row.get('detached'):
            if row.pop('layoutBlocked',False):row['layout']='прежняя разметка сохранена'
            continue
        row['layoutBlocked']=True
        if any(r is not row and set(r['units']).intersection(group) for r in state['buildings'].values()):
            row['layout']='пересекающиеся записи'
            continue
        row['layout']=unit_reconcile(row,units,group)
        if row['units']==units and not row.get('detached'):row.pop('layoutBlocked',None)

def report_units(out):
    clock()
    if rental_service() is None:return out('Служба «Сдаётся!» недоступна')
    records=list(unit_records())
    if not records:return out('Купленных зданий пока нет')
    mgr=services.household_manager()
    for row in records[-6:]:
        status=row.get('layout') or ('нужна разметка комнат в режиме строительства' if row.get('detached') else 'арендное жильё')
        out('Владелец #{} | {}'.format(row['owner'],status))
        for zid in row['units']:
            m=services.business_service().get_business_manager_for_zone(zid)
            h=mgr.get_by_home_zone_id(zid)
            if not m or m.owner_household_id!=row['owner']:
                out('#{} | право владения не подтверждено'.format(zid))
                continue
            tenant='семья #'+str(h.id) if h else 'нет жильцов'
            count=row.get('applicants',{}).get(str(zid))
            if not h and count is not None:tenant+=' | на последней проверке подходило семей — '+str(count)
            out('#{} | {} | {} §/день | {}'.format(zid,tenant,m.rent,'договор активен' if m.is_open else 'без договора'))
