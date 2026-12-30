# One native EP15 lease, two original groups. Never take a second payment.
def shared_contracts():
    return book.family.get('landlords',{}).get('shared',{})

def shared_balance(row,total):
    # Unknown changes to the household wallet are common income/expenses.
    delta=total-sum(row['cash'])
    left=max(0,min(total,row['cash'][0]+delta//2))
    return left,total-left

def shared_payment(m,amount):
    if not amount or book.session is not services.sim_info_manager() or book.status not in ('new','saved','loaded'):return
    h=services.household_manager().get_by_home_zone_id(m.business_zone_id)
    if not estate_home(h):return
    row=shared_contracts().get(str(h.id))
    if not row or row['zone']!=m.business_zone_id or guest_family(h)!=row['family']:return
    # Only the continuing tenant covers days billed before the new arrival.
    prior=min(amount,row.get('prior',0))
    row['prior']=row.get('prior',0)-prior
    left=prior+(amount-prior)//2
    if (amount-prior)%2:
        left+=row['odd']
        row['odd']=1-row['odd']
    for i,part in enumerate((left,amount-left)):
        row['paid'][i]+=part
        row['cash'][i]-=part
    now=int(services.time_service().sim_now.absolute_minutes())
    book.family['stamp']=now
    landlord_log(book.family['landlords'],now,row['zone'],'совместная аренда | платёж {} § = {} + {} §'.format(amount,left,amount-left))

def install_shared_rent():
    from multi_unit.rental_unit_manager import RentalUnitManager as Unit
    bill=getattr(Unit,'make_rent_due',None)
    if bill:
        def issue(m,*args,**kwargs):
            result=bill(m,*args,**kwargs)
            try:
                if book.session is not services.sim_info_manager() or book.status not in ('new','saved','loaded'):return result
                h=services.household_manager().get_by_home_zone_id(m.business_zone_id)
                row=shared_contracts().get(str(h.id)) if h else None
                if row and row.get('firstBill') and row['zone']==m.business_zone_id and m.due_rent:
                    now=int(services.time_service().sim_now.absolute_minutes())
                    days=max(0,now//DAY-row['since']//DAY)
                    row['prior']=max(0,int(m.due_rent)-days*int(m.rent))
                    row.pop('firstBill',None)
                    book.family['stamp']=now
            except Exception as exc:error(exc)
            return result
        Unit.make_rent_due=issue
    def wrap(original):
        def paid(m,*args,**kwargs):
            try:before=int((m.due_rent or 0)+(m.overdue_rent or 0))
            except Exception:before=0
            result=original(m,*args,**kwargs)
            try:
                after=int((m.due_rent or 0)+(m.overdue_rent or 0))
                if before>after:shared_payment(m,before-after)
            except Exception as exc:error(exc)
            return result
        return paid
    for name in ('pay_rent_as_tenant','handle_tenant_paid_rent_event'):
        fn=getattr(Unit,name,None)
        if fn:setattr(Unit,name,wrap(fn))

def shared_vacancy(h,row,now):
    if not estate_home(h) or h.home_zone_id!=row['zone']:return
    # Recognize only one intact original group remaining at the same address.
    second=set(row['second'])
    original={sid for sid,spouse in row['family']}
    family=guest_family(h)
    ids={sid for sid,spouse in family}
    if not ids or ids not in (second,original-second):return
    if family!=[pair for pair in row['family'] if pair[0] in ids]:return
    departed=original-ids
    if not departed:return
    for sid in departed:
        p=estate_person(sid)
        if not p or getattr(p,'is_dead',False) or p.household_id==h.id:return
    state=book.family.setdefault('landlords',{})
    state.setdefault('vacancies',{})[str(h.id)]=dict(zone=h.home_zone_id,family=family,
        departed=sorted(departed),since=now,next=now+DAY,status='поиск со следующего дня')
    book.family['stamp']=now
    landlord_log(state,now,h.home_zone_id,'семья #{} ищет новых соседей'.format(h.id))

def review_shared(now):
    if not rehousing_enabled():return
    stories=services.get_story_progression_service()
    if not stories or not stories.story_progression_enabled:return
    contracts=shared_contracts()
    for key,row in list(contracts.items()):
        try:
            h=services.household_manager().get(int(key))
            if not h or guest_family(h)!=row['family'] or (h.home_zone_id and h.home_zone_id!=row['zone']):
                del contracts[key]
                withdraw_shared_bids(key)
                book.family['stamp']=now
                if h:shared_vacancy(h,row,now)
                if key not in book.family['landlords'].get('vacancies',{}):
                    landlord_log(book.family['landlords'],now,row['zone'],'состав или адрес изменился, раздел отменён')
                continue
            if h.home_zone_id or not estate_home(h) or home_busy(h):continue
            group=[p for p in h.sim_info_gen() if p.sim_id in row['second']]
            adult=next((p for p in group if grown(p) and estate_live(p)),None)
            if not adult or move_permission(adult,None,True):continue
            if not any(grown(p) and estate_live(p) for p in h.sim_info_gen() if p not in group):continue
            if any(h.id in job['homes'] for job in book.family.get('housing',{}).values()):continue
            group.sort(key=lambda p:p is not adult)
            left,right=shared_balance(row,h.funds.money)
            # Do not let relocate allocate a free house after an eviction.
            relocate(group,None,right,True,lease=lambda dst:None)
            del contracts[key]
            withdraw_shared_bids(key)
            queue_evicted(h,row['zone'],now)
            queue_evicted(adult.household,row['zone'],now)
            landlord_log(book.family['landlords'],now,row['zone'],'после выезда разъехались | остатки {} и {} §'.format(left,right))
        except Exception as exc:error(exc)

def shared_join(a,b,flat,beds,now,state,existing=False):
    from story_progression.story_progression_lot_selection import StoryProgressionLotSelection as Lots
    rent,zid,owner,m=flat
    host,src=a.household,b.household
    first,second=list(host.sim_info_gen()),list(src.sim_info_gen())
    if host.free_slot_count<len(second) or not empty_inventory(src):return False
    if (host.home_zone_id or 0)!=(zid if existing else 0):return False
    if src.home_zone_id or not search_ready(host) or not search_ready(src):return False
    if not story_allow('out',b) or not story_allow('in',a):return False
    cash=[host.funds.money,src.funds.money]
    if sum(cash)>host.funds.MAX_FUNDS:return False
    key,other=str(host.id),str(src.id)
    row=dict(zone=zid,rent=rent,second=[p.sim_id for p in second],cash=cash,paid=[0,0],odd=0,
             names=[display_name(a),display_name(b)],since=now)
    validated=False
    def sign(dst):
        nonlocal validated
        if existing:
            if not shared_lease_valid(dst,row) or m.rent!=rent or m.owner_household_id!=owner.id:
                raise RuntimeError('existing lease changed')
            if services.business_service().get_business_manager_for_zone(zid) is not m or not unit_owner_ready(owner):
                raise RuntimeError('existing owner changed')
            if sorted(s.sim_id for s in dst.sim_info_gen())!=sorted(s.sim_id for s in first+second):
                raise RuntimeError('replacement group changed')
            validated=True
            return
        if not story_allow('in',a) or not dst.available_to_populate_zone() or (Lots.get_household_weight(dst,*beds) or 0)<=0:
            raise ValueError('shared household cannot move')
        if not rental_empty(zid) or m.is_open or m.rent!=rent or m.owner_household_id!=owner.id:
            raise RuntimeError('shared unit changed')
        if m.due_rent or m.overdue_rent or m.paid_rent_awaiting_transfer:raise RuntimeError('rent pending')
        if services.business_service().get_business_manager_for_zone(zid) is not m or not unit_owner_ready(owner):
            raise RuntimeError('shared owner changed')
        start_ep15_lease(dst,zid,owner,m,True)
    try:
        if existing:
            row['firstBill']=True
            relocate(second,a,cash[1],False,validate=sign)
        else:relocate(second,a,cash[1],False,lease=sign)
    finally:
        if (not existing or validated) and host.home_zone_id==zid and all(p.household_id==host.id for p in first+second):
            row['family']=guest_family(host)
            state.setdefault('shared',{})[key]=row
            if existing:
                request=state['vacancies'].pop(key,{})
                field='lastSolo' if request.get('solo') else 'lastRefill'
                state[field]='квартира #{} | {} и {} | по {} §/нед.'.format(zid,*row['names'],rent*7/2)
                landlord_log(state,now,zid,'новые соседи | '+state[field])
            for k in (key,other):
                state.get('search',{}).pop(k,None)
                book.family.get('homebuy',{}).get('plans',{}).pop(k,None)
            landlord_log(state,now,zid,'{} и {} | совместная аренда {} §/день'.format(*row['names'],rent))
    return key in shared_contracts()

# Discover existing leases as part of the daily landlord pass, including
# apartments rented before the mod was installed. Pets stay with their owner.
def solo_search(h,m,now,state):
    from story_progression.story_progression_lot_selection import StoryProgressionLotSelection as Lots
    key=str(h.id)
    if state.get('noShared') or state.get('noSolo'):return
    if key in shared_contracts() or key in state.get('guests',{}) or key in state.get('vacancies',{}):return
    zid=m.business_zone_id
    if h.home_zone_id!=zid or zid==services.current_zone_id() or h.free_slot_count<1:return
    if sum(p.is_human for p in h.sim_info_gen())!=1:return
    if not m.rent or not 0<m.rent<4294967295 or not search_ready(h):return
    if key in book.family.get('mortgage',{}).get('loans',{}) or awaiting_home_auction(key,now):return
    if any(h in share_homes(r).values() for r in unit_records()) or any(buyout_notes(h)):return
    beds=Lots.get_household_templates_and_bed_data(zid)
    if not beds or not beds[0] or beds[0]<2:return
    state.setdefault('vacancies',{})[key]=dict(solo=True,zone=zid,family=guest_family(h),
        departed=[],since=now,next=now,status='поиск соседа')
    book.family['stamp']=now

def replacement_candidates(host,adult,row,people,now,state,spaces,rent):
    excluded=set(row['departed'])
    loans=book.family.get('mortgage',{}).get('loans',{})
    ranked={}
    for p in people:
        if not p or not p.household or p.household.home_zone_id or not grown(p) or not estate_live(p):continue
        src=p.household
        key=str(src.id)
        if key in loans or key in state.get('guests',{}) or awaiting_home_auction(key,now):continue
        if src.funds.money<1000+7*rent or src.funds.money+host.funds.money>host.funds.MAX_FUNDS:continue
        queued=state.get('search',{}).get(key)
        if queued and queued['old']==row['zone']:continue
        members=list(src.sim_info_gen())
        if len(members)>host.free_slot_count or sum(s.is_human for s in members)>spaces:continue
        if any(s.sim_id in excluded for s in members):continue
        if not search_ready(src) or not src.available_to_populate_zone():continue
        if any(src in share_homes(r).values() for r in unit_records()) or any(buyout_notes(src)):continue
        if not story_allow('in',p) or not story_allow('out',p):continue
        bond=min(adult.relationship_tracker.get_relationship_score(p.sim_id) or 0,
                 p.relationship_tracker.get_relationship_score(adult.sim_id) or 0)
        if bond<0:continue
        rank=(bond,queued is not None,-p.sim_id)
        if key not in ranked or rank>ranked[key][0]:ranked[key]=(rank,p)
    return [p for _,p in sorted(ranked.values(),key=lambda pair:pair[0],reverse=True)]

def refill_shared(now,people):
    from story_progression.story_progression_lot_selection import StoryProgressionLotSelection as Lots
    state=book.family.get('landlords',{})
    waiting=state.get('vacancies',{})
    if not waiting or not rehousing_enabled() or rental_service() is None:return
    stories=services.get_story_progression_service()
    if not stories or not stories.story_progression_enabled:return
    mgr=services.household_manager()
    applicants=None
    for key,row in sorted(waiting.items(),key=lambda pair:(bool(pair[1].get('solo')),pair[1]['since'])):
        try:
            h=mgr.get(int(key))
            zid=row['zone']
            if (not h or h.home_zone_id!=zid or key in shared_contracts()
                    or key in state.get('guests',{}) or guest_family(h)!=row['family']):
                waiting.pop(key,None)
                book.family['stamp']=now
                continue
            paused=state.get('noSolo') if row.get('solo') else state.get('noRefill')
            if state.get('noShared') or paused or now<row['next']:continue
            if not estate_home(h):
                waiting.pop(key,None)
                book.family['stamp']=now
                continue
            book.family['stamp']=now
            row['next']=now+DAY
            row['status']='ожидание расчёта по аренде или разрешения на переезд'
            if not search_ready(h) or awaiting_home_auction(key,now):continue
            if row.get('solo'):
                purchase=book.family.get('homebuy',{})
                plan=purchase.get('plans',{}).get(key,{})
                if not purchase.get('paused') and plan.get('old')==zid and plan.get('ready'):
                    row['status']='ожидание покупки собственного дома'
                    continue
            if key in book.family.get('mortgage',{}).get('loans',{}):continue
            if any(h in share_homes(r).values() for r in unit_records()) or any(buyout_notes(h)):continue
            if any(r.get('layoutBlocked') and zid in r['units'] for r in unit_records()):continue
            if not shared_lease_valid(h,row):continue
            unit=services.business_service().get_business_manager_for_zone(zid)
            owner=mgr.get(unit.owner_household_id)
            if not unit_owner_ready(owner):continue
            rent=int(unit.rent)
            if h.funds.money<1000+7*rent:
                row['status']='не хватает на половину аренды и резерв'
                continue
            members=list(h.sim_info_gen())
            adult=next((p for p in members if grown(p) and estate_live(p) and story_allow('in',p)),None)
            if not adult:continue
            beds=Lots.get_household_templates_and_bed_data(zid)
            spaces=(beds[0] if beds and beds[0] else 0)-sum(p.is_human for p in members)
            if spaces<1 or h.free_slot_count<1:
                row['status']='нет места для подселения'
                continue
            row['status']='нет подходящих кандидатов'
            if applicants is None:
                applicants=[p for p in people if p and p.household and not p.household.home_zone_id and grown(p)]
            for p in replacement_candidates(h,adult,row,applicants,now,state,spaces,rent):
                if shared_join(adult,p,(rent,zid,owner,unit),beds,now,state,existing=True):break
        except Exception as exc:
            row['status']='подселение не подтверждено | '+type(exc).__name__
            error(exc)

def process_shared(now,people):
    from story_progression.story_progression_lot_selection import StoryProgressionLotSelection as Lots
    if not rehousing_enabled() or rental_service() is None:return
    state=book.family.setdefault('landlords',{})
    if state.get('noShared') or now<state.get('sharedNext',0):return
    stories=services.get_story_progression_service()
    if not stories or not stories.story_progression_enabled:return
    state['sharedNext']=now+DAY
    book.family['stamp']=now
    flats=[]
    for flat in sorted(search_flats(now,state),key=lambda x:x[:2]):
        rent,zid,owner,m=flat
        if m.paid_rent_awaiting_transfer:continue
        beds=Lots.get_household_templates_and_bed_data(zid)
        if beds and beds[0]:flats.append((flat,beds))
    if not flats:return
    pool={}
    solo=set()
    for p in people:
        if not p or not p.household or p.household.home_zone_id or not grown(p) or not estate_live(p):continue
        h=p.household
        key=str(h.id)
        if key in pool or key in solo or key in state.get('guests',{}):continue
        if key in book.family.get('mortgage',{}).get('loans',{}) or awaiting_home_auction(key,now):continue
        if not search_ready(h) or not h.available_to_populate_zone() or not story_allow('in',p):continue
        if any(h in share_homes(r).values() for r in unit_records()) or any(buyout_notes(h)):continue
        size=sum(s.is_human for s in h.sim_info_gen())
        old=state.get('search',{}).get(key,{}).get('old')
        for (rent,zid,owner,m),beds in flats:
            if rent*14+1000>h.funds.money:break
            if zid!=old and beds[0]>=size and (Lots.get_household_weight(h,*beds) or 0)>0:
                solo.add(key)
                break
        if key not in solo:pool[key]=(p,size,old)
    for flat,beds in flats:
        rent,zid,owner,m=flat
        if len(pool)<2:break
        if beds[0]<2 or m.is_open or not rental_empty(zid):continue
        options=[v for v in pool.values() if v[2]!=zid and v[1]<beds[0] and v[0].household.funds.money>=1000+7*rent]
        options.sort(key=lambda v:(str(v[0].household_id) not in state.get('search',{}),v[0].sim_id))
        for i,(a,size,_) in enumerate(options):
            matches=[]
            for b,n,_ in options[i+1:]:
                if size+n>beds[0]:continue
                bond=min(a.relationship_tracker.get_relationship_score(b.sim_id) or 0,
                         b.relationship_tracker.get_relationship_score(a.sim_id) or 0)
                if bond>=0:matches.append((bond,b))
            joined=False
            for _,b in sorted(matches,key=lambda x:-x[0]):
                keys=str(a.household_id),str(b.household_id)
                try:
                    joined=shared_join(a,b,flat,beds,now,state) or shared_join(b,a,flat,beds,now,state)
                except Exception as exc:
                    error(exc)
                    return
                if joined:
                    for key in keys:pool.pop(key,None)
                    break
            if joined:break

def shared_lease_valid(h,row):
    zid=row['zone']
    if not h or h.home_zone_id!=zid or zid==services.current_zone_id():return False
    if services.household_manager().get_by_home_zone_id(zid) is not h:return False
    m=services.business_service().get_business_manager_for_zone(zid)
    return bool(m and m.is_open and m.is_unit_occupied() and m.rent and 0<m.rent<4294967295
                and not m.due_rent and not m.overdue_rent and not m.paid_rent_awaiting_transfer
                and rental_service().get_property_owner_household_id(zid)==m.owner_household_id)

def shared_exit_plans(h,now,auction_zone=None):
    if not h or not rehousing_enabled() or rental_service() is None:return
    key=str(h.id)
    row=shared_contracts().get(key)
    if not row or now<max(row['since']+7*DAY,row.get('retryMove',0)) or row.get('blocked'):return
    if book.family['landlords'].get('noExit') or not search_ready(h,allow_shared=True):return
    leader=shared_leader(key,now)
    if leader and leader[0]!=auction_zone:return
    if guest_family(h)!=row['family'] or not shared_lease_valid(h,row):return
    if any(r.get('layoutBlocked') and row['zone'] in r['units'] for r in unit_records()):return
    if key in book.family.get('mortgage',{}).get('loans',{}) or any(buyout_notes(h)):return
    if any(h in share_homes(r).values() for r in unit_records()):return
    unit=services.business_service().get_business_manager_for_zone(row['zone'])
    if not unit_owner_ready(services.household_manager().get(unit.owner_household_id)):return
    rent=int(unit.rent)
    cash=shared_balance(row,h.funds.money)
    members=list(h.sim_info_gen())
    groups=([p for p in members if p.sim_id not in row['second']],
            [p for p in members if p.sim_id in row['second']])
    # Either original group can leave. The other keeps the same lease.
    for i in sorted((0,1),key=lambda j:-cash[j]):
        if cash[1-i]<1000+14*rent or cash[i]<=1000:continue
        group=groups[i]
        if not any(grown(p) and estate_live(p) for p in groups[1-i]):continue
        adult=next((p for p in group if grown(p) and estate_live(p) and not move_permission(p,None,True)),None)
        if not adult:continue
        group.sort(key=lambda p:p is not adult)
        yield dict(neighbor=True,old=[row['zone'],sorted(p.sim_id for p in group)],
                   guests=group,amount=cash[i],saved=max(0,cash[i]-5000),reserve=5000,
                   remaining=cash[1-i],name=row['names'][i])

def shared_move(h,plan,zid,price,loan,now,close,renting=False,auction=False):
    from story_progression.story_progression_lot_selection import StoryProgressionLotSelection as Lots
    key=str(h.id)
    choices=shared_exit_plans(h,now,auction_zone=zid if auction else None)
    current=next((p for p in choices if p['old']==plan['old']),None)
    if not current or current['amount']!=plan['amount']:return False
    row=shared_contracts()[key]
    group=current['guests']
    amount=current['amount']
    before=h.funds.money
    beds=Lots.get_household_templates_and_bed_data(zid)
    if not beds or not beds[0] or beds[0]<sum(p.is_human for p in group):return False
    if renting:
        if amount<1000+14*price:return False
    else:
        if book.family.get('homebuy',{}).get('paused') or book.family.get('resale',{}).get('failure'):return False
        if loan:
            if loan!=mortgage_offer(None,None,price,current,zid,now):return False
        elif price>current['saved']:return False
    def commit(dst):
        if h.funds.money!=current['remaining'] or dst.funds.money!=amount or not shared_lease_valid(h,row):
            raise RuntimeError('shared balance or lease changed')
        if sorted(p.sim_id for p in dst.sim_info_gen())!=current['old'][1]:raise RuntimeError('shared group changed')
        if not story_allow('in',group[0]) or (Lots.get_household_weight(dst,*beds) or 0)<=0:
            raise ValueError('household cannot move')
        if not close(dst) or dst.home_zone_id!=zid:raise RuntimeError('move not confirmed')
        if not shared_lease_valid(h,row) or h.funds.money!=current['remaining']:
            raise RuntimeError('original lease changed')
    try:
        relocate(group,None,amount,True,lease=commit)
    except Exception as exc:
        dst=group[0].household
        if not dst or dst is h or dst.home_zone_id!=zid:
            if guest_family(h)!=row['family'] or h.funds.money!=before or not shared_lease_valid(h,row):
                row['blocked']=True
                book.family.setdefault('ep15',dict(buildings={},next=now+DAY,buy=now+DAY))['failure']='проверьте раздел семьи #{}'.format(key)
                raise
            row['retryMove']=now+DAY
            row['status']='переезд отменён | '+type(exc).__name__
            return False
        if loan and str(dst.id) not in book.family.get('mortgage',{}).get('loans',{}):mortgage_open(dst,loan,now)
        book.family.setdefault('ep15',dict(buildings={},next=now+DAY,buy=now+DAY))['failure']='проверьте заселение #{}'.format(zid)
        error(exc)
    dst=group[0].household
    shared_contracts().pop(key,None)
    withdraw_shared_bids(key)
    guard_effect(shared_vacancy,h,row,now)
    book.family['stamp']=now
    if not auction:
        for p in group:guard_effect(p.inject_into_inactive_zone,zid)
    if renting:
        detail='аренда {} §/день'.format(price)
    else:
        book.family.setdefault('resale',{}).setdefault('cooldown',{})[str(dst.id)]=now+28*DAY
        detail=('аукцион | ' if auction else '')+'дом {} § | {}'.format(price,'ипотека {} §/нед.'.format(loan['weekly']) if loan else 'без кредита')
    msg='{} от соседей #{} | семья #{} | {} | осталось соседям {} §'.format(
        current['name'],key,dst.id,detail,current['remaining'])
    state=book.family['landlords']
    landlord_log(state,now,zid,msg)
    state['lastExit']=msg
    if not renting and not auction:landlord_log(book.family.setdefault('homebuy',{}),now,zid,msg)
    return True

def process_shared_exits(now):
    if not rehousing_enabled() or rental_service() is None:return
    stories=services.get_story_progression_service()
    if not stories or not stories.story_progression_enabled:return
    state=book.family.get('landlords',{})
    if state.get('noExit'):return
    flats=None
    offers=[]
    for key,row in list(shared_contracts().items()):
        if now<max(row.get('exitNext',row['since']+7*DAY),row.get('retryMove',0)):continue
        if shared_leader(key,now):continue
        row['exitNext']=now+DAY
        book.family['stamp']=now
        try:
            h=services.household_manager().get(int(key))
            plans=list(shared_exit_plans(h,now))
            row['status']='нет подходящего жилья' if plans else 'ожидание расчёта или разрешения на переезд'
            if not plans and h and shared_lease_valid(h,row):
                unit=services.business_service().get_business_manager_for_zone(row['zone'])
                minimum=1000+14*int(unit.rent)
                if max(shared_balance(row,h.funds.money))<minimum:
                    row['status']='чтобы остаться в квартире, одной семье нужно {} §'.format(minimum)
            for plan in plans:
                if plan['saved'] and split_vacant_home(h,plan,offers,now):break
            if not plans or key not in shared_contracts() or now<row.get('retryMove',0):continue
            if flats is None:flats=sorted(search_flats(now,state),key=lambda x:x[:2])
            for plan in plans:
                for flat in flats:
                    if now<row.get('retryMove',0):break
                    rent,zid,owner,m=flat
                    if 1000+14*rent>plan['amount']:break
                    if zid==row['zone'] or m.is_open or not rental_empty(zid):continue
                    def sign(dst):
                        if not unit_owner_ready(owner) or m.owner_household_id!=owner.id:return False
                        if m.rent!=rent or m.is_open or m.due_rent or m.overdue_rent or m.paid_rent_awaiting_transfer:return False
                        if not rental_empty(zid) or services.business_service().get_business_manager_for_zone(zid) is not m:return False
                        start_ep15_lease(dst,zid,owner,m,True)
                        return True
                    if shared_move(h,plan,zid,rent,None,now,sign,renting=True):break
                if key not in shared_contracts():break
        except Exception as exc:
            row['status']='ошибка '+type(exc).__name__
            error(exc)

def report_shared(out,mode):
    now=clock()
    if book.status not in ('new','saved','loaded') or book.session is not services.sim_info_manager():return out('Журнал недоступен')
    state=book.family.setdefault('landlords',{})
    if mode in ('on','off'):
        state['noShared']=mode=='off'
        book.family['stamp']=now
    if mode in ('refillon','refilloff'):
        state['noRefill']=mode=='refilloff'
        book.family['stamp']=now
    if mode in ('soloon','solooff'):
        state['noSolo']=mode=='solooff'
        book.family['stamp']=now
    waiting=state.get('vacancies',{})
    solo=sum(bool(row.get('solo')) for row in waiting.values())
    out('Поиск для одиночек {} | ждут {}'.format('OFF' if state.get('noShared') or state.get('noSolo') else 'ON',solo))
    if state.get('lastSolo'):out('Подселение к одиночке | '+state['lastSolo'])
    out('Поиск замены {} | ждут {}'.format('OFF' if state.get('noShared') or state.get('noRefill') else 'ON',len(waiting)-solo))
    for key,row in list(waiting.items())[:4]:
        kind='одиночка' if row.get('solo') else 'замена'
        out('Квартира #{} | {} #{} | {}'.format(row['zone'],kind,key,row['status']))
    if state.get('lastRefill'):out('Последнее подселение | '+state['lastRefill'])
    if mode in ('moveon','moveoff'):
        state['noExit']=mode=='moveoff'
        if state['noExit']:
            for key in shared_contracts():withdraw_shared_bids(key)
        book.family['stamp']=now
    out('Самостоятельный выезд '+('OFF' if state.get('noExit') else 'ON'))
    if state.get('lastExit'):out(state['lastExit'])
    rows=shared_contracts()
    out('Совместная аренда {} | договоров {}'.format('OFF' if state.get('noShared') else 'ON',len(rows)))
    for key,row in list(rows.items())[:8]:
        h=services.household_manager().get(int(key))
        if not h:continue
        x,y=shared_balance(row,h.funds.money)
        m=services.business_service().get_business_manager_for_zone(row['zone'])
        rate=int(m.rent) if m and m.is_open and m.rent else row['rent']
        out('#{} | {} и {} | по {} §/нед. | уплачено {} и {} § | остатки {} и {} §'.format(
            row['zone'],row['names'][0],row['names'][1],rate*7/2,row['paid'][0],row['paid'][1],x,y))
        leader=shared_leader(key,now)
        if leader:
            zone,amount,sid=leader
            name=row['names'][int(sid in row['second'])]
            out('{} лидирует | дом #{} | ставка {} §'.format(name,zone,amount))
        else:out(row.get('status','первая неделя совместной аренды'))
