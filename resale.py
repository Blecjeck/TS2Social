def resale_family(h,now,state,offers,buyers,profiles=None):
    from story_progression.story_progression_lot_selection import StoryProgressionLotSelection as Lots
    old=h.home_zone_id
    key=str(h.id)
    if not old or not estate_home(h) or not search_ready(h):return
    if key in book.family.get('landlords',{}).get('guests',{}):return
    loans=book.family.get('mortgage',{})
    loan=loans.get('loans',{}).get(key)
    if loan and (loan.get('auction') or (not loans.get('noLoss') and not book.family.get('auctions',{}).get('paused') and
            now-loan['start']>=(loan['paid']//loan['weekly']+4)*7*DAY)):return
    if loan and (loan['zone']!=old or loans.get('paused') or loan.get('vacated')):return
    if not mortgage_title(h,old):return
    people=list(h.sim_info_gen())
    adult=next((p for p in people if grown(p) and estate_live(p)),None)
    if not adult or not story_allow('out',adult) or not story_allow('in',adult):return
    debt=loan['total']-loan['paid'] if loan else 0
    beds=Lots.get_household_templates_and_bed_data(old)
    if not beds or not beds[0]:return
    size=sum(p.is_human for p in people)
    crowded=beds[0]<size
    large=beds[0]>=size+2
    due=0
    if loan:
        if now-loan['last']>DAY:return
        due=min(loan['total'],((now-loan['start'])//(7*DAY))*loan['weekly'])-loan['paid']
    behind=due>max(0,h.funds.money-1000)
    buyer_only=beds[0]==size and not behind
    if not (crowded or large or behind or (profiles is not None and
            (beds[0]>size or (not state.get('noDirect') and not book.family.get('ep15',{}).get('noHouses'))))):return
    if not behind and now<state.get('cooldown',{}).get(key,0):return
    value=furnished_price(old)
    if not 0<value<=h.funds.MAX_FUNDS:return
    if buyer_only:
        profiles.append(dict(zone=old,h=h,size=size,beds=beds[0],cash=h.funds.money,debt=debt,
                             value=value,behind=False,overdue=due>0,buyerOnly=True))
        return
    listings=state.setdefault('listings',{})
    listing=listings.get(key)
    if not listing or listing['zone']!=old:
        listing=listings[key]=dict(zone=old,since=now)
    days=max(0,(now-listing['since'])//DAY)
    ask=value*max(90,(98 if behind else 105)-days*2)//100
    listing.update(value=value,ask=ask,seen=now,bids=0,status='поиск замены')
    if profiles is not None:
        profiles.append(dict(listing,h=h,size=size,beds=beds[0],cash=h.funds.money,debt=debt,behind=behind,overdue=due>0))
    budget=h.funds.money+ask-debt-3000
    if budget<=0:return
    if not offers:
        market=book.family.get('ep15',{})
        options=[]
        for price,zid,desc in detached_candidates(dict(buildings=market.get('buildings',{}))):
            data=Lots.get_household_templates_and_bed_data(zid)
            if data and data[0]:options.append((price,zid,desc,data[0]))
        offers.append(sorted(options))
    if profiles is not None:return
    for price,zid,desc,count in offers[0]:
        if price>budget:break
        if count<size or not rental_empty(zid):continue
        if behind:
            if price>=value:continue
            reason='снижение долговой нагрузки'
        elif crowded:reason='не хватало кроватей'
        else:
            if count>=beds[0] or price*10>value*9:continue
            reason='меньший дом и экономия'
        minimum=max(1,price+debt+3000-h.funds.money,value*(80 if behind else 88)//100)
        if behind:minimum=max(minimum,price+1)
        elif not crowded:minimum=max(minimum,(price*10+8)//9)
        if minimum>ask:continue
        bid=market_negotiate(h,listing,buyers,beds[0],minimum,now)
        if not bid:return
        if not market_close(h,listing,bid,(price,zid,desc),debt,state,now):return
        listings.pop(key,None)
        if loan:
            del loans['loans'][key]
            landlord_log(loans,now,old,'семья #{} | при продаже погашено {} §'.format(key,debt))
        state.setdefault('cooldown',{})[key]=now+28*DAY
        landlord_log(state,now,zid,'семья #{} | новое жильё {} § | погашено {} § | {}'.format(
            key,price,debt,reason))
        return True
    if state.get('noOwners'):listings.pop(key,None)
    else:listing['status']='поиск обмена'

def process_resale(now,people):
    if not rehousing_enabled() or book.family.get('homebuy',{}).get('paused'):return
    state=book.family.setdefault('resale',{})
    if state.get('paused') or state.get('failure') or rental_service() is None:return
    if state.get('retryAfter',0)>now:return
    daily=now>=state.get('next',0)
    listings=state.setdefault('listings',{})
    if not daily and not listings:return
    stories=services.get_story_progression_service()
    if not stories or not stories.story_progression_enabled:return
    buyers=list(market_buyers(now))
    if daily:buyers.extend(unhoused_buyers(people,now))
    if not daily and not buyers:return
    if daily:state['next']=now+DAY
    book.family['stamp']=now
    for key,until in list(state.get('cooldown',{}).items()):
        if now>=until:del state['cooldown'][key]
    loans=book.family.get('mortgage',{}).get('loans',{})
    homes={p.household_id:p.household for p in people if p and p.household and grown(p) and p.is_npc}
    if not daily:homes={k:v for k,v in homes.items() if str(k) in listings}
    offers=[]
    if not state.get('noOwners'):
        profiles=[]
        for h in homes.values():
            try:resale_family(h,now,state,offers,buyers,profiles)
            except Exception as exc:error(exc)
        sellers=[p for p in profiles if not p.get('buyerOnly')]
        try:
            if not (daily and direct_market(profiles,offers,state,now)):
                owner_market(sellers,offers,buyers,state,now)
        except Exception as exc:
            landlord_log(state,now,0,'сделка собственников отменена | '+type(exc).__name__)
            error(exc)
            return
        if state.get('failure') or state.get('retryAfter',0)>now:return
        homes={p['h'].id:p['h'] for p in sellers if p['zone']==p['h'].home_zone_id}
    for hid,h in sorted(homes.items(),key=lambda pair:str(pair[0]) not in loans):
        try:
            resale_family(h,now,state,offers,buyers)
            if state.get('failure'):break
        except Exception as exc:
            landlord_log(state,now,h.home_zone_id,'семья #{} | ошибка {}'.format(hid,type(exc).__name__))
            error(exc)
            if state.get('failure'):break
    if daily:
        for key,item in list(listings.items()):
            if item['seen']!=now:del listings[key]

def report_resale(out,mode):
    now=clock()
    if book.status not in ('new','loaded','saved'):return out('Журнал недоступен')
    state=book.family.setdefault('resale',{})
    if mode in ('directon','directoff'):
        state['noDirect']=mode=='directoff'
        book.family['stamp']=now
    if mode in ('ownerson','ownersoff'):
        state['noOwners']=mode=='ownersoff'
        book.family['stamp']=now
    if mode in ('on','off','earlyon','earlyoff'):
        if mode in ('on','off'):state['paused']=mode=='off'
        else:state['noEarly']=mode=='earlyoff'
        book.family['stamp']=now
    out('Продажа {} | досрочная выплата из накоплений {}'.format(
        'OFF' if state.get('paused') or state.get('failure') else 'ON','OFF' if state.get('noEarly') else 'ON'))
    if state.get('failure'):out(state['failure'])
    direct=not (state.get('noOwners') or state.get('paused') or state.get('failure') or
                state.get('noDirect') or book.family.get('ep15',{}).get('noHouses'))
    out('Покупка с сохранением дома '+('ON' if direct else 'OFF'))
    out('Сделки собственников '+('OFF' if state.get('noOwners') or state.get('paused') or state.get('failure') else 'ON'))
    listings=state.get('listings',{})
    out('Домов на продаже | {}'.format(len(listings)))
    for key,item in list(listings.items())[:5]:
        out('Дом #{} | {} § | ставок {} | {}'.format(item['zone'],item['ask'],item['bids'],item['status']))
    for day,zid,msg in reversed(state.get('actions',[])[-8:]):
        out('День {} | дом #{} | {}'.format(day,zid,msg))
