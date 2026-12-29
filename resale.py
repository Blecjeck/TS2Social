# Settle a primary-home sale and replacement as a single net transaction.
def resale_settle(h,old,value,offer,debt):
    price,zid,desc=offer
    funds=h.funds
    before=funds.money
    delta=value-debt-price
    if not 3000<=before+delta<=funds.MAX_FUNDS:return False
    if not mortgage_title(h,old) or furnished_price(old)!=value:return False
    if unit_reserved(zid) or detached_offer(zid)!=(price,desc):return False
    try:
        if delta<0:
            if not funds.try_remove(-delta,reason=funds.funds_transfer_loss_reason):
                raise RuntimeError('replacement debit rejected')
        elif delta>0:
            funds.add(delta,reason=funds.funds_transfer_gain_reason)
        if funds.money!=before+delta:raise RuntimeError('sale balance mismatch')
        if h.home_zone_id!=old or not rental_empty(zid):raise RuntimeError('listing changed')
        # Household.move_into_zone clears the previous title itself.
        h.move_into_zone(zid)
        if h.home_zone_id!=zid:raise RuntimeError('move rejected')
    except Exception as exc:
        if h.home_zone_id!=zid:
            if funds.money<before:funds.add(before-funds.money,reason=funds.funds_transfer_gain_reason)
            elif funds.money>before:funds.try_remove(funds.money-before,reason=funds.funds_transfer_loss_reason)
            if h.home_zone_id in (0,old):
                if not h.home_zone_id and rental_empty(old):h.move_into_zone(old)
                if h.home_zone_id==old:
                    if rental_empty(old):h.set_household_lot_ownership(zone_id=old)
                    for p in h.sim_info_gen():guard_effect(p.inject_into_inactive_zone,old)
            raise
        # The address was committed before a notification failed.
        error(exc)
        return 'ошибка уведомления после смены адреса'
    try:
        if not mortgage_title(h,zid) or not rental_empty(old) or funds.money!=before+delta:
            return 'игра не подтвердила смену владельца или баланс'
    except Exception as exc:
        error(exc)
        return 'ошибка проверки адреса'
    return True

def resale_family(h,now,state,offers):
    from story_progression.story_progression_lot_selection import StoryProgressionLotSelection as Lots
    old=h.home_zone_id
    key=str(h.id)
    if not old or not estate_home(h) or not search_ready(h):return
    if key in book.family.get('landlords',{}).get('guests',{}):return
    loans=book.family.get('mortgage',{})
    loan=loans.get('loans',{}).get(key)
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
    if not (crowded or large or behind):return
    if not behind and now<state.get('cooldown',{}).get(key,0):return
    value=furnished_price(old)
    if not 0<value<=h.funds.MAX_FUNDS:return
    budget=h.funds.money+value-debt-3000
    if budget<=0:return
    if not offers:
        market=book.family.get('ep15',{})
        options=[]
        for price,zid,desc in detached_candidates(dict(buildings=market.get('buildings',{}))):
            data=Lots.get_household_templates_and_bed_data(zid)
            if data and data[0]:options.append((price,zid,desc,data[0]))
        offers.append(sorted(options))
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
        result=resale_settle(h,old,value,(price,zid,desc),debt)
        if not result:continue
        if h.home_zone_id==zid and loan:
            del loans['loans'][key]
            landlord_log(loans,now,old,'семья #{} | при продаже погашено {} §'.format(key,debt))
        state.setdefault('cooldown',{})[key]=now+28*DAY
        if result is not True:state['failure']=str(result)
        landlord_log(state,now,zid,'семья #{} | дом #{} за {} § → {} § | долг {} § | {}'.format(
            key,old,value,price,debt,reason if result is True else result))
        return True

def process_resale(now,people):
    if not rehousing_enabled() or book.family.get('homebuy',{}).get('paused'):return
    state=book.family.setdefault('resale',{})
    if state.get('paused') or state.get('failure') or now<state.get('next',0):return
    stories=services.get_story_progression_service()
    if not stories or not stories.story_progression_enabled:return
    state['next']=now+DAY
    book.family['stamp']=now
    for key,until in list(state.get('cooldown',{}).items()):
        if now>=until:del state['cooldown'][key]
    loans=book.family.get('mortgage',{}).get('loans',{})
    homes={p.household_id:p.household for p in people if p and p.household and grown(p) and p.is_npc}
    offers=[]
    moved=False
    for hid,h in sorted(homes.items(),key=lambda pair:str(pair[0]) not in loans):
        if moved and str(hid) not in loans:break
        try:
            if resale_family(h,now,state,offers):moved=True
            if state.get('failure'):break
        except Exception as exc:
            landlord_log(state,now,h.home_zone_id,'семья #{} | ошибка {}'.format(hid,type(exc).__name__))
            error(exc)

def report_resale(out,mode):
    now=clock()
    if book.status not in ('new','loaded','saved'):return out('Журнал недоступен')
    state=book.family.setdefault('resale',{})
    if mode in ('on','off','earlyon','earlyoff'):
        if mode in ('on','off'):state['paused']=mode=='off'
        else:state['noEarly']=mode=='earlyoff'
        book.family['stamp']=now
    out('Продажа {} | досрочная выплата из накоплений {}'.format(
        'OFF' if state.get('paused') or state.get('failure') else 'ON','OFF' if state.get('noEarly') else 'ON'))
    if state.get('failure'):out(state['failure'])
    for day,zid,msg in reversed(state.get('actions',[])[-8:]):
        out('День {} | дом #{} | {}'.format(day,zid,msg))
