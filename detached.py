# A detached home uses one existing zone and one native EP15 RentalUnitManager.
# No fabricated plex IDs, subvenues, room boundaries or duplicate rent schedule.
def detached_offer(zid):
    from story_progression.story_progression_lot_selection import StoryProgressionLotSelection as Lots
    if not zid or zid==services.current_zone_id() or str(zid) in book.family.get('properties',{}):return
    if not rental_empty(zid):return
    if services.business_service().get_business_manager_for_zone(zid) is not None:return
    lot=property_lot(zid)
    if not lot or lot[1]:return
    if services.get_plex_service().get_plex_zones_in_group(zid):return
    data=services.get_persistence_service()
    desc=data.get_house_description_id(zid)
    if not desc:return
    beds=Lots.get_household_templates_and_bed_data(zid)
    if not beds or not beds[0]:return
    try:cached=services.business_service().get_cached_rental_unit_data(zid)
    except KeyError:cached=None
    if cached is not None:return
    price=furnished_price(zid)
    if price>0:return price,desc

def detached_candidates(state):
    from sims4.resources import Types
    from venues.venue_enums import VenueTypes
    data=services.get_persistence_service()
    venues=services.get_instance_manager(Types.VENUE)
    seen=set()
    for world in data.get_neighborhoods_proto_buf_gen():
        for lot in world.lots:
            zid=lot.zone_instance_id
            if not zid or zid in seen or unit_reserved(zid) or str(zid) in state['buildings']:continue
            seen.add(zid)
            if not lot.lot_template_id or any(o.household_id for o in lot.lot_owner):continue
            venue=venues.get(lot.venue_key)
            if not venue or venue.venue_type!=VenueTypes.RESIDENTIAL:continue
            offer=detached_offer(zid)
            if offer:yield offer[0],zid,offer[1]

def detached_purchase(h,zid,price,desc,retained=False,finance=None,appraisal=None):
    from business.business_enums import BusinessType
    bs=services.business_service()
    funds=h.funds
    before=funds.money
    charge=0 if retained else (finance['down'] if finance else price)
    if price<=0 or (not retained and (charge<=0 or before-charge<5000)):return False
    if not estate_home(h) or home_busy(h,not retained) or detached_offer(zid)!=(price if appraisal is None else appraisal,desc):return False
    kind=BusinessType.RENTAL_UNIT
    old=services.get_rent(desc)
    if old is None:return False
    changed=committed=False
    try:
        if set(bs.make_owner(h.id,kind,zid))!={zid}:raise RuntimeError('EP15 unexpected zones')
        unit=bs.get_business_manager_for_zone(zid)
        if not unit or unit.business_type!=kind or unit.owner_household_id!=h.id or unit.is_open:
            raise RuntimeError('EP15 house not registered')
        if unit.house_description_id!=desc or not rental_empty(zid):raise RuntimeError('EP15 house changed')
        unit.set_initial_rent()
        rate=unit.rent
        if not rate or not 0<rate<4294967295:return False
        if old!=rate:
            changed=True
            services.set_initial_unit_rent_prices(zid,[(zid,desc,rate)])
            if services.get_rent(desc)!=rate:return False
        unit.on_zone_load()
        if unit.is_open or unit.rent!=rate or not rental_empty(zid):return False
        if funds.money!=before or (charge and not funds.try_remove(charge,reason=funds.funds_transfer_loss_reason)):
            raise RuntimeError('EP15 house debit rejected')
        if funds.money!=before-charge:raise RuntimeError('EP15 house balance mismatch')
        committed=True
        return True
    finally:
        if not committed:
            m=bs.get_business_manager_for_zone(zid)
            if m and m.business_type==kind and m.owner_household_id==h.id:
                bs.remove_owner(zid,h.id,BusinessType.INVALID)
            if funds.money<before:funds.add(before-funds.money,reason=funds.funds_transfer_gain_reason)
            if changed and services.get_rent(desc)!=old:
                services.set_initial_unit_rent_prices(zid,[(zid,desc,old)])
                if services.get_rent(desc)!=old:raise RuntimeError('EP15 rent restore failed')
            if bs.get_business_manager_for_zone(zid) or funds.money!=before:
                raise RuntimeError('EP15 house rollback not confirmed')

def buy_detached(state,now,people):
    blocked=state.setdefault('houseRetry',{})
    for key,due in list(blocked.items()):
        if now>=due:blocked.pop(key)
    for price,zid,desc in sorted(detached_candidates(state)):
        if str(zid) in blocked:continue
        choice=portfolio_buyer(people,state,price,now)
        if not choice:
            state['status']='нет покупателя для свободного дома'
            continue
        buyer,note=choice
        record=dict(units=[zid],owner=buyer.id,price=price,acquired=now,
                    detached=True,description=desc,lot=unit_lot(zid))
        if note:record['finance']=note
        if not detached_purchase(buyer,zid,price,desc,finance=note):
            blocked[str(zid)]=now+7*DAY
            state['status']='игра не подтвердила ставку дома #{}'.format(zid)
            return
        state['buildings'][str(zid)]=record
        landlord_log(state,now,zid,'семья #{} | цена {} § | взнос {} §'.format(
            buyer.id,price,note['down'] if note else price))
        state.update(preferHouse=False,buy=now+7*DAY,status='целый дом #{} оформлен в аренду'.format(zid))
        return

def detached_ready(row):
    zid=row['units'][0]
    if zid==services.current_zone_id() or services.get_plex_service().is_zone_a_plex(zid):return False
    if str(zid) in book.family.get('properties',{}):return False
    data=services.get_persistence_service()
    if data.get_house_description_id(zid)!=row['description']:return False
    from sims4.resources import Types
    from venues.venue_enums import VenueTypes
    area=data.get_neighborhood_proto_buf_from_zone_id(zid)
    if area:
        for lot in area.lots:
            if lot.zone_instance_id!=zid:continue
            venue=services.get_instance_manager(Types.VENUE).get(lot.venue_key)
            if not venue or venue.venue_type!=VenueTypes.RESIDENTIAL:return False
            return not any(o.household_id and o.household_id!=row['owner'] for o in lot.lot_owner)
    return False

# Earlier builds short-circuit both bill items based on apartment type alone.
def detached_contract(bills):
    try:
        h=bills._household
        zid=h.home_zone_id
        row=book.family.get('ep15',{}).get('buildings',{}).get(str(zid))
        if not row or not row.get('detached') or h.id==row['owner']:return
        if book.session is not services.sim_info_manager():return
        from business.business_enums import BusinessType
        m=services.business_service().get_business_manager_for_zone(zid)
        if (m and m.business_type==BusinessType.RENTAL_UNIT and m.owner_household_id==row['owner']
                and m.house_description_id==row['description'] and m.is_unit_occupied()
                and services.household_manager().get_by_home_zone_id(zid) is h):return m
    except Exception:return

def install_detached_bills(cls):
    if hasattr(cls,'_is_rr_tenant_household') or getattr(cls,'_ts2single',False):return
    rent=cls._get_rent_cost
    taxes=cls._get_property_taxes
    def lease_cost(self):
        unit=detached_contract(self)
        if unit is not None:return unit.get_currently_owed_rent()
        return rent(self)
    def lease_taxes(self):
        if detached_contract(self) is not None:return 0
        return taxes(self)
    cls._get_rent_cost=lease_cost
    cls._get_property_taxes=lease_taxes
    cls._ts2single=True
