# One loan per household and primary address. All figures are whole simoleons.
def mortgage_offer(h,m,price,row,zid,now):
    state=book.family.get('mortgage',{})
    down=row['saved']
    if state.get('paused') or down*5<price or down>=price:return
    if str(h.id) in state.get('loans',{}):return
    principal=price-down
    total=principal+(principal+9)//10
    weekly=(total+15)//16
    if weekly>max(7*int(m.rent),row['reserve']//3):return
    return dict(zone=zid,price=price,down=down,total=total,weekly=weekly,paid=0,
                start=now,last=now,next=now+7*DAY,status='первый взнос через неделю')

def mortgage_open(h,loan,now):
    state=book.family.setdefault('mortgage',{})
    state.setdefault('loans',{})[str(h.id)]=loan
    book.family['stamp']=now
    landlord_log(state,now,loan['zone'],'семья #{} | взнос {} § | долг {} §'.format(h.id,loan['down'],loan['total']))

def mortgage_payment(h,row,amount):
    funds=h.funds
    before=funds.money
    amount=min(amount,max(0,before-1000))
    if not amount:return 0
    try:
        ok=funds.try_remove(amount,reason=funds.funds_transfer_loss_reason)
    finally:
        # Credit the actual debit even if a notification raised after payment.
        taken=min(amount,max(0,before-funds.money))
        row['paid']+=taken
    if not ok or taken!=amount:raise RuntimeError('mortgage debit not confirmed')
    return taken

def mortgage_title(h,zid):
    if h.home_zone_id!=zid or zid==services.current_zone_id():return False
    if str(zid) in book.family.get('properties',{}) or unit_reserved(zid):return False
    lot=property_lot(zid)
    return bool(lot and lot[0].household_id==h.id and not lot[1]-{h.id}
                and services.household_manager().get_by_home_zone_id(zid) is h)

def mortgage_repossess(h,row,adult,now):
    zid=row['zone']
    if not story_allow('out',adult) or not search_ready(h,True) or not mortgage_title(h,zid):return False
    if str(h.id) in book.family.get('landlords',{}).get('guests',{}):return False
    mgr=services.household_manager()
    try:
        mgr.move_household_out_of_lot(h,False,0)
        h.clear_household_lot_ownership()
    finally:
        if not h.home_zone_id:
            row['vacated']=True
            queue_evicted(h,zid,now)
    return not h.home_zone_id and not mgr.get_by_home_zone_id(zid)

def mortgage_step(state,key,row,now):
    mgr=services.household_manager()
    h=mgr.get(int(key))
    zid=row['zone']
    if not h:return 'семья больше не существует'
    if row.get('vacated') and not h.home_zone_id:
        queue_evicted(h,zid,now)
        if mgr.get_by_home_zone_id(zid) is h:return
        return 'дом изъят за просрочку'
    if h.home_zone_id!=zid:return 'адрес изменился, взыскание прекращено'
    if row['paid']>=row['total']:return 'ипотека погашена'
    adult=next((p for p in h.sim_info_gen() if grown(p) and estate_live(p)),None)
    if not adult or not story_allow(None,adult) or not mortgage_title(h,zid) or not search_ready(h,True):
        row['status']='пауза, семья занята или защищена'
        return
    week=7*DAY
    scheduled=min(row['total'],((now-row['start'])//week)*row['weekly'])
    due=scheduled-row['paid']
    row['next']=now+DAY
    if due>0:
        paid=mortgage_payment(h,row,due)
        if paid:
            landlord_log(state,now,zid,'семья #{} | платёж {} §'.format(key,paid))
        if row['paid']>=row['total']:return 'ипотека погашена'
    oldest=row['start']+(row['paid']//row['weekly']+1)*week
    if row['paid']>=scheduled:
        row.update(next=oldest,status='по графику')
        return
    late=max(0,(now-oldest)//DAY)
    row['status']='просрочка {} §, {} дн.'.format(scheduled-row['paid'],late)
    if late>=21 and not state.get('noLoss'):
        if mortgage_repossess(h,row,adult,now):return 'дом изъят за просрочку'
        row['status']+=' | выезд отложен'

def process_mortgages(now):
    state=book.family.get('mortgage',{})
    loans=state.get('loans',{})
    if not loans or book.session is not services.sim_info_manager() or book.status not in ('new','loaded','saved'):return
    stories=services.get_story_progression_service()
    active=(rehousing_enabled() and not state.get('paused') and rental_service() is not None
            and stories and stories.story_progression_enabled)
    for key,row in list(loans.items()):
        try:
            gap=max(0,now-row['last'])
            row['last']=now
            book.family['stamp']=now
            # Do not count time spent disabled or away from this save.
            household=services.household_manager().get(int(key))
            protected=household and household.home_zone_id==row['zone'] and not estate_home(household)
            if not active or gap>DAY or protected:
                row['start']+=gap
                row['next']+=gap
                continue
            if household and now>=row.get('earlyCheck',row['start']+DAY) and not book.family.get('resale',{}).get('noEarly'):
                row['earlyCheck']=now+DAY
                balance=row['total']-row['paid']
                if (balance>0 and now<row['start']+16*7*DAY
                        and household.funds.money>=balance+max(5000,2*row['weekly'])+2*buyout_weekly(household)+sum(
                            2*share_weekly(r,household) for r in unit_records() if r.get('finance'))
                        and mortgage_title(household,row['zone']) and search_ready(household,True)
                        and key not in book.family.get('landlords',{}).get('guests',{})):
                    adult=next((p for p in household.sim_info_gen() if grown(p) and estate_live(p)),None)
                    if adult and story_allow(None,adult):
                        mortgage_payment(household,row,balance)
                        if row['paid']==row['total']:
                            del loans[key]
                            msg='семья #{} | досрочно погашено {} §'.format(key,balance)
                            landlord_log(state,now,row['zone'],msg)
                            landlord_log(book.family.setdefault('resale',{}),now,row['zone'],msg)
                            continue
            if now<row['next']:continue
            result=mortgage_step(state,key,row,now)
            if result:
                del loans[key]
                landlord_log(state,now,row['zone'],'семья #{} | {}'.format(key,result))
            elif row['next']<=now:
                row['start']+=gap
                row['next']+=gap
        except Exception as exc:
            row.update(next=now+DAY,status='ошибка '+type(exc).__name__)
            landlord_log(state,now,row['zone'],row['status'])
            error(exc)

def report_mortgage(out,mode):
    now=clock()
    if book.status not in ('new','loaded','saved'):return out('Журнал недоступен')
    state=book.family.setdefault('mortgage',{})
    if mode in ('on','off','losson','lossoff'):
        if mode in ('on','off'):state['paused']=mode=='off'
        else:state['noLoss']=mode=='lossoff'
        book.family['stamp']=now
    loans=state.get('loans',{})
    out('Ипотека {} | изъятие {} | кредитов {}'.format('OFF' if state.get('paused') else 'ON',
        'OFF' if state.get('noLoss') else 'ON',len(loans)))
    for key,row in list(loans.items())[:8]:
        out('#{} | остаток {} § | {} §/нед. | {}'.format(key,row['total']-row['paid'],row['weekly'],row['status']))
    for day,zid,msg in reversed(state.get('actions',[])[-6:]):
        out('День {} | дом #{} | {}'.format(day,zid,msg))
