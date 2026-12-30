# Bids persist on the secured note. Resolve game objects and credit anew at closing.
def auction_log(now,zid,text):
    landlord_log(book.family.setdefault('auctions',{}),now,zid,text)

# Both original families share an EA household ID. Bind each offer to its
# original occupants, not to the combined wallet or the current spokesperson.
def shared_bid_key(hid,budget):
    return 'shared:{}:{}'.format(hid,min(budget['old'][1]))

def withdraw_shared_bids(hid):
    prefix='shared:{}:'.format(hid)
    for note in book.family.get('mortgage',{}).get('loans',{}).values():
        lot=note.get('auction')
        if not lot:continue
        for key in list(lot.get('moves',{})):
            if key.startswith(prefix):
                lot['bids'].pop(key,None)
                lot['moves'].pop(key,None)

def shared_leader(hid,now):
    if book.family.get('homebuy',{}).get('paused') or book.family.get('auctions',{}).get('paused'):return
    prefix='shared:{}:'.format(hid)
    for note in book.family.get('mortgage',{}).get('loans',{}).values():
        lot=note.get('auction')
        if not lot or not lot['bids'] or now>lot['end']+DAY:continue
        bids=lot['bids']
        key=max(bids,key=lambda k:bids[k][0])
        if key.startswith(prefix):return lot['zone'],bids[key][0],bids[key][1]

