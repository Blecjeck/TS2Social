# One native EP15 lease, multiple original groups. Never take a second payment.
def shared_contracts():
    return book.family.get('landlords',{}).get('shared',{})

def shared_groups(row):
    if 'groups' not in row:
        second=set(row['second'])
        row['groups']=[[sid for sid,_ in row['family'] if sid not in second],list(row.pop('second'))]
    if 'joined' not in row:
        row['joined']=[row['since']]*len(row['groups'])
    return row['groups']

def shared_parts(amount,count,turn=0):
    base,extra=divmod(amount,count)
    return [base+int((i-turn)%count<extra) for i in range(count)]

def shared_balance(row,total):
    # Spread ordinary spending evenly. Never distribute more than the real wallet.
    balances=list(row['cash'])
    active=list(range(len(balances)))
    while active:
        delta=shared_parts(total-sum(balances),len(active),row.get('odd',0))
        for i,part in zip(active,delta):balances[i]=max(0,balances[i]+part)
        if sum(balances)==total:break
        active=[i for i in active if balances[i]]
    return balances

def shared_keep(row,indices,total,family):
    shared_groups(row)
    for field in ('groups','cash','paid','names','joined'):
        row[field]=[row[field][i] for i in indices]
    row['cash']=shared_balance(row,total)
    row['family']=family
    row['since']=min(row['joined'])
    row['odd']%=len(indices)
    for field in ('prior','status','retryMove','allocation'):row.pop(field,None)

# Advances are internal claims on the pooled wallet, never a second game debit.
def shared_ids(row):
    return [str(min(g)) for g in shared_groups(row)]

def settle_advances(row,h):
    if not row.get('advances'):return {}
    ids=shared_ids(row)
    cash=shared_balance(row,h.funds.money)
    pending=[]
    debt={}
    for borrower,lender,amount in row['advances']:
        if borrower not in ids or lender not in ids:continue
        i,j=ids.index(borrower),ids.index(lender)
        pay=min(cash[i],amount)
        cash[i]-=pay
        cash[j]+=pay
        row['paid'][i]+=pay
        row['paid'][j]-=pay
        if amount>pay:
            pending.append([borrower,lender,amount-pay])
            debt[borrower]=debt.get(borrower,0)+amount-pay
    row.update(advances=pending,cash=cash)
    return debt

def record_contributions(row,h,parts):
    ids=shared_ids(row)
    total=sum(parts)
    # The game can call the payment hook on either side of the wallet debit.
    before=shared_balance(row,max(total,min(sum(row['cash']),h.funds.money+total)))
    row['cash']=[v-part for v,part in zip(before,parts)]
    after=shared_balance(row,sum(before)-total)
    row['cash']=after
    extra=[]
    for i,part in enumerate(parts):
        paid=before[i]-after[i]
        row['paid'][i]+=paid
        if paid>part:extra.append([ids[i],paid-part])
    for i,part in enumerate(parts):
        gap=part-(before[i]-after[i])
        while gap>0 and extra:
            lender,available=extra[-1]
            covered=min(available,gap)
            row.setdefault('advances',[]).append([ids[i],lender,covered])
            gap-=covered
            extra[-1][1]-=covered
            if not extra[-1][1]:extra.pop()

