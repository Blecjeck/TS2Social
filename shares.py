# Keys are Sim IDs, not household IDs. Siblings can later move apart.
def share_split(amount,weights,turn=0):
    total=sum(weights.values())
    parts={k:amount*w//total for k,w in weights.items()}
    keys=sorted(weights)
    offset=turn%len(keys)
    order=sorted(keys[offset:]+keys[:offset],key=lambda k:-(amount*weights[k]%total))
    for k in order[:amount-sum(parts.values())]:parts[k]+=1
    return parts

def share_homes(row):
    homes={}
    for sid in row.get('shares',{}):
        p=estate_person(int(sid))
        if not estate_live(p) or not grown(p):return {}
        homes[sid]=p.household
    return homes

def share_heirs(tx,row,primary=None):
    excluded={t.id for z in row['units'] for t in (services.household_manager().get_by_home_zone_id(z),) if t}
    for tier in tx['kin']:
        ids=[]
        for sid in sorted(tier):
            p=estate_person(sid)
            if not estate_live(p) or not grown(p) or pack_reserved(p) or p is tx['owner']:continue
            if p.household_id in excluded or getattr(p.household,'is_dependent_household',False):continue
            ids.append(str(sid))
        if ids:break
    else:ids=[]
    if primary and str(primary.sim_id) not in ids:ids.append(str(primary.sim_id))
    return ids

def inherit_shares(tx,key,row,primary=None):
    old=row.get('shares',{})
    dead=str(tx['owner'].sim_id)
    if old and dead not in old:return
    ids=share_heirs(tx,row,primary if not old else None)
    if not old:
        if len(ids)<2:return
        weights={sid:1 for sid in ids}
    else:
        if not ids:ids=[sid for sid in old if sid!=dead]
        if not ids:return
        inherit_buyouts(row,dead,ids)
        weights={sid:w*len(ids) for sid,w in old.items() if sid!=dead}
        for sid in ids:weights[sid]=weights.get(sid,0)+old[dead]
        import math
        factor=0
        for w in weights.values():factor=math.gcd(factor,w)
        weights={sid:w//factor for sid,w in weights.items()}
        for field in ('rentPending','shareDue'):
            ledger=row.get(field,{})
            amount=ledger.pop(dead,0)
            for sid,part in share_split(amount,{i:1 for i in ids}).items():
                ledger[sid]=ledger.get(sid,0)+part
    row['shares']=weights
    row['heirs']=list(dict.fromkeys(list(row.get('heirs',()))+ids))
    row.pop('stakeOffer',None)
    row['stakeAfter']=tx['time']+7*DAY
    for sid in ids:
        if primary and sid==str(primary.sim_id):continue
        tx.setdefault('assets',[]).append((int(sid),'доля дома #{}'.format(key),
            '{}/{}'.format(weights[sid],sum(weights.values()))))
        guard_effect(remember_story,int(sid),'inherited',int(dead),int(sid),tx['time'])
    tx['notes'].append('дом #{} | долей {}'.format(key,len(weights)))

def inherit_secondary_shares(tx):
    done={key for key,*_ in tx.get('blockEstates',())}
    for key,row in book.family.get('ep15',{}).get('buildings',{}).items():
        if key not in done and str(tx['owner'].sim_id) in row.get('shares',{}):
            inherit_shares(tx,key,row)

def install_share_rent():
    from multi_unit.rental_unit_manager import RentalUnitManager
    original=RentalUnitManager.get_rent_to_cache_for_payment
    def collect(m,*args,**kwargs):
        amount=original(m,*args,**kwargs)
        try:
            if not amount or amount<0 or not rehousing_enabled():return amount
            if not estate_home(services.household_manager().get(m.owner_household_id)):return amount
            for row in unit_records():
                if not row.get('shares') or row['owner']!=m.owner_household_id or m.business_zone_id not in row['units']:continue
                turn=row.get('rentTurn',0)
                parts=share_split(int(amount),row['shares'],turn)
                pending=dict(row.get('rentPending',{}))
                for sid,v in parts.items():pending[sid]=pending.get(sid,0)+v
                book.family['stamp']=int(services.time_service().sim_now.absolute_minutes())
                # The native tracker must not also cache this amount for its sole owner.
                row.update(rentPending=pending,rentTurn=turn+1)
                return 0
        except Exception as exc:error(exc)
        return amount
    RentalUnitManager.get_rent_to_cache_for_payment=collect

def pay_share_rent(now):
    if not rehousing_enabled():return
    from protocolbuffers import Consts_pb2
    state=book.family.get('ep15',{})
    for key,row in state.get('buildings',{}).items():
        pending=row.get('rentPending')
        if not pending:continue
        for sid,amount in list(pending.items()):
            if not amount:
                del pending[sid]
                continue
            p=estate_person(int(sid))
            if not estate_live(p):continue
            funds=p.household.funds
            before=funds.money
            credit=min(amount,funds.MAX_FUNDS-before)
            if credit<=0:continue
            try:funds.add(credit,Consts_pb2.FUNDS_RETAIL_PROFITS)
            finally:
                paid=max(0,min(credit,funds.money-before))
                pending[sid]-=paid
                if paid:
                    book.family['stamp']=now
                    landlord_log(state,now,int(key),'аренда | {} +{} §'.format(display_name(p),paid))

def share_payment(state,key,row,due,now):
    note=row['finance']
    homes=share_homes(row)
    if not homes:return 0
    due_by_sim=row.setdefault('shareDue',{})
    new=due-sum(due_by_sim.values())
    if new>0:
        turn=row.get('paymentTurn',0)
        for sid,v in share_split(new,row['shares'],turn).items():
            due_by_sim[sid]=due_by_sim.get(sid,0)+v
        row['paymentTurn']=turn+1
    for sid,h in homes.items():
        amount=min(due_by_sim.get(sid,0),note['total']-note['paid'])
        if amount<=0:continue
        before=note['paid']
        try:mortgage_payment(h,note,amount)
        finally:
            taken=note['paid']-before
            due_by_sim[sid]-=taken
            if taken:landlord_log(state,now,int(key),'ипотека | {} −{} §'.format(display_name(estate_person(int(sid))),taken))

def share_weekly(row,h):
    note=row.get('finance')
    if not note:return 0
    weights=row.get('shares')
    if not weights:return note['weekly'] if row['owner']==h.id else 0
    parts=share_split(note['weekly'],weights,row.get('paymentTurn',0))
    return sum(parts[s] for s,home in share_homes(row).items() if home is h)

def share_sale(row,buyer,cash):
    homes=share_homes(row)
    if not homes or any(row.get('rentPending',{}).values()):return
    amounts={}
    note=row.get('finance')
    balance=note['total']-note['paid'] if note else 0
    prices=stake_prices(row,cash+balance)
    if not prices:return
    for sid,(gross,debt) in prices.items():
        amount=gross-debt
        if amount<0:return
        h=homes[sid]
        if buyer is h or not block_party(h):return
        amounts[h.id]=amounts.get(h.id,0)+amount
    payouts=[]
    for hid,amount in amounts.items():
        h=services.household_manager().get(hid)
        if h.funds.money+amount>h.funds.MAX_FUNDS:return
        payouts.append((h,h.funds.money,amount))
    return payouts

def report_shares(out,mode=''):
    now=clock()
    if book.status not in ('new','loaded','saved'):return out('Журнал недоступен')
    state=book.family.setdefault('ep15',dict(buildings={},next=now+DAY,buy=now+DAY))
    if mode in ('crediton','creditoff'):
        state['noBuyouts']=mode=='creditoff'
        book.family['stamp']=now
    if mode in ('earlyon','earlyoff','losson','lossoff'):
        if mode in ('earlyon','earlyoff'):state['noBuyoutEarly']=mode=='earlyoff'
        else:state['noBuyoutLoss']=mode=='lossoff'
        book.family['stamp']=now
    out('Досрочный выкуп {} | взыскание {}'.format(
        'OFF' if state.get('noBuyoutEarly') or book.family.get('resale',{}).get('noEarly') else 'ON',
        'OFF' if state.get('noBuyoutLoss') or book.family.get('mortgage',{}).get('noLoss') else 'ON'))
    out('Новые кредиты на выкуп '+('OFF' if state.get('noBuyouts') or state.get('noFinance')
        or book.family.get('mortgage',{}).get('paused') else 'ON'))
    if mode in ('on','off'):
        state['noStakes']=mode=='off'
        book.family['stamp']=now
        if mode=='off':
            for r in state['buildings'].values():r.pop('stakeOffer',None)
    out('Торговля долями '+('OFF' if state.get('noStakes') or state.get('noSales') else 'ON'))
    found=False
    for key,row in book.family.get('ep15',{}).get('buildings',{}).items():
        weights=row.get('shares')
        if not weights:continue
        found=True
        weekly=row.get('finance',{}).get('weekly',0)
        parts=share_split(weekly,weights,row.get('paymentTurn',0))
        out('Дом #{} | зарегистрирован за семьёй #{}'.format(key,row['owner']))
        listing=row.get('stakeOffer')
        if listing and listing.get('cash') is not None:
            seller=estate_person(int(listing['sid']))
            out('Продаёт {} | 1/{} своей доли | выплата {} § | долг {} § | {}'.format(
                display_name(seller) if seller else listing['sid'],listing.get('divisor',1),listing['cash'],listing['debt'],
                'открытая продажа' if now>=listing['since']+7*DAY else 'приоритет совладельцев'))
        for sid,w in weights.items():
            p=estate_person(int(sid))
            out('{} | {}/{} | {} §/нед. | долг {} § | к выплате {} §'.format(
                display_name(p) if p else '#'+sid,w,sum(weights.values()),parts[sid],
                row.get('shareDue',{}).get(sid,0),row.get('rentPending',{}).get(sid,0)))
            for note in row.get('buyouts',()):
                if sid not in note['borrowers']:continue
                payment=share_split(note['weekly'],note['borrowers'],note['turn'])[sid]
                out('Выкуп | остаток по кредиту {} § | личный взнос {} §/нед. | просрочка {} §'.format(
                    note['total']-note['paid'],payment,note['owed'].get(sid,0)))
                pledge=note.get('pledge')
                out('Залог {} | {}'.format('{}/{}'.format(*pledge) if pledge else 'не записан в 0.40',
                    note.get('saleStatus','по графику' if not any(note['owed'].values()) else 'ожидание платежа')))
    if not found:out('Совместных домов пока нет')
    for day,zid,msg in reversed(state.get('stakeLog',[])[-5:]):
        out('День {} | дом #{} | {}'.format(day,zid,msg))
