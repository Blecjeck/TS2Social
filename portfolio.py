# Each rental loan lives on its building. The primary mortgage stays separate.
def portfolio_due(note,now):
    weeks=max(0,(now-note['start'])//(7*DAY))
    if note.get('schedule'):
        return max(0,sum(note['schedule'][:weeks])-note['paid'])
    return max(0,min(note['total'],weeks*note['weekly'])-note['paid'])

def portfolio_terms(h,state,price,now,assume=None):
    key=str(h.id)
    mortgage=book.family.get('mortgage',{})
    primary=mortgage.get('loans',{}).get(key)
    if buyout_late(h,now):return
    weekly=buyout_weekly(h)
    if primary:
        if primary['zone']!=h.home_zone_id or portfolio_due(primary,now):return
        weekly+=primary['weekly']
    owned=[r for r in state['buildings'].values() if r['owner']==h.id or h in share_homes(r).values()]
    if owned and state.get('singleOnly'):return
    for r in owned:
        if r.get('layoutBlocked') or now<r.get('acquired',-7*DAY)+7*DAY:return
        for z in r['units']:
            m=services.business_service().get_business_manager_for_zone(z)
            if not m or m.owner_household_id!=r['owner'] or not m.is_open or not m.is_unit_occupied():return
        note=r.get('finance')
        if note:
            if portfolio_due(note,now):return
            weekly+=share_weekly(r,h)
    # Keep two instalments of every loan in addition to living expenses.
    available=h.funds.money-5000-2*weekly
    if assume is not None:
        if mortgage.get('paused') and assume:return
        reserve=2*assume['weekly']+portfolio_due(assume,now) if assume else 0
        if available>=price+reserve:return len(owned),None
        return
    if available>=price:return len(owned),None
    if mortgage.get('paused') or state.get('noFinance') or available<=0:return
    down=(price+3)//4
    principal=price-down
    total=principal+(principal+9)//10
    payment=(total+15)//16
    if payment<=0 or available<down+2*payment:return
    return len(owned),dict(down=down,total=total,paid=0,weekly=payment,start=now,
                           last=now,next=now+7*DAY,status='по графику')

def portfolio_buyer(people,state,price,now,multi=False):
    best=None
    checked=set()
    for p in people:
        if not grown(p) or not estate_live(p) or pack_reserved(p):continue
        h=p.household
        if h.id in checked or not h.home_zone_id or h.funds.money<5000+(price+3)//4:continue
        checked.add(h.id)
        if not search_ready(h,True) or not story_allow(None,p) or not mortgage_title(h,h.home_zone_id):continue
        if str(h.id) in book.family.get('landlords',{}).get('guests',{}):continue
        terms=portfolio_terms(h,state,price,now)
        if not terms:continue
        count,note=terms
        traits=' '.join(label(t) for member in h.sim_info_gen() if grown(member) for t in member.get_traits())
        interest=any(k in traits for k in ('materialistic','ambitious','businesssavvy','entrepreneur'))
        if not multi and not count and not interest and h.funds.money<price//2+5000:continue
        if multi and note and state.get('noBlockCredit'):continue
        rank=(interest or count>0,h.funds.money,-h.id)
        if not best or rank>best[0]:best=rank,h,note
    if best:return best[1:]

def portfolio_step(state,key,r,now,active,people):
    note=r['finance']
    gap=max(0,now-note['last'])
    note['last']=now
    h=services.household_manager().get(r['owner'])
    bs=services.business_service()
    managers=[bs.get_business_manager_for_zone(z) for z in r['units']]
    if (not active or gap>DAY or not estate_home(h) or r.get('layoutBlocked') or not managers
            or (r.get('shares') and not share_homes(r))
            or any(not m or m.owner_household_id!=r['owner'] for m in managers)):
        note['start']+=gap
        note['next']+=gap
        return
    if now<note['next']:return
    adult=next((p for p in h.sim_info_gen() if grown(p) and estate_live(p) and not pack_reserved(p)),None)
    if not adult or not story_allow(None,adult):
        note['start']+=gap
        note['next']+=gap
        return
    note['next']=now+DAY
    due=portfolio_due(note,now)
    if due and r.get('shares'):
        share_payment(state,key,r,due,now)
    elif due:
        amount=mortgage_payment(h,note,due)
        if amount:landlord_log(state,now,int(key),'семья #{} | платёж {} §'.format(h.id,amount))
    if note['paid']>=note['total']:
        del r['finance']
        landlord_log(state,now,int(key),'семья #{} | кредит за дом погашен'.format(h.id))
        return
    oldest=note['start']+(note['paid']//note['weekly']+1)*7*DAY
    due=portfolio_due(note,now)
    if not due or now-oldest<21*DAY:note.pop('auction',None)
    if not due:
        note.update(next=oldest,status='по графику')
        return
    late=max(0,(now-oldest)//DAY)
    note['status']='просрочка {} §, {} дн.'.format(due,late)
    if late<21 or book.family.get('mortgage',{}).get('noLoss') or any(r.get('rentPending',{}).values()):return
    auction_building(state,key,r,h,adult,now,people)

def process_portfolio(now,people):
    if book.session is not services.sim_info_manager() or book.status not in ('new','loaded','saved'):return
    state=book.family.get('ep15',{})
    stories=services.get_story_progression_service()
    active=(rehousing_enabled() and not book.family.get('mortgage',{}).get('paused')
            and stories and stories.story_progression_enabled and rental_service() is not None)
    for key,r in list(state.get('buildings',{}).items()):
        if not r.get('finance'):continue
        book.family['stamp']=now
        try:portfolio_step(state,key,r,now,active,people)
        except Exception as exc:
            if r.get('finance'):r['finance'].update(next=now+DAY,status='ошибка '+type(exc).__name__)
            error(exc)

def report_portfolio(out,mode):
    now=clock()
    if book.status not in ('new','loaded','saved'):return out('Журнал недоступен')
    state=book.family.setdefault('ep15',dict(buildings={},next=now+DAY,buy=now+DAY))
    if mode in ('inheriton','inheritoff'):
        state['noInheritance']=mode=='inheritoff'
        book.family['stamp']=now
    out('Наследование зданий '+('OFF' if state.get('noInheritance') else 'ON'))
    if mode in ('saleson','salesoff'):
        state['noSales']=mode=='salesoff'
        book.family['stamp']=now
    out('Продажа зданий с жильцами '+('OFF' if state.get('noSales') else 'ON'))
    if mode in ('blockson','blocksoff'):
        state['noBlockCredit']=mode=='blocksoff'
        book.family['stamp']=now
    if mode in ('on','off','crediton','creditoff'):
        if mode in ('on','off'):state['singleOnly']=mode=='off'
        else:state['noFinance']=mode=='creditoff'
        book.family['stamp']=now
    out('Несколько домов {} | новые кредиты {}'.format('OFF' if state.get('singleOnly') else 'ON',
        'OFF' if state.get('noFinance') or book.family.get('mortgage',{}).get('paused') else 'ON'))
    out('Ипотека зданий '+('OFF' if state.get('noBlockCredit') or state.get('noFinance')
        or book.family.get('mortgage',{}).get('paused') else 'ON'))
    groups={}
    for key,r in state['buildings'].items():groups.setdefault(r['owner'],[]).append((key,r))
    for owner,rows in sorted(groups.items(),key=lambda pair:-len(pair[1]))[:8]:
        notes=[r['finance'] for _,r in rows if r.get('finance')]
        out('Семья #{} | зданий {} | долг {} § | {} §/нед.'.format(owner,len(rows),
            sum(n['total']-n['paid'] for n in notes),sum(n['weekly'] for n in notes)))
        for key,r in rows:
            if len(r['units'])>1:
                mgr=services.household_manager()
                tenants={t.id for z in r['units'] for t in (mgr.get_by_home_zone_id(z),) if t and t.id!=owner}
                out('Здание #{} | квартир {} | семей {}'.format(key,len(r['units']),len(tenants)))
            n=r.get('finance')
            if n:out('Дом #{} | осталось {} § | {} §/нед. | {}'.format(key,n['total']-n['paid'],n['weekly'],n['status']))
    for day,zid,msg in reversed(state.get('actions',[])[-5:]):
        out('День {} | дом #{} | {}'.format(day,zid,msg))
