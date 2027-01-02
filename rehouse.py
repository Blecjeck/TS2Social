# Keep eviction claims separate from daily searches by households with no prior address.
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

def search_ready(h,allow_retained=False,allow_shared=False):
    return (estate_home(h) and (allow_shared or str(h.id) not in shared_contracts()) and not getattr(h,'is_dependent_household',False) and not home_busy(h,allow_retained)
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

def address_budget(h):
    weekly=buyout_weekly(h)
    for r in unit_records():
        if r.get('finance'):weekly+=share_weekly(r,h)
    return max(0,(h.funds.money-1000-2*weekly)//14)

def search_relatives(h,members,avoid=None):
    best=None
    for p in members:
        if not p.is_human:continue
        for rank,ids in enumerate(relatives(p)):
            for sid in ids:
                q=estate_person(sid)
                if not q or not estate_live(q) or not grown(q):continue
                dst=q.household
                if str(dst.id) in book.family.get('landlords',{}).get('guests',{}):continue
                if dst.id==avoid or dst is h or not dst.home_zone_id or dst.free_slot_count<len(members):continue
                if dst.funds.money+h.funds.money>dst.funds.MAX_FUNDS:continue
                if not search_ready(dst) or not story_allow('in',q):continue
                loan=book.family.get('mortgage',{}).get('loans',{}).get(str(dst.id))
                if loan and (loan.get('auction') or loan.get('vacated')):continue
                unit=services.business_service().get_business_manager_for_zone(dst.home_zone_id)
                if unit and getattr(unit,'overdue_rent',0):continue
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
    if not adult or not search_ready(h,True) or not story_allow('in',adult):return
    limit=address_budget(h)
    row['reason']='лимит {} §/день, нет подходящей квартиры или родных'.format(limit)
    size=sum(p.is_human for p in members)
    if limit and h.available_to_populate_zone():
        for rent,zid,owner,m in flats:
            if rent>limit:break
            if zid==row['old'] or owner is h or m.is_open or m.rent!=rent:continue
            if not rental_empty(zid) or m.owner_household_id!=owner.id:continue
            if any(zid in r['units'] and h in share_homes(r).values() for r in unit_records()):continue
            beds=Lots.get_household_templates_and_bed_data(zid)
            if not beds or not beds[0] or beds[0]<size or (Lots.get_household_weight(h,*beds) or 0)<=0:continue
            if not unit_owner_ready(owner) or m.due_rent or m.overdue_rent or m.paid_rent_awaiting_transfer:continue
            if h.home_zone_id or services.business_service().get_business_manager_for_zone(zid) is not m:return
            start_ep15_lease(h,zid,owner,m,True)
            row['destination']=zid
            return 'сняла квартиру #{} за {} §/день'.format(zid,rent)
    if home_busy(h) or not story_allow('out',adult):return
    if not empty_inventory(h):
        row['reason']+=' | объединение отложено из-за багажа семьи'
        return
    host=search_relatives(h,members,row.get('avoidHost'))
    if host and not h.home_zone_id:
        target=host.household_id
        guests=dict(ids=[p.sim_id for p in members],old=row['old'],saved=h.funds.money,
                    reserve=max(1000,host.household.funds.money),next=now+3*DAY,
                    reason='обустройство у родных')
        dst=host.household
        balance=dst.funds.money
        row['destination']=dst.home_zone_id
        try:
            relocate(members,host,guests['saved'],False)
        finally:
            # A notification can fail after membership and funds have committed.
            if all(p.household_id==target for p in members) and dst.funds.money==balance+guests['saved']:
                guests['family']=guest_family(dst)
                book.family['landlords'].setdefault('guests',{})[str(target)]=guests
        row['hosted']=True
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
            if awaiting_home_auction(key,now):
                row['reason']='ожидание итогов аукциона'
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

def process_address_search(now,people):
    # Run after evictions, ordinary purchases and moves by existing guests.
    if not rehousing_enabled() or rental_service() is None:return
    state=book.family.setdefault('landlords',{})
    if now<state.get('addressNext',0):return
    stories=services.get_story_progression_service()
    if not stories or not stories.story_progression_enabled:return
    state['addressNext']=now+DAY
    book.family['stamp']=now
    homes={}
    for p in people:
        if not p or not p.household or p.household.home_zone_id or not p.is_npc:continue
        if grown(p):homes[p.household_id]=p.household
    # Rotate first choice of the cheapest units between daily passes.
    ids=sorted(homes)
    if ids:
        offset=(now//DAY)%len(ids)
        ids=ids[offset:]+ids[:offset]
    flats=None
    summary=dict(day=now//DAY+1,checked=0,rented=0,hosted=0,waiting=0,errors=0)
    state['addressSummary']=summary
    for hid in ids:
        h=homes[hid]
        key=str(hid)
        try:
            if h.home_zone_id or key in state.get('search',{}) or key in state.get('guests',{}):continue
            if key in book.family.get('mortgage',{}).get('loans',{}) or awaiting_home_auction(key,now):continue
            if not search_ready(h,True):continue
            if flats is None:flats=sorted(search_flats(now,state),key=lambda x:x[:2])
            summary['checked']+=1
            row=dict(old=0)
            result=find_address(h,row,flats,now)
            if not result:
                summary['waiting']+=1
                continue
            summary['hosted' if row.get('hosted') else 'rented']+=1
            book.family.get('homebuy',{}).get('plans',{}).pop(key,None)
            landlord_log(state,now,row['destination'],'семья #{} без адреса | {}'.format(key,result))
        except Exception as exc:
            summary['errors']+=1
            landlord_log(state,now,0,'поиск жилья #{} | {}'.format(key,type(exc).__name__))
            error(exc)

def guest_family(h):
    return sorted([[p.sim_id,getattr(p,'spouse_sim_id',0) or 0] for p in h.sim_info_gen()])

def save_guest_income(info,gained):
    shared=shared_contracts().get(str(info.household_id))
    if shared:
        for i,ids in enumerate(shared_groups(shared)):
            if info.sim_id in ids:
                shared['cash'][i]+=int(gained)
                break
        return
    state=book.family.get('landlords',{})
    row=state.get('guests',{}).get(str(info.household_id))
    if row and info.sim_id in row['ids'] and not state.get('stay') and rehousing_enabled():
        # The wage is already in household funds. Only record a claim on it.
        row['saved']+=int(gained)//2

def guest_move(h,row,flats):
    from story_progression.story_progression_lot_selection import StoryProgressionLotSelection as Lots
    ids=set(row['ids'])
    people=list(h.sim_info_gen())
    group=[p for p in people if p.sim_id in ids]
    adult=next((p for p in group if grown(p) and estate_live(p)),None)
    if not adult or not any(grown(p) and estate_live(p) for p in people if p.sim_id not in ids):
        return 'нет взрослого в одной из семей'
    if not search_ready(h):return 'семья занята'
    reason=move_permission(adult,None,True)
    if reason:return reason
    amount=min(row['saved'],h.funds.money-row['reserve'])
    limit=(amount-1000)//14
    if limit<1:return 'недостаточно свободных денег'
    rejected=row.setdefault('rejected',[])
    for rent,zid,owner,m in flats:
        if rent>limit:break
        if zid in rejected:continue
        if owner is h or zid==row['old'] or m.is_open or m.rent!=rent:continue
        if not rental_empty(zid) or m.owner_household_id!=owner.id:continue
        beds=Lots.get_household_templates_and_bed_data(zid)
        if not beds or not beds[0] or beds[0]<sum(p.is_human for p in group):continue
        def sign(dst):
            if not story_allow('in',adult) or (Lots.get_household_weight(dst,*beds) or 0)<=0:
                rejected.append(zid)
                raise ValueError('household not eligible')
            if (m.is_open or m.rent!=rent or not rental_empty(zid) or m.owner_household_id!=owner.id
                    or services.business_service().get_business_manager_for_zone(zid) is not m):
                raise RuntimeError('rental changed')
            start_ep15_lease(dst,zid,owner,m,True)
        group.sort(key=lambda p:p is not adult)
        relocate(group,None,amount,True,lease=sign)
        return (zid,rent,amount)
    row['rejected']=[]
    return 'нет квартиры до {} §/день'.format(limit)

def guest_vacant_home(h,row,offers,now):
    if book.family.get('homebuy',{}).get('paused'):return False
    candidate=guest_bid_plan(h,row,None,now)
    if not candidate:return False
    return split_vacant_home(h,candidate[1][2],offers,now)

def split_vacant_home(h,budget,offers,now):
    from story_progression.story_progression_lot_selection import StoryProgressionLotSelection as Lots
    if book.family.get('homebuy',{}).get('paused'):return False
    size=sum(p.is_human for p in budget['guests'])
    if not offers:
        buildings=book.family.get('ep15',{}).get('buildings',{})
        offers.append(sorted(detached_candidates(dict(buildings=buildings))))
    for price,zid,desc in offers[0]:
        if price>budget['saved']*5:break
        beds=Lots.get_household_templates_and_bed_data(zid)
        if not beds or not beds[0] or beds[0]<size:continue
        if unit_reserved(zid) or detached_offer(zid)!=(price,desc):continue
        loan=mortgage_offer(None,None,price,budget,zid,now)
        if price>budget['saved'] and not loan:break
        def buy(dst):
            if dst.home_zone_id or not search_ready(dst) or unit_reserved(zid):return False
            if detached_offer(zid)!=(price,desc):return False
            target=dst.funds.money-(loan['down'] if loan else price)
            if target<budget['reserve']:return False
            market_balance(dst,target)
            dst.move_into_zone(zid)
            if not mortgage_title(dst,zid) or dst.funds.money!=target:
                raise RuntimeError('guest home title or balance')
            if loan:mortgage_open(dst,loan,now)
            return True
        if budget.get('neighbor'):return shared_move(h,budget,zid,price,loan,now,buy)
        return guest_purchase(h,budget,zid,price,loan,now,buy)
    return False

def process_guest_moves(now):
    state=book.family.get('landlords',{})
    guests=state.get('guests',{})
    if not guests or state.get('stay') or not rehousing_enabled() or rental_service() is None:return
    stories=services.get_story_progression_service()
    if not stories or not stories.story_progression_enabled:return
    flats=None
    offers=[]
    for key,row in list(guests.items()):
        if now<row['next']:continue
        row['next']=now+DAY
        book.family['stamp']=now
        try:
            h=services.household_manager().get(int(key))
            if not estate_home(h) or not h.home_zone_id or guest_family(h)!=row['family']:
                del guests[key]
                landlord_log(state,now,row['old'],'выезд отменён | семья #{} изменилась'.format(key))
                continue
            if awaiting_home_auction(key,now):
                row['reason']='лидируют на аукционе, ждут итогов'
                continue
            if not book.family.get('resale',{}).get('failure'):
                if guest_vacant_home(h,row,offers,now):continue
                if book.family.get('resale',{}).get('failure'):return
            if flats is None:flats=sorted(search_flats(now,state),key=lambda x:x[:2])
            result=guest_move(h,row,flats)
            if isinstance(result,str):
                row['reason']=result
                continue
            zid,rent,amount=result
            del guests[key]
            landlord_log(state,now,zid,'от родных #{} | бюджет {} § | аренда {} §/день'.format(key,amount,rent))
        except Exception as exc:
            row['reason']='переезд не подтверждён | '+type(exc).__name__
            landlord_log(state,now,row['old'],row['reason'])
            error(exc)
