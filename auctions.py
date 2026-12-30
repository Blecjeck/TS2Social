# Bids persist on the secured note. Resolve game objects and credit anew at closing.
def auction_log(now,zid,text):
    landlord_log(book.family.setdefault('auctions',{}),now,zid,text)

def auction_round(note,now,zid,title,value,candidates,terms):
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
        if key in eligible:continue
        if key in bids and bids[key][1]!=p.sim_id:continue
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
        highest=key
    if highest:auction_log(now,zid,'лидер #{} | {} § | семей {}'.format(highest,bids[highest][0],len(bids)))

def auction_sold(now,zid,p,price,credit):
    auction_log(now,zid,'победитель #{} | {} § | {}'.format(p.household_id,price,
        'взнос {} §, ипотека {} §/нед.'.format(credit['down'],credit['weekly']) if credit else 'без кредита'))

def building_bids(now,people,note,h,zone,value,title,excluded,multi):
    state=book.family.setdefault('ep15',dict(buildings={},next=now+DAY,buy=now+DAY))
    if state.get('noSales') or (not multi and state.get('noHouses')):return
    def candidates():
        for p in people:
            if not estate_live(p) or not grown(p) or pack_reserved(p):continue
            buyer=p.household
            if not buyer or buyer is h or buyer.id in excluded or buyer.funds.money<=5000:continue
            if not block_party(buyer) or not mortgage_title(buyer,buyer.home_zone_id):continue
            yield p
    def terms(p,price):
        choice=portfolio_terms(p.household,state,price,now)
        if choice and not (multi and choice[1] and state.get('noBlockCredit')):return choice
    return auction_round(note,now,zone,title,value,candidates(),terms)

def auction_home(h,note,adult,now,people):
    zid=note['zone']
    if not story_allow('out',adult) or not mortgage_title(h,zid):return False
    if str(h.id) in book.family.get('landlords',{}).get('guests',{}):return False
    value=furnished_price(zid)
    desc=services.get_persistence_service().get_house_description_id(zid)
    if str(zid) in book.family.get('ep15',{}).get('buildings',{}):return False
    if not desc or value<=0 or services.get_plex_service().get_plex_zones_in_group(zid):return False
    win=building_bids(now,people,note,h,zid,value,'дом',set(),False)
    if not win:return False
    price,p,(_,credit)=win
    buyer=p.household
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
        out('{} #{} | {} § | семей {} | закрытие в день {}'.format(
            lot['title'],lot['zone'],top,len(bids),lot['end']//DAY+1))
    for day,zid,msg in reversed(state.get('actions',[])[-7:]):
        out('День {} | #{} | {}'.format(day,zid,msg))
