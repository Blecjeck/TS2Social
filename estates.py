# Collect relatives while TS4 still has the deceased's family links. Only
# intercept removal of that exact sim during a confirmed native death call.
estate_context={}
estate_installed=False
STORY_NAMES.update(inherited='наследство',guardian='опека')
NO_SHARE.update(('inherited','guardian'))

def estate_home(h):
    if not h or h.hidden or h.id==services.active_household_id() or getattr(h,'is_player_household',False):return False
    played=getattr(h,'is_played_household',False)
    if (played() if callable(played) else played):return False
    return not getattr(getattr(h,'scenario_tracker',None),'active_scenario',None)

def estate_person(sid):
    if sid:return services.sim_info_manager().get(sid)

def kin_ids(p,kind):
    method=getattr(getattr(p,'genealogy',None),'get_'+kind+'_sim_ids_gen',None)
    return {sid for sid in method() if sid and sid!=p.sim_id} if method else set()

def relatives(p):
    parents=kin_ids(p,'parent')
    siblings=kin_ids(p,'siblings')
    children=kin_ids(p,'children')
    grandparents=kin_ids(p,'grandparent')
    extended=set()
    for sid in parents:
        parent=estate_person(sid)
        if parent:
            grandparents.update(kin_ids(parent,'parent'))
            extended.update(kin_ids(parent,'siblings'))
    for sid in children|siblings:
        relative=estate_person(sid)
        if relative:extended.update(kin_ids(relative,'children'))
    spouse={getattr(p,'spouse_sim_id',0)}-{None,0}
    return children|spouse,parents,siblings,grandparents,extended

def estate_start(p):
    if not (enabled and changes_enabled and family_enabled and p and p.is_npc and grown(p)):return
    if book.status not in ('loaded','new','saved') or book.session is not services.sim_info_manager():return
    if not estate_home(p.household) or pack_reserved(p) or services.hidden_sim_service().is_hidden(p.sim_id):return
    now=int(services.time_service().sim_now.absolute_minutes())
    if now-book.family.get('settled',{}).get(str(p.sim_id),-DAY)<DAY:return
    return dict(owner=p,src=p.household,time=now,name=display_name(p),kin=relatives(p),
        moves=[],resident=[],payments=[],notes=[],handled=False)

def estate_live(p):
    return bool(p and p.is_npc and not getattr(p,'is_dead',False) and not getattr(p,'is_ghost',False)
                and estate_home(p.household) and not services.hidden_sim_service().is_hidden(p.sim_id))

def guardian_plan(tx):
    src,owner=tx['src'],tx['owner']
    others=[q for q in src.sim_info_gen() if q is not owner and not getattr(q,'is_dead',False)]
    adults=[q for q in others if grown(q)]
    kids=[q for q in others if q.is_human and age_name(q) in ('baby','newborn','infant','toddler','child','teen')]
    pets=[q for q in others if getattr(q,'is_pet',False)]
    if adults:
        # Do not displace a child already living with a parent or close relative.
        remaining=[]
        for child in kids:
            known=book.family.get('guardians',{}).get(str(child.sim_id))
            if child.sim_id not in tx['kin'][0] and owner.sim_id not in kin_ids(child,'parent') and known!=owner.sim_id:continue
            tiers=relatives(child)[1:]
            resident=next((p for tier in tiers for p in adults if p.sim_id in tier and estate_live(p)),None)
            if resident:tx['resident'].append((child,resident))
            else:remaining.append(child)
        kids=remaining
        pets=[]
    if not kids and not pets:return []
    def transferable(q):
        if q.is_instanced() or pack_reserved(q) or not estate_live(q):
            tx['notes'].append('опека оставлена игре — '+display_name(q))
            return False
        return True
    kids=[p for p in kids if transferable(p)]
    pets=[p for p in pets if transferable(p)]
    owner_kin=set().union(*tx['kin'])
    options={}
    for q in kids+pets:
        if q.is_human:
            family=relatives(q)
            tiers=(family[1],family[2],family[3],family[4])
            if q.sim_id in tx['kin'][0] or owner.sim_id in family[1]:tiers+=(owner_kin,)
        else:tiers=tx['kin']
        candidates={}
        for order,tier in enumerate(tiers):
            for sid in sorted(tier):
                if sid==owner.sim_id:continue
                guardian=estate_person(sid)
                if not estate_live(guardian) or not grown(guardian) or guardian.household is src:continue
                h=guardian.household
                if h.id in candidates or not h.home_zone_id or h.free_slot_count<1 or home_busy(h):continue
                if not story_allow('in',guardian) or not h.can_add_sim_info(q):continue
                if str(h.id) in book.family.get('adoptPending',{}):continue
                if any(h.id in job['homes'] for job in book.family.get('housing',{}).values()):continue
                candidates[h.id]=(order,guardian)
        options[q.sim_id]=candidates
    plan=[]
    used={}
    # Prefer the other parent, then a common home for siblings and pets.
    for q in sorted(kids+pets,key=lambda x:(not x.is_human,len(options[x.sim_id]),x.sim_id)):
        choices=[]
        for hid,(order,guardian) in options[q.sim_id].items():
            free=guardian.household.free_slot_count-used.get(hid,0)
            if free<1:continue
            count=sum(hid in opts for opts in options.values())
            choices.append(((0 if order==0 and q.is_human else 1,0 if hid in used else 1,
                             -min(count,free),order,guardian.sim_id),guardian))
        if not choices:
            tx['notes'].append('нет доступного родственника для '+display_name(q))
            continue
        guardian=min(choices,key=lambda pair:pair[0])[1]
        used[guardian.household_id]=used.get(guardian.household_id,0)+1
        plan.append((q,guardian))
    return plan