def shared_payment(m,amount):
    if not amount or book.session is not services.sim_info_manager() or book.status not in ('new','saved','loaded'):return
    h=services.household_manager().get_by_home_zone_id(m.business_zone_id)
    if not estate_home(h):return
    row=shared_contracts().get(str(h.id))
    if not row or row['zone']!=m.business_zone_id or guest_family(h)!=row['family']:return
    count=len(shared_groups(row))
    parts=row.pop('allocation',None)
    if not parts or len(parts)!=count or sum(parts)!=amount:
        prior=min(amount,row.pop('prior',0))
        parts=shared_parts(amount-prior,count,row['odd'])
        parts[0]+=prior
    row['odd']=(row['odd']+amount)%count
    record_contributions(row,h,parts)
    now=int(services.time_service().sim_now.absolute_minutes())
    book.family['stamp']=now
    landlord_log(book.family['landlords'],now,row['zone'],'совместная аренда | {} § = {}'.format(amount,' + '.join(map(str,parts))))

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
                    groups=shared_groups(row)
                    total=int(m.due_rent)
                    parts=[0]*len(groups)
                    # Split each interval among the groups already resident then.
                    edges=sorted(set([0,total]+[min(total,max(0,now//DAY-t//DAY)*int(m.rent)) for t in row['joined']]))
                    for lo,hi in zip(edges,edges[1:]):
                        live=[i for i,t in enumerate(row['joined']) if (now//DAY-t//DAY)*int(m.rent)>=hi] or [0]
                        for i,v in zip(live,shared_parts(hi-lo,len(live),row['odd']+lo)):parts[i]+=v
                    row['allocation']=parts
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
    groups=shared_groups(row)
    original={sid for sid,spouse in row['family']}
    family=guest_family(h)
    ids={sid for sid,spouse in family}
    keep=[i for i,g in enumerate(groups) if set(g)<=ids]
    if not keep or ids!={sid for i in keep for sid in groups[i]}:return
    if family!=[pair for pair in row['family'] if pair[0] in ids]:return
    departed=original-ids
    if not departed:return
    for sid in departed:
        p=estate_person(sid)
        if not p or getattr(p,'is_dead',False) or p.household_id==h.id:return
    state=book.family.setdefault('landlords',{})
    if len(keep)>1:
        shared_keep(row,keep,h.funds.money,family)
        row.update(exitNext=now+DAY,expandNext=now+DAY,departed=sorted(departed))
        state.setdefault('shared',{})[str(h.id)]=row
        book.family['stamp']=now
        return
    state.setdefault('vacancies',{})[str(h.id)]=dict(zone=h.home_zone_id,family=family,
        departed=sorted(departed),since=now,next=now+DAY,status='поиск со следующего дня')
    book.family['stamp']=now
    landlord_log(state,now,h.home_zone_id,'семья #{} ищет новых соседей'.format(h.id))

def review_contributions(h,row,now):
    state=book.family['landlords']
    zid=row['zone']
    m=services.business_service().get_business_manager_for_zone(zid)
    if not m or not m.is_open or services.household_manager().get_by_home_zone_id(zid) is not h:return
    ids=shared_ids(row)
    groups=row['groups']
    debt=settle_advances(row,h)
    cash=shared_balance(row,h.funds.money)
    overdue=int(m.overdue_rent or 0)
    if overdue:
        parts=row.get('allocation')
        if not parts or sum(parts)!=overdue:parts=shared_parts(overdue,len(ids),row['odd'])
        for i,part in enumerate(parts):
            if part>cash[i]:debt[ids[i]]=debt.get(ids[i],0)+part-cash[i]
    previous=row.get('arrears',{})
    disabled=state.get('noEvictions') or state.get('noRoommateEvictions')
    arrears={}
    for i,key in enumerate(ids):
        old=previous.get(key)
        amount=debt.get(key,0)
        if not amount:
            if old:landlord_log(state,now,zid,row['names'][i]+' | долг за аренду погашен')
            continue
        since=old.get('since') if old else None
        if disabled:since=None
        elif since is None or since>now:
            since=now
            landlord_log(state,now,zid,'{} | долг {} § | предупреждение за 7 дней'.format(row['names'][i],amount))
        arrears[key]=dict(amount=amount,since=since)
    if previous!=arrears or arrears:book.family['stamp']=now
    if arrears and not previous:withdraw_shared_bids(str(h.id))
    row['arrears']=arrears
    if not arrears or disabled or len(arrears)==len(ids):return
    if row.get('blocked') or now<row.get('evictNext',0):return
    if not search_ready(h,allow_shared=True) or not h.home_zone_id or zid==services.current_zone_id():return
    if m.paid_rent_awaiting_transfer or not m.is_unit_occupied():return
    if rental_service().get_property_owner_household_id(zid)!=m.owner_household_id:return
    if not unit_owner_ready(services.household_manager().get(m.owner_household_id)):return
    if any(r.get('layoutBlocked') and zid in r['units'] for r in unit_records()):return
    if any(h in share_homes(r).values() for r in unit_records()) or any(buyout_notes(h)):return
    members=list(h.sim_info_gen())
    for key in sorted(arrears,key=lambda k:arrears[k]['since']):
        item=arrears[key]
        if now-item['since']<7*DAY:continue
        i=ids.index(key)
        group=[p for p in members if p.sim_id in groups[i]]
        adult=next((p for p in group if grown(p) and estate_live(p)),None)
        if not adult or move_permission(adult,None,True):continue
        # At least one other solvent adult must keep the original contract.
        if not any(grown(p) and estate_live(p) and story_allow(None,p) for j,g in enumerate(groups)
                   if ids[j] not in arrears for p in members if p.sim_id in g):continue
        group.sort(key=lambda p:p is not adult)
        name=row['names'][i]
        before=h.funds.money
        row['evictNext']=now+DAY
        def check(dst):
            if not shared_address_intact(h,zid,m) or h.funds.money!=before or dst.home_zone_id:
                raise RuntimeError('shared eviction not confirmed')
            if sorted(p.sim_id for p in dst.sim_info_gen())!=sorted(groups[i]):raise RuntimeError('incomplete group')
        # All available money of the debtor is already committed to unpaid rent.
        try:
            relocate(group,None,0,True,lease=check)
        except Exception as exc:
            if any(p.household_id==h.id for p in group):raise
            if not shared_address_intact(h,zid,m) or len({p.household_id for p in group})!=1:
                state['paused']=True
                landlord_log(state,now,zid,'проверьте состав жильцов после раздела')
                raise
            error(exc)
        dst=adult.household
        row['cash']=cash
        row['advances']=[entry for entry in row.get('advances',[]) if key not in entry[:2]]
        arrears.pop(key,None)
        shared_contracts().pop(str(h.id),None)
        withdraw_shared_bids(str(h.id))
        shared_vacancy(h,row,now)
        queue_evicted(dst,zid,now)
        search=state.get('search',{}).get(str(dst.id))
        if search:search['avoidHost']=h.id
        unit=state.get('units',{}).get(str(zid))
        if unit and overdue:unit['late']=now
        msg='{} | выселена семья #{} | долг {} § | поиск замены'.format(name,dst.id,item['amount'])
        state['lastRoommateEviction']=msg
        landlord_log(state,now,zid,msg)
        return

def shared_address_intact(h,zid,m):
    return (h.home_zone_id==zid and services.household_manager().get_by_home_zone_id(zid) is h
            and services.business_service().get_business_manager_for_zone(zid) is m and m.is_open and m.is_unit_occupied())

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
                if key not in contracts and key not in book.family['landlords'].get('vacancies',{}):
                    landlord_log(book.family['landlords'],now,row['zone'],'состав или адрес изменился, раздел отменён')
                continue
            if not estate_home(h):continue
            if h.home_zone_id:
                review_contributions(h,row,now)
                continue
            if home_busy(h):continue
            groups=shared_groups(row)
            group=[p for p in h.sim_info_gen() if p.sim_id in groups[-1]]
            adult=next((p for p in group if grown(p) and estate_live(p)),None)
            if not adult or move_permission(adult,None,True):continue
            if not any(grown(p) and estate_live(p) for p in h.sim_info_gen() if p not in group):continue
            if any(h.id in job['homes'] for job in book.family.get('housing',{}).values()):continue
            group.sort(key=lambda p:p is not adult)
            row['cash']=shared_balance(row,h.funds.money)
            right=row['cash'][-1]
            left=h.funds.money-right
            # Do not let relocate allocate a free house after an eviction.
            relocate(group,None,right,True,lease=lambda dst:None)
            if len(groups)>2:
                shared_keep(row,range(len(groups)-1),left,guest_family(h))
            else:del contracts[key]
            withdraw_shared_bids(key)
            queue_evicted(h,row['zone'],now)
            queue_evicted(adult.household,row['zone'],now)
            landlord_log(book.family['landlords'],now,row['zone'],'после выезда разъехались | остатки {} и {} §'.format(left,right))
        except Exception as exc:error(exc)

def shared_minimum(rent,n):
    return 1000+(14*rent+n-1)//n

def shared_match(host,candidates,rent,spaces,existing=None):
    h=host.household
    base=shared_balance(existing,h.funds.money) if existing else [h.funds.money]
    residents=[p for p in h.sim_info_gen() if grown(p)]
    # Try a full apartment first. A family is never divided to fit a bed.
    maximum=min(spaces,h.free_slot_count,len(candidates))
    for extra in range(maximum,0,-1):
        minimum=shared_minimum(rent,len(base)+extra)
        if min(base)<minimum:break
        beds,slots,total=spaces,h.free_slot_count,h.funds.money
        chosen=[]
        for p in candidates:
            src=p.household
            if src is h or src.home_zone_id or src.funds.money<minimum:continue
            if total+src.funds.money>h.funds.MAX_FUNDS:continue
            people=list(src.sim_info_gen())
            size=sum(q.is_human for q in people)
            if size>beds or len(people)>slots or not empty_inventory(src):continue
            if any(min(p.relationship_tracker.get_relationship_score(q.sim_id) or 0,
                       q.relationship_tracker.get_relationship_score(p.sim_id) or 0)<0 for q in residents+chosen):continue
            chosen.append(p)
            total+=src.funds.money
            beds-=size
            slots-=len(people)
            if len(chosen)==extra:return chosen
    return []

def shared_join(a,others,flat,beds,now,state,existing=False):
    from story_progression.story_progression_lot_selection import StoryProgressionLotSelection as Lots
    from sims.household_enums import HouseholdChangeOrigin
    from sims.funds import transfer_funds
    rent,zid,owner,m=flat
    host=a.household
    key=str(host.id)
    old=shared_contracts().get(key)
    if not others or (host.home_zone_id or 0)!=(zid if existing else 0):return False
    if not search_ready(host,allow_shared=bool(old)) or not story_allow('in',a):return False
    if old and (old.get('advances') or old.get('arrears')):return False
    if old and (any(buyout_notes(host)) or any(host in share_homes(r).values() for r in unit_records())):return False
    if old and (not existing or guest_family(host)!=old['family'] or shared_leader(key,now)):return False
    first=list(host.sim_info_gen())
    sources=[(p.household,list(p.household.sim_info_gen()),p.household.funds.money) for p in others]
    if len({src.id for src,_,_ in sources})!=len(sources):return False
    if any(src is host or src.home_zone_id or not search_ready(src) or not empty_inventory(src) for src,_,_ in sources):return False
    if any(not story_allow('out',p) or not story_allow('in',p) for p in others):return False
    incoming=[p for _,members,_ in sources for p in members]
    if len(incoming)>host.free_slot_count or sum(p.is_human for p in first+incoming)>beds[0]:return False
    before=host.funds.money
    if old:
        groups=list(shared_groups(old))
        cash=shared_balance(old,before)
        names=list(old['names'])
        paid=list(old['paid'])
        joined=list(old['joined'])
    else:
        groups=[[p.sim_id for p in first]]
        cash,names,paid,joined=[before],[display_name(a)],[0],[now]
    for adult,(src,members,amount) in zip(others,sources):
        groups.append([p.sim_id for p in members])
        cash.append(amount)
        names.append(display_name(adult))
        paid.append(0)
        joined.append(now)
    if sum(cash)>host.funds.MAX_FUNDS or min(cash)<shared_minimum(rent,len(groups)):return False
    row=dict(zone=zid,rent=rent,groups=groups,cash=cash,paid=paid,joined=joined,
             names=names,odd=old['odd'] if old else 0,since=old['since'] if old else now,
             firstBill=existing,expandNext=now+DAY)
    mgr=services.household_manager()
    def switch(p,src,dst):
        mgr.switch_sim_from_household_to_target_household(p,src,dst,
            destroy_if_empty_household=False,reason=HouseholdChangeOrigin.LIVE_TRANSFER_DIALOG)
        if p.household_id!=dst.id:raise RuntimeError('incomplete switch')
    committed=False
    try:
        # Keep every source household alive until the lease is confirmed.
        for src,members,amount in sources:
            for p in members:switch(p,src,host)
            if not transfer_funds(amount,from_funds=src.funds,to_funds=host.funds) or src.funds.money:
                raise RuntimeError('roommate funds')
        if host.funds.money!=sum(cash) or sorted(p.sim_id for p in host.sim_info_gen())!=sorted(p.sim_id for p in first+incoming):
            raise RuntimeError('roommate membership or funds')
        if m.rent!=rent or m.owner_household_id!=owner.id or m.due_rent or m.overdue_rent or m.paid_rent_awaiting_transfer:
            raise RuntimeError('lease changed')
        if services.business_service().get_business_manager_for_zone(zid) is not m or not unit_owner_ready(owner):
            raise RuntimeError('owner changed')
        if existing:
            if not shared_lease_valid(host,row):raise RuntimeError('original lease changed')
        else:
            if m.is_open or not rental_empty(zid) or not host.available_to_populate_zone() or (Lots.get_household_weight(host,*beds) or 0)<=0:
                raise ValueError('apartment unavailable')
            start_ep15_lease(host,zid,owner,m,True)
        committed=True
    except Exception as exc:
        if existing or host.home_zone_id!=zid:
            failed=False
            for src,members,amount in reversed(sources):
                for p in reversed(members):
                    try:
                        if p.household_id==host.id:switch(p,host,src)
                    except Exception:failed=True
                try:market_balance(src,amount)
                except Exception:failed=True
            try:market_balance(host,before)
            except Exception:failed=True
            if failed:
                state['paused']=True
                landlord_log(state,now,zid,'не подтверждён возврат жильцов, управление приостановлено')
            raise
        state['paused']=True
        error(exc)
    row['family']=guest_family(host)
    state.setdefault('shared',{})[key]=row
    withdraw_shared_bids(key)
    book.family['stamp']=now
    text='квартира #{} | {} групп | {} §/день'.format(zid,len(groups),rent)
    if existing:
        request=state.setdefault('vacancies',{}).pop(key,{})
        state['lastSolo' if request.get('solo') else 'lastRefill']=text
    landlord_log(state,now,zid,text if committed else 'проверьте заселение | '+text)
    for k in [key]+[str(src.id) for src,_,_ in sources]:
        state.get('search',{}).pop(k,None)
        book.family.get('homebuy',{}).get('plans',{}).pop(k,None)
    for src,members,_ in sources:
        guard_effect(host.copy_rewards_inventory_from_household,src)
        guard_effect(src.destroy_household_if_empty)
        for p in members:guard_effect(p.inject_into_inactive_zone,zid)
    return True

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
        if src.funds.money<=1000 or src.funds.money+host.funds.money>host.funds.MAX_FUNDS:continue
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
            if h.funds.money<=1000:
                row['status']='не хватает на резерв'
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
            choices=replacement_candidates(h,adult,row,applicants,now,state,spaces,rent)
            selected=shared_match(adult,choices,rent,spaces)
            if selected:shared_join(adult,selected,(rent,zid,owner,unit),beds,now,state,existing=True)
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
            if rent*28+1000>h.funds.money:break
            if zid!=old and beds[0]>=size and (Lots.get_household_weight(h,*beds) or 0)>0:
                solo.add(key)
                break
        if key not in solo and h.funds.money>1000:pool[key]=(p,size,old)
    if not state.get('noRefill'):
        for key,row in list(shared_contracts().items()):
            if not pool and not row.get('departed'):continue
            if now<row.get('expandNext',0) or shared_leader(key,now) or row.get('blocked'):continue
            if row.get('arrears') or row.get('advances'):continue
            row['expandNext']=now+DAY
            h=services.household_manager().get(int(key))
            if not shared_lease_valid(h,row) or not search_ready(h,allow_shared=True) or guest_family(h)!=row['family']:continue
            zid=row['zone']
            if any(r.get('layoutBlocked') and zid in r['units'] for r in unit_records()):continue
            m=services.business_service().get_business_manager_for_zone(zid)
            owner=services.household_manager().get(m.owner_household_id)
            if not unit_owner_ready(owner):continue
            beds=Lots.get_household_templates_and_bed_data(zid)
            if not beds or not beds[0]:continue
            spaces=beds[0]-sum(p.is_human for p in h.sim_info_gen())
            if spaces<1 or not h.free_slot_count:continue
            a=next((p for p in h.sim_info_gen() if grown(p) and estate_live(p)),None)
            if not a or not story_allow('in',a):continue
            applicants=people if row.get('departed') else [v[0] for v in pool.values()]
            candidates=replacement_candidates(h,a,dict(zone=zid,departed=row.get('departed',[])),
                applicants,now,state,spaces,int(m.rent))
            selected=shared_match(a,candidates,int(m.rent),spaces,row)
            keys=[str(p.household_id) for p in selected]
            if selected and shared_join(a,selected,(int(m.rent),zid,owner,m),beds,now,state,existing=True):
                for k in keys:pool.pop(k,None)
    for flat,beds in flats:
        rent,zid,owner,m=flat
        if len(pool)<2:break
        if beds[0]<2 or m.is_open or not rental_empty(zid):continue
        options=[v for v in pool.values() if v[2]!=zid and v[1]<beds[0] and v[0].household.funds.money>=shared_minimum(rent,beds[0])]
        options.sort(key=lambda v:(str(v[0].household_id) not in state.get('search',{}),v[1],v[0].sim_id))
        for a,size,_ in options:
            allowed=[]
            for b,n,_ in options:
                if a is b or size+n>beds[0] or not story_allow('out',b):continue
                bond=min(a.relationship_tracker.get_relationship_score(b.sim_id) or 0,
                         b.relationship_tracker.get_relationship_score(a.sim_id) or 0)
                if bond>=0:allowed.append((bond,b))
            candidates=[p for _,p in sorted(allowed,key=lambda x:-x[0])]
            selected=shared_match(a,candidates,rent,beds[0]-size)
            if not selected:continue
            keys=[str(p.household_id) for p in [a]+selected]
            if shared_join(a,selected,flat,beds,now,state):
                for k in keys:pool.pop(k,None)
                break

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
    if row.get('advances') or row.get('arrears'):return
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
    groups=[[p for p in members if p.sim_id in ids] for ids in shared_groups(row)]
    required=shared_minimum(rent,len(groups)-1)
    if any(not any(grown(p) and estate_live(p) for p in group) for group in groups):return
    for i in sorted(range(len(groups)),key=lambda j:-cash[j]):
        if now<row['joined'][i]+7*DAY or cash[i]<=1000:continue
        if any(amount<required for j,amount in enumerate(cash) if j!=i):continue
        group=groups[i]
        adult=next((p for p in group if grown(p) and estate_live(p) and not move_permission(p,None,True)),None)
        if not adult:continue
        group.sort(key=lambda p:p is not adult)
        yield dict(neighbor=True,old=[row['zone'],sorted(p.sim_id for p in group)],
                   guests=group,amount=cash[i],saved=max(0,cash[i]-5000),reserve=5000,
                   remaining=sum(cash)-cash[i],name=row['names'][i],balances=cash)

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
    row['cash']=current['balances']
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
                minimum=shared_minimum(int(unit.rent),len(shared_groups(row))-1)
                if max(shared_balance(row,h.funds.money))<minimum:
                    row['status']='чтобы остаться в квартире, каждой оставшейся семье нужно {} §'.format(minimum)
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
    if mode in ('evicton','evictoff'):
        state['noRoommateEvictions']=mode=='evictoff'
        if state['noRoommateEvictions']:
            for row in shared_contracts().values():
                for item in row.get('arrears',{}).values():item['since']=None
        book.family['stamp']=now
    out('Выселение соседей '+('OFF' if state.get('noEvictions') or state.get('noRoommateEvictions') else 'ON'))
    if state.get('lastRoommateEviction'):out(state['lastRoommateEviction'])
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
        groups=shared_groups(row)
        balances=shared_balance(row,h.funds.money)
        m=services.business_service().get_business_manager_for_zone(row['zone'])
        rate=int(m.rent) if m and m.is_open and m.rent else row['rent']
        out('#{} | семей {} | в среднем {:.2f} §/нед. на семью'.format(row['zone'],len(groups),rate*7/len(groups)))
        for i,name in enumerate(row['names']):
            item=row.get('arrears',{}).get(str(min(groups[i])))
            notice=''
            if item:
                since=item['since']
                delay='пауза' if since is None else 'до выселения минимум {} дн.'.format(max(0,7-(now-since)//DAY))
                notice=' | долг {} § | {}'.format(item['amount'],delay)
            out('{} | внесено {} § | остаток {} §{}'.format(name,row['paid'][i],balances[i],notice))
        leader=shared_leader(key,now)
        if leader:
            zone,amount,sid=leader
            name=next((row['names'][i] for i,g in enumerate(groups) if sid in g),'NPC')
            out('{} лидирует | дом #{} | ставка {} §'.format(name,zone,amount))
        else:out(row.get('status','первая неделя совместной аренды'))
