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
    left=amount//2
    if amount%2:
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
                book.family['stamp']=now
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
            queue_evicted(h,row['zone'],now)
            queue_evicted(adult.household,row['zone'],now)
            landlord_log(book.family['landlords'],now,row['zone'],'после выезда разъехались | остатки {} и {} §'.format(left,right))
        except Exception as exc:error(exc)

def shared_join(a,b,flat,beds,now,state):
    from story_progression.story_progression_lot_selection import StoryProgressionLotSelection as Lots
    rent,zid,owner,m=flat
    host,src=a.household,b.household
    first,second=list(host.sim_info_gen()),list(src.sim_info_gen())
    if host.free_slot_count<len(second) or not empty_inventory(src):return False
    if host.home_zone_id or src.home_zone_id or not search_ready(host) or not search_ready(src):return False
    if not story_allow('out',b) or not story_allow('in',a):return False
    cash=[host.funds.money,src.funds.money]
    if sum(cash)>host.funds.MAX_FUNDS:return False
    key,other=str(host.id),str(src.id)
    row=dict(zone=zid,rent=rent,second=[p.sim_id for p in second],cash=cash,paid=[0,0],odd=0,
             names=[display_name(a),display_name(b)],since=now)
    def sign(dst):
        if not story_allow('in',a) or not dst.available_to_populate_zone() or (Lots.get_household_weight(dst,*beds) or 0)<=0:
            raise ValueError('shared household cannot move')
        if not rental_empty(zid) or m.is_open or m.rent!=rent or m.owner_household_id!=owner.id:
            raise RuntimeError('shared unit changed')
        if m.due_rent or m.overdue_rent or m.paid_rent_awaiting_transfer:raise RuntimeError('rent pending')
        if services.business_service().get_business_manager_for_zone(zid) is not m or not unit_owner_ready(owner):
            raise RuntimeError('shared owner changed')
        start_ep15_lease(dst,zid,owner,m,True)
    try:
        relocate(second,a,cash[1],False,lease=sign)
    finally:
        if host.home_zone_id==zid and all(p.household_id==host.id for p in first+second):
            row['family']=guest_family(host)
            state.setdefault('shared',{})[key]=row
            for k in (key,other):
                state.get('search',{}).pop(k,None)
                book.family.get('homebuy',{}).get('plans',{}).pop(k,None)
            landlord_log(state,now,zid,'{} и {} | совместная аренда {} §/день'.format(*row['names'],rent))
    return key in shared_contracts()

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

def report_shared(out,mode):
    now=clock()
    if book.status not in ('new','saved','loaded') or book.session is not services.sim_info_manager():return out('Журнал недоступен')
    state=book.family.setdefault('landlords',{})
    if mode in ('on','off'):
        state['noShared']=mode=='off'
        book.family['stamp']=now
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
