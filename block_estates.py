# Run while the old household and its EP15 tracker still exist.
def estate_buildings(state,src):
    records=state['buildings']
    bs=services.business_service()
    for units,group in rental_groups():
        if len(units)<2:continue
        matches=[(k,r) for k,r in records.items() if set(units).intersection(r['units'])]
        if matches:
            if len(matches)!=1:continue
            key,row=matches[0]
            if row['owner']!=src.id or row.get('layoutBlocked') or sorted(row['units'])!=units:continue
            yield key,row,False
            continue
        # A building purchased outside the mod has no TS2 Social debt.
        if str(units[0]) in records:continue
        managers=[bs.get_business_manager_for_zone(z) for z in units]
        if any(not m or m.owner_household_id!=src.id for m in managers):continue
        lot=unit_lot(units[0])
        if lot and any(r.get('lot')==lot for r in records.values()):continue
        value=sum(max(0,furnished_price(z)) for z in group)
        yield str(units[0]),dict(owner=src.id,units=units,lot=lot,price=value,apartments=True),True

def settle_block_estate(tx):
    if rental_service() is None:return
    src,now=tx['src'],tx['time']
    state=book.family.setdefault('ep15',dict(buildings={},next=now+DAY,buy=now+DAY))
    if state.get('noInheritance') or state.get('failure'):return
    if not services.business_service().get_business_managers_for_household(src.id):return
    heirs=[p for p in asset_heirs(tx) if grown(p)]
    spouse=getattr(tx['owner'],'spouse_sim_id',0)
    heirs.sort(key=lambda p:p.sim_id!=spouse)
    adults=[p for p in src.sim_info_gen() if p is not tx['owner'] and grown(p)]
    resident=next((p for p in heirs if p.household is src),None)
    if adults and not resident:
        resident=next((p for p in adults if estate_live(p) and not pack_reserved(p)),None)
        if not resident:return
    for key,row,new in list(estate_buildings(state,src)):
        snap=block_snapshot(row,src,inherit=True)
        if not snap:
            tx['notes'].append('дом #{} | договоры не подтверждены'.format(key))
            continue
        tracker,units=snap
        tenants={t.id for _,_,t,_,_ in units if t}
        heir=resident
        if not heir:
            for sid in row.get('shares',{}):
                other=estate_person(int(sid))
                if (other is not tx['owner'] and estate_live(other) and grown(other)
                        and other.household_id not in tenants and not pack_reserved(other)):
                    heir=other
                    break
        if not heir:
            heir=next((p for p in heirs if p.household is not src and p.household_id not in tenants
                       and not getattr(p.household,'is_dependent_household',False)
                       and p.household.home_zone_id not in row['units']),None)
        if not heir:
            tx['notes'].append('дом #{} | нет подходящего взрослого наследника'.format(key))
            continue
        dst=heir.household
        before=dict(row)
        if dst is not src:
            if not block_transfer(state,row,tracker,units,src,dst,0,now,inherit=True):
                tx['notes'].append('дом #{} | передача не подтверждена'.format(key))
                continue
        tx.setdefault('blockEstates',[]).append((key,row,new,before,heir,dst,units))
        row.update(apartments=True,acquired=now,inherited=now)
        if new:state['buildings'][key]=row

def undo_block_estate(tx):
    state=book.family.get('ep15',{})
    for key,row,new,before,heir,dst,units in reversed(tx.pop('blockEstates',[])):
        try:
            if dst is not tx['src']:
                snap=block_snapshot(row,dst,inherit=True)
                if not snap or not block_transfer(state,row,snap[0],snap[1],dst,tx['src'],0,tx['time'],inherit=True):
                    raise RuntimeError('inheritance rollback failed')
            row.clear()
            row.update(before)
            if new:state['buildings'].pop(key,None)
        except Exception as exc:
            state['failure']='не подтверждён откат наследования #{}'.format(key)
            error(exc)

def commit_block_estate(tx):
    if not tx.get('blockEstates'):return
    from business.business_enums import BusinessType
    state=book.family.get('ep15',{})
    now=tx['time']
    for key,row,new,before,heir,dst,units in tx.get('blockEstates',()):
        tracker=services.business_service().get_business_tracker_for_household(dst.id,BusinessType.RENTAL_UNIT)
        if not tracker or not block_verify(tracker,units,dst.id):
            tx['notes'].append('дом #{} | проверьте владение после смерти'.format(key))
            row['layoutBlocked']=True
            continue
        note=row.get('finance')
        debt=note['total']-note['paid'] if note else 0
        msg='наследство #{} | квартир {} | семей {} | долг {} §'.format(
            dst.id,len(units),sum(t is not None for _,_,t,_,_ in units),debt)
        landlord_log(state,now,int(key),msg)
        tx.setdefault('assets',[]).append((heir.sim_id,'многоквартирный дом',int(key)))
        guard_effect(inherit_shares,tx,key,row,heir)
        tx['notes'].append('дом #{} | {}'.format(key,msg))
        guard_effect(remember_story,heir.sim_id,'inherited',tx['owner'].sim_id,heir.sim_id,now)