def estate_switch(p,src,dst):
    from sims.household_enums import HouseholdChangeOrigin
    services.household_manager().switch_sim_from_household_to_target_household(
        p,src,dst,destroy_if_empty_household=False,reason=HouseholdChangeOrigin.LIVE_TRANSFER_DIALOG)
    if p.household_id!=dst.id:raise RuntimeError('Guardianship transfer not confirmed')

def estate_undo(tx,cash_only=False):
    src=tx['src']
    for dst,amount,before,after,ids in reversed(tx['payments']):
        try:
            excess=dst.funds.money-after
            if excess>0:dst.funds.try_remove(excess,reason=dst.funds.funds_transfer_loss_reason)
            if dst.funds.money!=after:raise RuntimeError('Estate credit rollback failed')
            if src.funds.money<before:src.funds.add(before-src.funds.money,reason=src.funds.funds_transfer_gain_reason)
        except Exception as exc:error(exc)
    tx['payments'].clear()
    if cash_only:return
    guard_effect(undo_block_estate,tx)
    guard_effect(asset_undo,tx)
    for p,g in reversed(tx['moves']):
        try:
            if p.household is g.household:estate_switch(p,g.household,src)
        except Exception as exc:error(exc)
    tx['moves'].clear()

def distribute_cash(tx,adults):
    from sims.funds import transfer_funds
    src=tx['src']
    balance=src.funds.money
    # Do not divide funds brought in by the successor among the other heirs.
    arrival=tx.get('arrival')
    if arrival and arrival[2]:balance-=arrival[3]
    amount=max(0,min(balance//(adults+1),balance-1000*adults))
    if not amount:return
    for tier in tx['kin']:
        heirs=[estate_person(sid) for sid in sorted(tier) if sid!=tx['owner'].sim_id]
        heirs=[p for p in heirs if estate_live(p) and p.is_human]
        if heirs:break
    if not heirs:
        heirs=[g for _,g in tx['moves']][:1]
    if not heirs:
        tx['notes'].append('нет доступных наследников')
        return
    grouped={}
    for i,p in enumerate(heirs):
        h=p.household
        share=amount//len(heirs)+int(i<amount%len(heirs))
        row=grouped.setdefault(h.id,[h,0,[]])
        row[1]+=share
        row[2].append(p.sim_id)
    for dst,share,ids in grouped.values():
        if dst is src:
            tx['notes'].append('в семье осталось по наследству {} §'.format(share) if adults or arrival else 'доля без опекуна — передача не подтверждена')
            continue
        payment=min(share,dst.funds.MAX_FUNDS-dst.funds.money)
        if payment<share:tx['notes'].append('лимит счёта получателя')
        if payment<=0:continue
        before,after=src.funds.money,dst.funds.money
        tx['payments'].append((dst,payment,before,after,ids))
        ok=transfer_funds(payment,from_funds=src.funds,to_funds=dst.funds)
        if not ok or (src.funds.money,dst.funds.money)!=(before-payment,after+payment):
            raise RuntimeError('Inheritance transfer not confirmed')

def settle_estate(tx):
    if tx['handled']:return
    tx['handled']=True
    src=tx['src']
    wills=services.get_will_service()
    will=wills.get_household_will(src.id) if wills is not None else None
    native_money=will and (will.get_simoleon_distributions() or will.get_charity_distribution())
    native_care=will and will.get_dependent_distributions()
    adults=sum(grown(p) for p in src.sim_info_gen() if p is not tx['owner'])
    if native_care:tx['notes'].append('опека по завещанию TS4')
    else:
        try:
            for p,g in guardian_plan(tx):
                tx['moves'].append((p,g))
                estate_switch(p,src,g.household)
        except Exception as exc:
            estate_undo(tx)
            tx['notes'].append('сбой переезда — проверьте семьи')
            error(exc)
    try:settle_assets(tx,native_care)
    except Exception as exc:
        guard_effect(asset_undo,tx)
        tx['notes'].append('сбой передачи имущества')
        error(exc)

    try:settle_block_estate(tx)
    except Exception as exc:
        guard_effect(undo_block_estate,tx)
        tx['notes'].append('сбой наследования арендных зданий')
        error(exc)
    if native_money:tx['notes'].append('деньги по завещанию TS4')
    else:
        try:distribute_cash(tx,adults)
        except Exception as exc:
            estate_undo(tx,cash_only=True)
            tx['notes'].append('сбой перевода — проверьте баланс')
            error(exc)

def record_estate(tx):
    guard_effect(commit_block_estate,tx)
    guard_effect(inherit_secondary_shares,tx)
    asset_commit(tx)
    guard_effect(inherit_titles,tx)
    owner,now=tx['owner'],tx['time']
    book.family['stamp']=now
    settled=book.family.setdefault('settled',{})
    for key,stamp in list(settled.items()):
        if now-stamp>=DAY:settled.pop(key)
    settled[str(owner.sim_id)]=now
    book.family.get('guardians',{}).pop(str(owner.sim_id),None)
    rows=book.family.setdefault('estates',[])
    moves=[[p.sim_id,g.sim_id] for p,g in tx['moves']+tx['resident']]
    paid=[[ids,amount] for _,amount,_,_,ids in tx['payments']]
    rows.append([now,owner.sim_id,tx['name'],moves,paid,tx['notes'],tx.get('assets',[])])
    del rows[:-48]
    for p,g in tx['moves']+tx['resident']:
        book.family.setdefault('guardians',{})[str(p.sim_id)]=g.sim_id
        guard_effect(remember_story,g.sim_id,'guardian',g.sim_id,p.sim_id,now)
        if p.household is not tx['src']:guard_effect(p.inject_into_inactive_zone,g.household.home_zone_id)
    for ids,amount in paid:
        for sid in ids:guard_effect(remember_story,sid,'inherited',owner.sim_id,sid,now)

def guardian_care(info,other):
    if not (other and changes_enabled and family_enabled):return False
    if book.family.get('guardians',{}).get(str(other.sim_id))!=info.sim_id:return False
    return info.household_id==other.household_id and (getattr(other,'is_pet',False) or not grown(other))

def install_estates():
    global estate_installed
    from interactions.utils.death import DeathTracker
    from sims.household import Household
    death=DeathTracker._set_death_type
    remove=Household.remove_sim_info
    def leaving(home,sim_info,*args,**kwargs):
        tx=estate_context.get(sim_info.sim_id) if estate_context else None
        if tx and tx['src'] is home and tx['owner'] is sim_info and not tx['handled']:
            try:settle_estate(tx)
            except Exception as exc:
                estate_undo(tx)
                tx['notes'].append('сбой передачи — проверьте семьи')
                error(exc)
        return remove(home,sim_info,*args,**kwargs)
    def dying(tracker,death_type,*args,**kwargs):
        person=tracker._sim_info
        tx=None
        if death_type and person.sim_id not in estate_context:
            try:tx=estate_start(person)
            except Exception as exc:error(exc)
        if tx is None:return death(tracker,death_type,*args,**kwargs)
        estate_context[person.sim_id]=tx
        try:
            return death(tracker,death_type,*args,**kwargs)
        finally:
            estate_context.pop(person.sim_id,None)
            try:
                if person.is_dead:
                    if not tx['handled'] and person.household is tx['src']:
                        try:settle_estate(tx)
                        except Exception:
                            estate_undo(tx)
                            raise
                    if tx['handled']:record_estate(tx)
                elif person.household is tx['src']:estate_undo(tx)
            except Exception as exc:error(exc)
    Household.remove_sim_info=leaving
    DeathTracker._set_death_type=dying
    estate_installed=True

def report_estates(out,care):
    clock()
    def title(sid):
        person=estate_person(sid)
        return display_name(person) if person else '..'+str(sid%10000)
    rows=book.family.get('estates',[])
    out('Наследство и опека '+('ON' if estate_installed and enabled and changes_enabled and family_enabled else 'OFF'))
    if not rows:return out('Записей пока нет')
    for stamp,sid,name,moves,paid,notes,*extra in reversed(rows[-6:]):
        lines=[title(p)+' → '+title(g) for p,g in moves] if care else [
            ', '.join(title(i) for i in ids)+' — '+str(amount)+' §' for ids,amount in paid]
        if care=='assets':
            lines=[title(i)+' — '+kind+(' #'+str(value) if kind in ('жильё и обстановка','второй дом','многоквартирный дом') else ' ×'+str(value))
                   for i,kind,value in (extra[0] if extra else [])]
        out('День {} | {} | {}'.format(stamp//DAY+1,name,' | '.join(lines+notes) or 'без передачи'))
