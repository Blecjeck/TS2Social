# Keys and deadlines are saved in the same slot journal as housing.
def track_parents(kind,left,right,now):
    key='{}:{}'.format(*sorted((left,right)))
    pairs=book.family.setdefault('parents',{})
    if kind in ('divorces','externalDivorces'):
        pairs[key]=dict(ids=[left,right],since=now,plans={})
    elif kind in ('weddings','externalWeddings'):
        pairs.pop(key,None)

def care_log(now,kind,parent,children,amount=0):
    log=book.family.setdefault('careLog',[])
    log.append([now,kind,parent.sim_id,[p.sim_id for p in children],amount])
    del log[:-40]

def visiting_pair(a,b,now):
    if not (changes_enabled and family_enabled):return False
    for stamp,kind,pid,ids,_ in reversed(book.family.get('careLog',())):
        if now-stamp>180:break
        if kind in ('invite','visit') and ((pid==a and b in ids) or (pid==b and a in ids)):
            return True
    return False

def care_allowed(p,campus=False):
    h=p.household
    return (p.is_npc and h and not pack_reserved(p,campus) and h.id!=services.active_household_id() and not h.hidden
            and not getattr(h,'is_player_household',False) and not getattr(p,'is_dead',False)
            and not getattr(p,'is_ghost',False) and not services.hidden_sim_service().is_hidden(p.sim_id))

def pay_support(parent,other,kids,plan,now):
    from sims.funds import transfer_funds
    src,dst=parent.household.funds,other.household.funds
    before,recipient=src.money,dst.money
    amount=min(500*len(kids),before*min(15,5*len(kids))//100,
               before-1000,dst.MAX_FUNDS-recipient)
    plan['pay']=now+DAY
    if amount<=0:
        care_log(now,'deferred',parent,kids)
        return
    # Never repeat an ambiguous debit on the next hourly tick.
    plan['pay']=now+7*DAY
    try:
        ok=transfer_funds(amount,from_funds=src,to_funds=dst)
        if not ok or src.money!=before-amount or dst.money!=recipient+amount:
            raise RuntimeError('support transfer failed')
    except Exception:
        extra=dst.money-recipient
        if extra>0:dst.try_remove(extra,reason=dst.funds_transfer_loss_reason)
        if before>src.money:src.add(before-src.money,reason=src.funds_transfer_gain_reason)
        care_log(now,'failed',parent,kids)
        raise
    care_log(now,'paid',parent,kids,amount)

def care_contact(parent,kids,kind,now):
    gain=1 if kind=='call' else 4
    tracker=parent.relationship_tracker
    care_log(now,kind,parent,kids)
    for child in kids:
        score=tracker.get_relationship_score(child.sim_id) or 0
        if score<100:tracker.add_relationship_score(child.sim_id,min(gain,100-score))
        event='talk' if kind=='call' else 'hug'
        pair_result(parent,child,'visit',now)
        for a,b in ((parent,child),(child,parent)):
            book.add(a.sim_id,b.sim_id,now,event,40)

def on_home_lot(p):
    sim=p.get_sim_instance()
    if sim is None:return False
    check=sim.is_on_active_lot
    return check() if callable(check) else check

def free_for_contact(child):
    ref=getattr(child,'_sim_ref',None)
    if child.is_instanced() or (ref is not None and (not callable(ref) or ref() is not None)):return False
    work=getattr(getattr(child,'career_tracker',None),'currently_at_work',False)
    return not (work() if callable(work) else work)

def visit_children(parent,other,kids,plan,now):
    home=other.household.home_zone_id
    hour=now%DAY//60
    if not 16<=hour<21:return
    if getattr(parent,'is_in_travel_group',lambda:False)():return
    kids=[c for c in kids if not getattr(c,'is_in_travel_group',lambda:False)()
          and age_name(c) not in ('baby','newborn')]
    if not kids:return
    if now>=plan['visit'] and home and home==services.current_zone_id():
        present=[c for c in kids if on_home_lot(c)]
        if not present:return
        if on_home_lot(parent):
            plan.update(visit=now+3*DAY,call=now+DAY)
            care_contact(parent,present,'visit',now)
        elif away(parent) and hour<20 and now>=plan.get('invite',0):
            from venues.venue_constants import NPCSummoningPurpose
            plan['invite']=now+DAY
            services.current_zone().venue_service.active_venue.summon_npcs(
                (parent,),NPCSummoningPurpose.DEFAULT,other)
            care_log(now,'invite',parent,present)
        return
    if not away(parent):return
    free=[c for c in kids if free_for_contact(c)]
    if not free:return
    if now>=plan['visit'] and home and not home_busy(other.household):
        plan.update(visit=now+3*DAY,call=now+DAY)
        care_contact(parent,free,'away',now)
    elif now>=plan['call']:
        callers=[c for c in free if age_name(c) in ('child','teen')]
        if callers:
            plan['call']=now+DAY
            care_contact(parent,callers,'call',now)

def support_pair(pair,now):
    manager=services.sim_info_manager()
    a,b=[manager.get(i) for i in pair['ids']]
    if not a or not b:return True
    if not grown(a) or not grown(b) or a.spouse_sim_id==b.sim_id or b.spouse_sim_id==a.sim_id:return False
    if not care_allowed(a) or not care_allowed(b) or a.household_id==b.household_id:return True
    if not story_allow(None,a,b):return True
    shared=child_ids(a)&child_ids(b)
    children=[manager.get(i) for i in sorted(shared)]
    minors=[c for c in children if c and c.is_human and age_name(c) in
            ('baby','newborn','infant','toddler','child','teen') and care_allowed(c)]
    for p,other in ((a,b),(b,a)):
        kids=[c for c in minors if c.household_id==other.household_id]
        if not kids:continue
        plan=pair['plans'].setdefault(str(p.sim_id),dict(pay=now+DAY,visit=now,call=now))
        if now>=plan['pay']:pay_support(p,other,kids,plan,now)
        if story_allow('friends',p,*kids):visit_children(p,other,kids,plan,now)
    return bool(minors or now-pair['since']<14*DAY or any(c is None for c in children))

def process_support(now):
    if not (enabled and changes_enabled and family_enabled) or book.status in ('read failed','write failed'):return
    if not book.family.get('careInit'):
        # Upgrade from 0.9, replaying only retained union changes in order.
        for stamp,k,i,j in book.family.get('news',[]):
            if k in ('weddings','externalWeddings','divorces','externalDivorces'):
                track_parents(k,i,j,stamp)
        book.family['careInit']=True
    pairs=book.family.get('parents',{})
    if pairs:book.family['stamp']=now
    for key,pair in list(pairs.items()):
        try:
            if not support_pair(pair,now):pairs.pop(key)
        except Exception as exc:error(exc)

def report_support(out):
    def title(sid):
        p=services.sim_info_manager().get(sid)
        return display_name(p) if p else str(sid%10000)
    names=dict(paid='Алименты',failed='Ошибка перевода',deferred='Платёж отложен',
               call='Звонок',visit='Встреча на участке',away='Фоновый визит',invite='Приглашение')
    out('Наблюдаемых пар после развода — {}'.format(len(book.family.get('parents',{}))))
    for stamp,kind,pid,ids,amount in reversed(book.family.get('careLog',[])[-8:]):
        out('День {} | {}{} | {} → {}'.format(stamp//DAY+1,names[kind],
            ' {} §'.format(amount) if amount else '',title(pid),', '.join(map(title,ids))))
