# Profiles exist only for this pass. Save IDs and loan terms, never game objects.
def owner_current(p):
    h=p['h']
    loan=book.family.get('mortgage',{}).get('loans',{}).get(str(h.id))
    return (h.funds.money==p['cash'] and mortgage_title(h,p['zone']) and search_ready(h)
            and furnished_price(p['zone'])==p['value']
            and (loan['total']-loan['paid'] if loan else 0)==p['debt'])

def owner_price(p):
    # Opening bid at 94% of asking, then meet halfway, up to appraised value.
    return max(1,min(p['value'],(p['ask']+p['ask']*94//100+1)//2))

def owner_fit(p,beds,price,proceeds):
    if beds<p['size']:return False
    if p['behind']:return price<proceeds
    if p['beds']<p['size']:return True
    return beds<p['beds'] and price*10<=proceeds*9

def owner_finance(p,proceeds,price,zid,now):
    # Pay off the previous note first. Never transfer another family's debt.
    available=p['cash']+proceeds-p['debt']
    if available-price>=3000:
        if available-price<=p['h'].funds.MAX_FUNDS:return available-price,None
        return
    if p['overdue'] or book.family.get('mortgage',{}).get('paused'):return
    down=available-3000
    if down*5<price:return
    principal=price-down
    total=principal+(principal+9)//10
    weekly=(total+15)//16
    if weekly>1000:return
    return 3000,dict(zone=zid,price=price,down=down,total=total,weekly=weekly,paid=0,
                     start=now,last=now,next=now+7*DAY,status='первый взнос через неделю')

def owner_finish(p,plan,state,now):
    key=str(p['h'].id)
    loans=book.family.get('mortgage',{})
    if loans.get('loans',{}).pop(key,None):
        landlord_log(loans,now,p['zone'],'семья #{} | закрыт долг {} §'.format(key,p['debt']))
    if plan[1]:mortgage_open(p['h'],plan[1],now)
    state['listings'].pop(key,None)
    state.setdefault('cooldown',{})[key]=now+28*DAY

def owner_restore(p):
    h=p['h']
    zid=p['zone']
    try:
        if h.home_zone_id!=zid:
            if not rental_empty(zid):raise RuntimeError('original home occupied')
            h.move_into_zone(zid)
        if not mortgage_title(h,zid):
            lot=property_lot(zid)
            if lot and not lot[0].household_id and not lot[1]:h.set_household_lot_ownership(zone_id=zid)
        if not mortgage_title(h,zid):raise RuntimeError('title restore failed')
        for sim in h.sim_info_gen():sim.inject_into_inactive_zone(zid)
    finally:market_balance(h,p['cash'])

def owner_swap(a,b,state,now):
    x,y=owner_price(a),owner_price(b)
    if a['zone']==b['zone']:return False
    if not owner_fit(a,b['beds'],y,x) or not owner_fit(b,a['beds'],x,y):return False
    left,right=a['h'],b['h']
    pa=owner_finance(a,x,y,b['zone'],now)
    pb=owner_finance(b,y,x,a['zone'],now)
    if not pa or not pb or not owner_current(a) or not owner_current(b):return False
    try:
        market_balance(left,pa[0])
        market_balance(right,pb[0])
        left.clear_household_lot_ownership()
        if left.home_zone_id or not rental_empty(a['zone']):raise RuntimeError('release')
        right.move_into_zone(a['zone'])
        if not mortgage_title(right,a['zone']) or not rental_empty(b['zone']):raise RuntimeError('first move')
        left.move_into_zone(b['zone'])
        if (not mortgage_title(left,b['zone']) or not mortgage_title(right,a['zone'])
                or left.funds.money!=pa[0] or right.funds.money!=pb[0]):raise RuntimeError('swap')
    except Exception:
        def release():
            if left.home_zone_id==b['zone']:left.clear_household_lot_ownership()
        for undo in (release,lambda:owner_restore(b),lambda:owner_restore(a)):
            try:undo()
            except Exception as exc:
                state['failure']='не удалось отменить обмен #{} и #{}'.format(left.id,right.id)
                error(exc)
        raise
    owner_finish(a,pa,state,now)
    owner_finish(b,pb,state,now)
    payer,payee=(left,right) if y>x else (right,left)
    landlord_log(state,now,a['zone'],'обмен с домом #{} | {} и {} § | доплата #{} → #{} {} §'.format(
        b['zone'],x,y,payer.id,payee.id,abs(y-x)))
    return True

def owner_chain(a,b,offers,buyers,state,now):
    # A moves to a vacant home. B buys A's home. A tenant buys B's home.
    agreed=owner_price(a)
    if a['zone']==b['zone'] or a['beds']<b['size'] or not buyers or not offers:return False
    bid=market_negotiate(b['h'],dict(b),[r for r in buyers if r[2] is not a['h']],b['beds'],
                         max(1,b['value']*(80 if b['behind'] else 88)//100),now)
    if not bid:return False
    proceeds=bid[0][0]
    if not owner_fit(b,a['beds'],agreed,proceeds):return False
    plan=owner_finance(b,proceeds,agreed,a['zone'],now)
    if not plan or not owner_current(b):return False
    for cost,zid,desc,count in offers[0]:
        if not owner_fit(a,count,cost,agreed) or not rental_empty(zid):continue
        net=a['cash']+agreed-a['debt']-cost
        if net<3000:break
        if not owner_current(a):return False
        if not market_close(a['h'],a,bid,(cost,zid,desc),a['debt'],state,now,(b,agreed,plan)):continue
        owner_finish(a,(net,None),state,now)
        owner_finish(b,plan,state,now)
        landlord_log(state,now,a['zone'],'#{} купила дом у #{} за {} § | новое жильё продавца #{}'.format(
            b['h'].id,a['h'].id,agreed,zid))
        return True
    return False

def owner_market(profiles,offers,buyers,state,now):
    for p in profiles:
        if p['beds']<p['size']:continue
        for q in profiles:
            if p is not q and owner_swap(p,q,state,now):return True
    if buyers:
        for p in profiles:
            for q in profiles:
                if p is not q and owner_chain(p,q,offers,buyers,state,now):return True
