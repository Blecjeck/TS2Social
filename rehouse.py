# A household enters this queue only after losing its address in an eviction.
def rehousing_enabled():
    market=book.family.get('ep15',{})
    return (enabled and changes_enabled and family_enabled and
            book.session is services.sim_info_manager() and book.status in ('new','loaded','saved')
            and not market.get('paused') and not market.get('failure')
            and not book.family.get('landlords',{}).get('paused'))

def queue_evicted(h,zid,now):
    if not zid or not estate_home(h) or h.home_zone_id or not rehousing_enabled():return
    if services.household_manager().get_by_home_zone_id(zid) is h:return
    state=book.family.setdefault('landlords',{})
    queue=state.setdefault('search',{})
    key=str(h.id)
    if key in queue and queue[key]['old']==zid:return
    queue[key]=dict(old=zid,since=now,next=now,reason='поиск жилья')
    book.family['stamp']=now

def install_rehousing():
    from multi_unit.multi_unit_ownership_service import MultiUnitOwnershipService as Service
    original=Service.evict_tenant
    def observe(self,*args,**kwargs):
        h=None
        try:
            lease_break=args[2] if len(args)>2 else kwargs.get('lease_break',False)
            if not lease_break and rehousing_enabled():
                h=services.household_manager().get(args[0] if args else kwargs.get('tenant_hh_id'))
                zid=h.home_zone_id if h else 0
        except Exception:h=None
        result=original(self,*args,**kwargs)
        try:
            if h and zid:queue_evicted(h,zid,int(services.time_service().sim_now.absolute_minutes()))
        except Exception as exc:error(exc)
        return result
    Service.evict_tenant=observe

def search_ready(h):
    return (estate_home(h) and not getattr(h,'is_dependent_household',False) and not home_busy(h)
            and str(h.id) not in book.family.get('adoptPending',{})
            and not any(h.id in j['homes'] for j in book.family.get('housing',{}).values()))

def search_flats(now,state):
    from business.business_enums import BusinessType
    bs=services.business_service()
    mgr=services.household_manager()
    for units,group in rental_groups():
        if any(r.get('layoutBlocked') and set(group).intersection(r['units']) for r in unit_records()):continue
        for zid in units:
            if state.get('units',{}).get(str(zid),{}).get('hold',0)>now:continue
            m=bs.get_business_manager_for_zone(zid)
            if not m or m.business_type!=BusinessType.RENTAL_UNIT or m.is_open:continue
            if not m.rent or not 0<m.rent<4294967295 or m.overdue_rent or m.due_rent:continue
            owner=mgr.get(m.owner_household_id) if m.owner_household_id else None
            if not unit_owner_ready(owner) or not rental_empty(zid):continue
            yield int(m.rent),zid,owner,m

def search_relatives(h,members):
    best=None
    for p in members:
        if not p.is_human:continue
        for rank,ids in enumerate(relatives(p)):
            for sid in ids:
                q=estate_person(sid)
                if not q or not estate_live(q) or not grown(q):continue
                dst=q.household
                if dst is h or not dst.home_zone_id or dst.free_slot_count<len(members):continue
                if dst.funds.money+h.funds.money>dst.funds.MAX_FUNDS:continue
                if not search_ready(dst) or not story_allow('in',q):continue
                bond=p.relationship_tracker.get_relationship_score(sid) or 0
                if bond<0:continue
                key=(bond,-rank,dst.free_slot_count,-sid)
                if not best or key>best[0]:best=key,q
    if best:return best[1]

def find_address(h,row,flats,now):
    from story_progression.story_progression_lot_selection import StoryProgressionLotSelection as Lots
    members=list(h.sim_info_gen())
    adult=next((p for p in members if grown(p) and estate_live(p)),None)
    row['reason']='семья занята или въезд запрещён'
    if not adult or not search_ready(h) or not story_allow('in',adult):return
    limit=max(0,(h.funds.money-1000)//14)
    row['reason']='лимит {} §/день, нет подходящей квартиры или родных'.format(limit)
    if limit and h.available_to_populate_zone():
        for rent,zid,owner,m in flats:
            if rent>limit:break
            if zid==row['old'] or owner is h or m.is_open or m.rent!=rent:continue
            if not rental_empty(zid) or m.owner_household_id!=owner.id:continue
            beds=Lots.get_household_templates_and_bed_data(zid)
            if not beds or (Lots.get_household_weight(h,*beds) or 0)<=0:continue
            if h.home_zone_id or services.business_service().get_business_manager_for_zone(zid) is not m:return
            start_ep15_lease(h,zid,owner,m,True)
            return 'сняла квартиру #{} за {} §/день'.format(zid,rent)
    if not empty_inventory(h):
        row['reason']+=' | объединение отложено из-за багажа семьи'
        return
    host=search_relatives(h,members)
    if host and not h.home_zone_id:
        target=host.household_id
        relocate(members,host,h.funds.money,False)
        return 'переехала к родным в семью #{}'.format(target)

def process_rehousing(now):
    state=book.family.get('landlords',{})
    queue=state.get('search',{})
    if not queue or not rehousing_enabled() or rental_service() is None:return
    stories=services.get_story_progression_service()
    if not stories or not stories.story_progression_enabled:return
    flats=None
    for key,row in sorted(queue.items(),key=lambda item:item[1]['since']):
        if now<row['next']:continue
        row['next']=now+DAY
        book.family['stamp']=now
        try:
            h=services.household_manager().get(int(key))
            if not estate_home(h) or h.home_zone_id:
                del queue[key]
                continue
            if flats is None:flats=sorted(search_flats(now,state),key=lambda x:x[:2])
            result=find_address(h,row,flats,now)
            if result:
                del queue[key]
                landlord_log(state,now,row['old'],'семья #{} {}'.format(key,result))
        except Exception as exc:
            row['reason']='ошибка '+type(exc).__name__
            landlord_log(state,now,row['old'],'семья #{} | {}'.format(key,row['reason']))
            error(exc)
