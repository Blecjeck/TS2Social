# A home and lot businesses belong to a household, not to an individual.
# Preserve the original household ID, including its furniture and business data.
def asset_heirs(tx):
    seen=set()
    for tier in tx['kin']:
        for sid in sorted(tier):
            p=estate_person(sid)
            if sid not in seen and p is not tx['owner'] and estate_live(p) and p.is_human and not pack_reserved(p):
                seen.add(sid)
                yield p
    for _,p in tx['moves']:
        if p.sim_id not in seen and estate_live(p):
            seen.add(p.sim_id)
            yield p

def asset_move_allowed(tx,p):
    src,old=tx['src'],p.household
    if not src.home_zone_id or src.home_zone_id==services.current_zone_id():return False
    if old is src or home_busy(old) or not src.can_add_sim_info(p):return False
    if not story_allow('out',p):return False
    rule=story_resource('in')
    rules=src.story_progression_rule_set
    if not rule or not rules.enabled or not rules.verify((rule,)):return False
    for h in (old,src):
        if getattr(h,'is_dependent_household',False):return False
        if str(h.id) in book.family.get('adoptPending',{}):return False
        if any(h.id in job['homes'] for job in book.family.get('housing',{}).values()):return False
    # Do not abandon a lot, spouse, dependents or a second enterprise.
    others=[q for q in old.sim_info_gen() if q is not p]
    if not others:
        return not old.home_zone_id and empty_inventory(old) and old.funds.money+src.funds.money<=src.funds.MAX_FUNDS
    if p.spouse_sim_id and p.spouse_sim_id!=tx['owner'].sim_id:return False
    return all(grown(q) for q in others)

def asset_move(tx,p):
    from sims.funds import transfer_funds
    old,src=p.household,tx['src']
    solo=len(list(old.sim_info_gen()))==1
    tx['arrival']=(p,old,solo,old.funds.money,src.funds.money)
    estate_switch(p,old,src)
    if solo and old.funds.money:
        amount=old.funds.money
        expected=src.funds.money+amount
        if not transfer_funds(amount,from_funds=old.funds,to_funds=src.funds) or old.funds.money or src.funds.money!=expected:
            raise RuntimeError('Successor funds mismatch')

def undo_items(tx):
    for inventory,snapshot in reversed(tx.pop('item_backups',[])):
        guard_effect(inventory.CopyFrom,snapshot)

def asset_undo(tx):
    undo_items(tx)
    deal=tx.pop('enterprise',None)
    if deal:
        service,p,manager=deal
        if service.get_business_manager_for_sim(p.sim_id) is manager:
            service.transfer_business_to_sim(p,tx['owner'],manager.business_type)
    arrival=tx.pop('arrival',None)
    if arrival:
        p,old,solo,before,balance=arrival
        src=tx['src']
        if solo:
            if src.funds.money>balance:src.funds.try_remove(src.funds.money-balance,reason=src.funds.funds_transfer_loss_reason)
            if old.funds.money<before:old.funds.add(before-old.funds.money,reason=old.funds.funds_transfer_gain_reason)
        if p.household is src:estate_switch(p,src,old)
    tx.pop('property',None)
    tx['assets']=[]

def asset_commit(tx):
    if tx.get('arrival'):
        p,old,solo,_,_=tx['arrival']
        guard_effect(p.inject_into_inactive_zone,tx['src'].home_zone_id)
        if solo:
            guard_effect(tx['src'].copy_rewards_inventory_from_household,old)
            guard_effect(old.destroy_household_if_empty)

def asset_copy(data):
    result=type(data)()
    result.CopyFrom(data)
    return result