def auction_round(note,now,zid,title,value,candidates,terms,residents=None):
    resale=book.family.get('resale',{})
    if (book.family.get('auctions',{}).get('paused') or resale.get('paused')
            or resale.get('noOwners') or resale.get('failure') or not rehousing_enabled()):return
    debt=note['total']-note['paid']
    if debt<=0 or value<=0:return
    lot=note.get('auction')
    if lot and (lot['zone']!=zid or now>lot['end']+DAY):
        note.pop('auction',None)
        lot=None
    if lot and now<lot['end']:
        for key in list(lot['bids']):
            if lot['bids'][key][0]<debt:del lot['bids'][key]
    if not lot:
        lot=note['auction']=dict(zone=zid,title=title,start=now,end=now+3*DAY,
            floor=max(debt,value*80//100),step=max(1,value//50),bids={})
        auction_log(now,zid,'открыт лот {} | от {} §'.format(title,lot['floor']))
    if now<lot.get('next',0):return
    lot['next']=now+DAY
    bids=lot['bids']
    eligible={}
    for p in candidates:
        if not p or not p.household:continue
        key=str(p.household_id)
        plan=residents.get(p.sim_id) if residents is not None else None
        if plan and plan[2].get('neighbor'):key=shared_bid_key(p.household_id,plan[2])
        if key in eligible:continue
        if key in bids and bids[key][1]!=p.sim_id:continue
        if residents is not None and key in bids:
            old=lot.get('moves',{}).get(key)
            if old!=(plan[2]['old'] if plan else None):continue
        eligible[key]=p
    if now>=lot['end']:
        for key,(price,sid) in sorted(bids.items(),key=lambda b:-b[1][0]):
            p=eligible.get(key)
            if not p or price<debt:continue
            choice=terms(p,price)
            if choice is not None:return price,p,choice
        auction_log(now,zid,'нет подтверждённых ставок, повторные торги')
        note.pop('auction',None)
        return
    for key in list(bids):
        if key not in eligible:del bids[key]
    # A household may outbid another household only once per round.
    highest=max(bids,key=lambda k:bids[k][0]) if bids else None
    for key,p in sorted(eligible.items(),key=lambda item:item[1].sim_id):
        if highest==key:continue
        price=bids[highest][0]+lot['step'] if highest else lot['floor']
        ceiling=value*(90+(p.sim_id+zid)%21)//100
        if price>ceiling or terms(p,price) is None:continue
        bids[key]=[price,p.sim_id]
        if residents is not None:
            moves=lot.setdefault('moves',{})
            if p.sim_id in residents:moves[key]=residents[p.sim_id][2]['old']
            else:moves.pop(key,None)
        highest=key
    if highest:
        leader='соседи, сим #{}'.format(bids[highest][1]) if highest.startswith('shared:') else 'семья #'+highest
        auction_log(now,zid,'лидер {} | {} § | семей {}'.format(leader,bids[highest][0],len(bids)))

def auction_sold(now,zid,p,price,credit):
    auction_log(now,zid,'победитель #{} | {} § | {}'.format(p.household_id,price,
        'взнос {} §, ипотека {} §/нед.'.format(credit['down'],credit['weekly']) if credit else 'без кредита'))

def awaiting_home_auction(key,now):
    if book.family.get('homebuy',{}).get('paused'):return False
    for note in book.family.get('mortgage',{}).get('loans',{}).values():
        lot=note.get('auction')
        if not lot or now>lot['end'] or key not in lot.get('moves',{}):continue
        bids=lot['bids']
        if bids and max(bids,key=lambda k:bids[k][0])==key:return True
    return False

# The bid belongs to the recorded visitors, even though their cash is still
# held in the host household. Persist only the address and member IDs.
def guest_bid_plan(host,row,beds,now):
    if not host or not host.home_zone_id or not search_ready(host):return
    if guest_family(host)!=row['family']:return
    ids=set(row['ids'])
    members=list(host.sim_info_gen())
    group=[p for p in members if p.sim_id in ids]
    if not ids or len(group)!=len(ids) or (beds and sum(p.is_human for p in group)>beds[0]):return
    if not any(grown(p) and estate_live(p) for p in members if p.sim_id not in ids):return
    adult=next((p for p in group if grown(p) and estate_live(p) and not move_permission(p,None,True)),None)
    if not adult:return
    group.sort(key=lambda p:p is not adult)
    amount=min(row['saved'],host.funds.money-row['reserve'])
    if amount<=5000:return
    # Count personal liabilities of departing members only.
    weekly=0
    for note,sid,w in buyout_notes(host):
        if int(sid) not in ids:continue
        if note['owed'].get(sid,0) or portfolio_due(note,now)>sum(note['owed'].values()):return
        total=sum(note['borrowers'].values())
        weekly+=(note['weekly']*w+total-1)//total
    for building in unit_records():
        weights=building.get('shares',{})
        owned=[sid for sid in weights if int(sid) in ids]
        finance=building.get('finance')
        if not owned or not finance:continue
        if portfolio_due(finance,now):return
        parts=share_split(finance['weekly'],weights,building.get('paymentTurn',0))
        weekly+=sum(parts[sid] for sid in owned)
    saved=amount-5000-2*weekly
    if saved<=0:return
    budget=dict(old=[host.home_zone_id,sorted(ids)],saved=saved,reserve=5000,
                guests=group,amount=amount,beds=beds)
    return adult,(None,None,budget)

def guest_auction_close(seller,note,host,budget,price,loan,now):
    def close(dst):
        plan=(None,None,dict(old=0,reserve=5000,fromHost=host.id))
        return resident_close(seller,note,dst,plan,price,loan,now)
    return guest_purchase(host,budget,note['zone'],price,loan,now,close,seller,note)

def guest_purchase(host,budget,zone,price,loan,now,close,seller=None,note=None):
    from story_progression.story_progression_lot_selection import StoryProgressionLotSelection as Lots
    state=book.family['landlords']
    key=str(host.id)
    errors=book.family['ep15'] if note is not None else book.family.setdefault('resale',{})
    row=state['guests'].get(key)
    if not row or state.get('stay') or guest_family(host)!=row['family']:return False
    if budget['old']!=[host.home_zone_id,sorted(row['ids'])]:return False
    if not rehousing_enabled() or book.family.get('homebuy',{}).get('paused'):return False
    if note is None and (errors.get('failure') or awaiting_home_auction(key,now)):return False
    beds=Lots.get_household_templates_and_bed_data(zone)
    if not beds or not beds[0]:return False
    current=guest_bid_plan(host,row,beds,now)
    if not current:return False
    budget=current[1][2]
    if loan:
        if loan!=mortgage_offer(None,None,price,budget,zone,now):return False
    elif budget['saved']<price:return False
    amount=budget['amount']
    if amount>min(row['saved'],host.funds.money-row['reserve']):return False
    group=budget['guests']
    before=host.funds.money
    def purchase(dst):
        if not story_allow('in',group[0]) or (Lots.get_household_weight(dst,*budget['beds']) or 0)<=0:
            raise ValueError('guest household not eligible')
        if (host.home_zone_id!=budget['old'][0] or host.funds.money!=before-amount
                or dst.funds.money!=amount or sorted(s.sim_id for s in dst.sim_info_gen())!=budget['old'][1]):
            raise RuntimeError('guest split changed')
        if not close(dst):
            raise RuntimeError('guest purchase rejected')
    try:
        relocate(group,None,amount,True,lease=purchase)
    except Exception as exc:
        dst=group[0].household
        if not dst or dst is host or dst.home_zone_id!=zone:
            if host.funds.money!=before or guest_family(host)!=row['family']:
                errors['failure']='не подтверждён возврат гостей в семью #{}'.format(key)
                raise
            if note is None:
                if errors.get('failure'):raise
                row['reason']='покупка отменена | '+type(exc).__name__
                landlord_log(state,now,zone,row['reason'])
                return False
            if not mortgage_title(seller,zone) or book.family['ep15'].get('failure'):raise
            # Leave the other bids available for the next settlement pass.
            lot=note['auction']
            lot['bids'].pop(key,None)
            lot.get('moves',{}).pop(key,None)
            row['reason']='покупка отменена, продолжают поиск жилья'
            auction_log(now,zone,'выезд от родных #{} отменён | {}'.format(key,type(exc).__name__))
            return False
        if note is not None:note['vacated']=True
        if loan and str(dst.id) not in book.family.get('mortgage',{}).get('loans',{}):
            mortgage_open(dst,loan,now)
        errors['failure']='проверьте покупку дома #{}'.format(zone)
        error(exc)
    state['guests'].pop(key,None)
    if note is None:
        dst=group[0].household
        book.family.setdefault('resale',{}).setdefault('cooldown',{})[str(dst.id)]=now+28*DAY
        for p in group:guard_effect(p.inject_into_inactive_zone,zone)
        landlord_log(book.family.setdefault('homebuy',{}),now,zone,
            'от родных #{} | семья #{} | {} | цена {} § | {}'.format(key,dst.id,
            'у собственника' if seller else 'свободный дом',price,
            'ипотека {} §/нед.'.format(loan['weekly']) if loan else 'без кредита'))
    landlord_log(state,now,zone,'выезд от родных #{} | новая семья #{} | переехали {} | бюджет {} §'.format(
        key,group[0].household_id,len(group),amount))
    return True

# Only primary houses can be bought for occupancy. Resolve all handles each round.
def auction_residents(now,people,seller,zone,closing):
    from story_progression.story_progression_lot_selection import StoryProgressionLotSelection as Lots
    if book.family.get('homebuy',{}).get('paused'):return
    beds=Lots.get_household_templates_and_bed_data(zone)
    if not beds or not beds[0]:return
    svc=rental_service()
    for h,m,owner,budget,size in market_buyers(now,auction=True,require_grace=closing):
        if size>beds[0] or owner is seller or h is seller:continue
        if svc.get_property_owner_household_id(h.home_zone_id)!=owner.id:continue
        for p in h.sim_info_gen():
            if grown(p) and estate_live(p) and story_allow('in',p) and story_allow('out',p):
                yield p,(m,owner,budget)
    loans=book.family.get('mortgage',{}).get('loans',{})
    landlords=book.family.get('landlords',{})
    guests=landlords.get('guests',{})
    for key in list(shared_contracts()):
        tenant=services.household_manager().get(int(key))
        if not tenant or tenant is seller:continue
        for budget in shared_exit_plans(tenant,now,auction_zone=zone):
            if not budget['saved'] or sum(s.is_human for s in budget['guests'])>beds[0]:continue
            yield budget['guests'][0],(None,None,budget)
    if not landlords.get('stay'):
        for key,row in list(guests.items()):
            host=services.household_manager().get(int(key))
            if host is seller:continue
            candidate=guest_bid_plan(host,row,beds,now)
            if candidate:yield candidate
    for p in people:
        if not p or not estate_live(p) or not grown(p):continue
        h=p.household
        if h.home_zone_id or h is seller or h.funds.money<=5000:continue
        if str(h.id) in loans or str(h.id) in guests or not search_ready(h):continue
        if sum(s.is_human for s in h.sim_info_gen())>beds[0] or not story_allow('in',p):continue
        yield p,(None,None,dict(old=0,reserve=5000,saved=h.funds.money-5000))

def resident_terms(h,plan,price,zone,now):
    m,owner,budget=plan
    if 'guests' in budget:
        if budget['saved']>=price:return plan,None
        loan=mortgage_offer(None,None,price,budget,zone,now)
        if loan:return plan,loan
        return
    if buyout_late(h,now):return
    weekly=buyout_weekly(h)
    for row in unit_records():
        if h not in share_homes(row).values():continue
        if row.get('finance') and portfolio_due(row['finance'],now):return
        weekly+=share_weekly(row,h) if row.get('finance') else 0
    reserve=budget['reserve']+2*weekly
    saved=min(budget['saved'],h.funds.money-reserve)
    if saved>=price:return plan,None
    loan=mortgage_offer(h,m,price,dict(budget,saved=saved),zone,now)
    if loan and h.funds.money-loan['down']>=2*loan['weekly']+2*weekly:return plan,loan

def resident_close(seller,note,buyer,plan,price,loan,now):
    m,owner,budget=plan
    if budget.get('neighbor'):
        zone=note['zone']
        key=shared_bid_key(buyer.id,budget)
        def settle(dst):
            personal=dict(old=0,reserve=budget['reserve'],fromShared=buyer.id)
            return resident_close(seller,note,dst,(None,None,personal),price,loan,now)
        if shared_move(buyer,budget,zone,price,loan,now,settle,auction=True):return True
        lot=note['auction']
        lot['bids'].pop(key,None)
        lot.get('moves',{}).pop(key,None)
        auction_log(now,zone,'выезд от соседей отменён | ставка снята')
        return False
    if 'guests' in budget:return guest_auction_close(seller,note,buyer,budget,price,loan,now)
    old=budget['old']
    zid=note['zone']
    mgr=services.household_manager()
    svc=rental_service()
    before=seller.funds.money
    cash=buyer.funds.money
    charge=loan['down'] if loan else price
    net=before+price-(note['total']-note['paid'])
    if net>seller.funds.MAX_FUNDS or cash-charge<budget['reserve']:return False
    if not mortgage_title(seller,zid) or (buyer.home_zone_id or 0)!=old or not search_ready(buyer):return False
    if m is not None and (mgr.get_by_home_zone_id(old) is not buyer or not m.is_grace_period
            or services.business_service().get_business_manager_for_zone(old) is not m
            or svc.get_property_owner_household_id(old)!=owner.id or not m.is_unit_occupied()
            or not m.is_open or m.due_rent or m.overdue_rent or m.paid_rent_awaiting_transfer):return False
    state=book.family['ep15']
    try:
        market_balance(buyer,cash-charge)
        market_balance(seller,net)
        seller.clear_household_lot_ownership()
        if seller.home_zone_id or not rental_empty(zid):raise RuntimeError('seller release')
        if m is not None:
            svc.evict_tenant(buyer.id,lease_break=True)
            if buyer.home_zone_id or m.is_open or mgr.get_by_home_zone_id(old):raise RuntimeError('lease')
        buyer.move_into_zone(zid)
        if not mortgage_title(buyer,zid) or buyer.funds.money!=cash-charge or seller.funds.money!=net:
            raise RuntimeError('resident closing')
    except Exception as exc:
        if buyer.home_zone_id!=zid:
            def restore_seller():
                if not seller.home_zone_id and rental_empty(zid):seller.move_into_zone(zid)
                if not mortgage_title(seller,zid):raise RuntimeError('seller title')
                for s in seller.sim_info_gen():s.inject_into_inactive_zone(zid)
            def restore_tenant():
                if m is None:return
                if not buyer.home_zone_id and rental_empty(old):start_ep15_lease(buyer,old,owner,m,True)
                if buyer.home_zone_id!=old or not m.is_open:raise RuntimeError('tenant address')
                for s in buyer.sim_info_gen():s.inject_into_inactive_zone(old)
            for undo in (restore_seller,restore_tenant,lambda:market_balance(buyer,cash),lambda:market_balance(seller,before)):
                try:undo()
                except Exception as failure:
                    state['failure']='не удалось отменить сделку на аукционе #{}'.format(zid)
                    error(failure)
            if old and not buyer.home_zone_id:queue_evicted(buyer,old,now)
            raise
        # Never refund the purchase once the buyer has taken possession.
        state['failure']='нужна проверка адреса или оплаты #{}'.format(zid)
        error(exc)
    note['vacated']=True
    if loan:mortgage_open(buyer,loan,now)
    key=str(buyer.id)
    landlords=book.family.get('landlords',{})
    landlords.get('search',{}).pop(key,None)
    book.family.get('homebuy',{}).get('plans',{}).pop(key,None)
    book.family.setdefault('resale',{}).setdefault('cooldown',{})[key]=now+28*DAY
    previous=landlords.get('units',{}).get(str(old))
    if previous is not None:previous['hold']=now+DAY
    guard_effect(queue_evicted,seller,zid,now)
    for s in seller.sim_info_gen():guard_effect(s.inject_into_inactive_zone,0)
    for s in buyer.sim_info_gen():guard_effect(s.inject_into_inactive_zone,zid)
    origin='из аренды' if old else 'без прежнего адреса'
    if 'fromShared' in budget:origin='от соседей #{}'.format(budget['fromShared'])
    if 'fromHost' in budget:origin='от родных #{}'.format(budget['fromHost'])
    msg='семья #{} переехала в свой дом | {} | {} §'.format(key,origin,price)
    auction_log(now,zid,msg)
    landlord_log(book.family.setdefault('homebuy',{}),now,zid,msg)
    return True

def building_bids(now,people,note,h,zone,value,title,excluded,multi,residential=False):
    state=book.family.setdefault('ep15',dict(buildings={},next=now+DAY,buy=now+DAY))
    if state.get('noSales') or (not multi and state.get('noHouses')):return
    residents={}
    def candidates():
        lot=note['auction']
        if residential:
            for p,plan in auction_residents(now,people,h,zone,now>=lot['end']):
                residents[p.sim_id]=plan
                yield p
        for p in people:
            if not estate_live(p) or not grown(p) or pack_reserved(p):continue
            buyer=p.household
            if not buyer or buyer is h or buyer.id in excluded or buyer.funds.money<=5000:continue
            if not buyer.home_zone_id or p.sim_id in residents:continue
            if not block_party(buyer) or not mortgage_title(buyer,buyer.home_zone_id):continue
            if services.business_service().get_business_manager_for_zone(buyer.home_zone_id) is not None:continue
            yield p
    def terms(p,price):
        plan=residents.get(p.sim_id)
        if plan:return resident_terms(p.household,plan,price,zone,now)
        choice=portfolio_terms(p.household,state,price,now)
        if choice and not (multi and choice[1] and state.get('noBlockCredit')):return choice
    return auction_round(note,now,zone,title,value,candidates(),terms,residents if residential else None)

def auction_home(h,note,adult,now,people):
    zid=note['zone']
    if not story_allow('out',adult) or not mortgage_title(h,zid):return False
    if str(h.id) in book.family.get('landlords',{}).get('guests',{}):return False
    value=furnished_price(zid)
    desc=services.get_persistence_service().get_house_description_id(zid)
    if str(zid) in book.family.get('ep15',{}).get('buildings',{}):return False
    if not desc or value<=0 or services.get_plex_service().get_plex_zones_in_group(zid):return False
    while True:
        win=building_bids(now,people,note,h,zid,value,'дом',set(),False,residential=True)
        if not win:return False
        price,p,(choice,credit)=win
        buyer=p.household
        if not isinstance(choice,tuple):break
        lot=note['auction']
        count=len(lot['bids'])
        if resident_close(h,note,buyer,choice,price,credit,now):
            auction_sold(now,zid,p,price,credit)
            return True
        # A rejected split removes its own bid. Try the next family only
        # after a confirmed rollback and with a strictly smaller bid list.
        if not choice[2].get('neighbor') or len(lot['bids'])>=count:return False
        if not mortgage_title(h,zid) or not rehousing_enabled() or note.get('vacated'):return False
        lot.pop('next',None)
    state=book.family['ep15']
    before=h.funds.money
    net=before+price-(note['total']-note['paid'])
    if net>h.funds.MAX_FUNDS:return False
    record=dict(owner=buyer.id,units=[zid],price=price,lot=unit_lot(zid),acquired=now,
                detached=True,description=desc)
    if credit:record['finance']=credit
    try:
        h.clear_household_lot_ownership()
        if h.home_zone_id or not rental_empty(zid):raise RuntimeError('title not released')
        market_balance(h,net)
        if not detached_purchase(buyer,zid,price,desc,finance=credit,appraisal=value):
            raise RuntimeError('auction purchase rejected')
    except Exception:
        try:
            market_balance(h,before)
            if not h.home_zone_id and rental_empty(zid):h.move_into_zone(zid)
            if not mortgage_title(h,zid):raise RuntimeError('home not restored')
        except Exception:
            state['failure']='не подтверждён возврат дома #{}'.format(zid)
        raise
    state['buildings'][str(zid)]=record
    note['vacated']=True
    guard_effect(queue_evicted,h,zid,now)
    for sim in h.sim_info_gen():guard_effect(sim.inject_into_inactive_zone,0)
    auction_sold(now,zid,p,price,credit)
    return True

def auction_building(state,key,row,h,adult,now,people):
    if not block_party(h) or not story_allow('out',adult) or row.get('buyouts'):return
    note=row['finance']
    units=row['units']
    if row.get('detached'):
        if not detached_ready(row):return
        group=units
    else:
        group=next((g for u,g in rental_groups() if u==units),None)
        if not group:return
    snap=block_snapshot(row,h,inherit=True)
    if not snap or any(m.paid_rent_awaiting_transfer or (t and any(s.is_instanced() for s in t.sim_info_gen()))
                       for _,m,t,_,_ in snap[1]):return
    excluded={t.id for _,_,t,_,_ in snap[1] if t}
    excluded.update(x.id for x in share_homes(row).values())
    values=[furnished_price(z) for z in group]
    if any(v<0 or (z in units and not v) for z,v in zip(group,values)):return
    win=building_bids(now,people,note,h,int(key),sum(values),'арендное здание',excluded,len(units)>1)
    if not win:return
    price,p,(_,credit)=win
    proceeds=price-(note['total']-note['paid'])
    debit=credit['down'] if credit else price
    if not block_transfer(state,row,snap[0],snap[1],h,p.household,proceeds,now,auction_charge=debit):return
    row['price']=price
    if credit:row['finance']=credit
    else:row.pop('finance',None)
    auction_sold(now,int(key),p,price,credit)

def report_auctions(out,mode):
    now=clock()
    if book.status not in ('new','loaded','saved'):return out('Журнал недоступен')
    state=book.family.setdefault('auctions',{})
    if book.session is not services.sim_info_manager():return out('Мир ещё не загружен')
    if mode in ('off','on'):
        state['paused']=mode=='off'
        book.family['stamp']=now
    notes=list(book.family.get('mortgage',{}).get('loans',{}).values())
    for row in unit_records():
        if row.get('finance'):notes.append(row['finance'])
        notes.extend(row.get('buyouts',()))
    if mode=='off':
        for n in notes:
            n.pop('auction',None)
            n.pop('listed',None)
    lots=[n['auction'] for n in notes if n.get('auction')]
    out('Аукционы {} | лотов {}'.format('OFF' if state.get('paused') else 'ON',len(lots)))
    for lot in lots:
        bids=lot['bids']
        top=max((b[0] for b in bids.values()),default=lot['floor'])
        moves=sum(key in lot.get('moves',{}) for key in bids)
        neighbors=sum(key.startswith('shared:') for key in bids)
        visitors=sum(isinstance(lot.get('moves',{}).get(key),list) for key in bids)-neighbors
        out('{} #{} | {} § | семей {} | для проживания {} | у родных {} | с соседями {} | закрытие в день {}'.format(
            lot['title'],lot['zone'],top,len(bids),moves,visitors,neighbors,lot['end']//DAY+1))
    for day,zid,msg in reversed(state.get('actions',[])[-7:]):
        out('День {} | #{} | {}'.format(day,zid,msg))