def asset_items(tx,heir,empty):
    import build_buy
    owner,src,dst=tx['owner'],tx['src'],heir.household
    if dst.home_zone_id and dst.home_zone_id==services.current_zone_id():return
    if build_buy.is_household_inventory_available(dst.id):return
    data=services.get_persistence_service()
    target=data.get_household_proto_buff(dst.id)
    if target is None:return
    inventories=[]
    if not owner.is_instanced() and getattr(owner,'inventory_data',None) is not None:
        inventories.append((owner.inventory_data,'личные вещи'))
    if empty and dst is not src and not build_buy.is_household_inventory_available(src.id):
        source=data.get_household_proto_buff(src.id)
        if source is not None:inventories.append((source.inventory,'семейный багаж'))
    wills=services.get_will_service()
    will=wills.get_sim_will(owner.sim_id) if wills else None
    protected=set(will.get_heirloom_distributions() or ()) if will else set()
    taken={obj.object_id for obj in target.inventory.objects}
    for inv,label_text in inventories:
        if not inv.objects:continue
        backups=tx.setdefault('item_backups',[])
        backups.extend([(inv,asset_copy(inv)),(target.inventory,asset_copy(target.inventory))])
        count=0
        for i in reversed(range(len(inv.objects))):
            obj=inv.objects[i]
            oid=obj.object_id
            if not oid or oid in taken or oid in protected or obj.owner_id not in (0,src.id):continue
            item=asset_copy(obj)
            item.owner_id=dst.id
            start=len(target.inventory.objects)
            if not build_buy.copy_objectdata_to_household_inventory(item,dst):
                if len(target.inventory.objects)!=start:raise RuntimeError('Partial item transfer')
                continue
            if not any(x.object_id==oid for x in target.inventory.objects[start:]):
                raise RuntimeError('Inventory transfer not confirmed')
            del inv.objects[i]
            taken.add(oid)
            count+=1
        if count:tx['assets'].append((heir.sim_id,label_text,count))

def settle_assets(tx,native_care):
    owner,src=tx['owner'],tx['src']
    tx['assets']=[]
    heirs=list(asset_heirs(tx))
    if not heirs:return
    service=services.business_service()
    managers=service.get_business_managers_for_household(src.id) or {}
    business=service.get_business_manager_for_sim(owner.sim_id)
    members=[p for p in src.sim_info_gen() if p is not owner]
    residents=[p for p in heirs if grown(p) and p.household is src]
    rented=(str(src.home_zone_id) in book.family.get('properties',{}) or
            unit_reserved(src.home_zone_id))
    # If the only business is a transferable apartment block, an heir
    # can keep their own home instead of joining the original household.
    market=book.family.get('ep15',{})
    blocks={z for r in market.get('buildings',{}).values() if r['owner']==src.id
            and len(r['units'])>1 and not r.get('layoutBlocked') for z in r['units']}
    portable=(blocks and not market.get('noInheritance') and not market.get('failure')
              and all(getattr(m,'business_zone_id',0) in blocks for m in managers.values())
              and any(grown(p) and p.household.home_zone_id and p.household.home_zone_id not in blocks for p in heirs))
    if not members and not native_care and not rented and (not managers or portable) and not business:
        secondary_home(tx,heirs)
    if not members and not native_care and not rented and not tx.get('property'):
        for p in heirs:
            if grown(p) and asset_move_allowed(tx,p):
                asset_move(tx,p)
                residents.append(p)
                members.append(p)
                break
    if not members and not rented and not native_care and not tx.get('property') and (managers or business):
        secondary_home(tx,heirs)
    if residents:
        heir=residents[0]
        if src.home_zone_id and not rented:tx['assets'].append((heir.sim_id,'жильё и обстановка',src.home_zone_id))
        lots=sum(1 for m in managers.values() if getattr(m,'business_zone_id',0))
        if lots:tx['assets'].append((heir.sim_id,'предприятия семьи',lots))
        if not empty_inventory(src):tx['assets'].append((heir.sim_id,'багаж сохранён в семье',1))
    elif not members and not rented and not tx.get('property') and (src.home_zone_id or managers):
        tx['notes'].append('нет преемника для участка или бизнеса')
    if business:
        from business.business_enums import BusinessType
        if business.business_type!=BusinessType.SMALL_BUSINESS:business=None
    if business:
        successor=next((p for p in residents if not service.get_business_manager_for_sim(p.sim_id)),None)
        if successor and not business.is_open:
            tx['enterprise']=(service,successor,business)
            service.transfer_business_to_sim(owner,successor,business.business_type)
            if service.get_business_manager_for_sim(successor.sim_id) is business:
                tx['assets'].append((successor.sim_id,'малый бизнес',1))
            else:tx['notes'].append('бизнес не передан игрой')
        else:tx['notes'].append('бизнес открыт или нет преемника')
    recipient=next((p for p in heirs if p.household is not src or members),None)
    if recipient:
        start=len(tx['assets'])
        try:asset_items(tx,recipient,not members)
        except Exception as exc:
            undo_items(tx)
            del tx['assets'][start:]
            tx['notes'].append('сбой передачи вещей')
            error(exc)
