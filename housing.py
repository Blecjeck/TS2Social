def queue_home(a,b,split,now,external=False):
    jobs=book.family.setdefault('housing',{})
    key='{}:{}'.format(*sorted((a.sim_id,b.sim_id)))
    # Record our own transitions immediately, before the next world scan.
    seen=book.family.get('spouses')
    if seen is not None:
        seen[str(a.sim_id)]=0 if split else b.sim_id
        seen[str(b.sim_id)]=0 if split else a.sim_id
    jobs.pop(key,None)
    if (a.household_id==b.household_id)==split:
        jobs[key]=dict(ids=[a.sim_id,b.sim_id],homes=[a.household_id,b.household_id],
                       split=split,time=now,external=external,reason='ожидание')

def observe_marriages(people,now):
    if not (enabled and changes_enabled and family_enabled) or book.status in ('read failed','write failed'):return
    living={p.sim_id:p for p in people if p and grown(p) and getattr(p,'household_id',0)}
    if not living:return
    current={str(i):getattr(p,'spouse_sim_id',0) or 0 for i,p in living.items()}
    old=book.family.get('spouses')
    book.family['stamp']=now
    if old is None:
        book.family['spouses']=current
        return
    pending=book.family.setdefault('possibleDivorces',{})
    waiting={}
    # Keep the last mutual state while the game updates the two sides.
    for i in living:
        sid=str(i)
        other=str(old.get(sid,0))
        if old.get(other)==i and other in current and (
                (current[sid]==0 and current[other]==i) or
                (current[sid]==int(other) and current[other]==0)):
            current[sid],current[other]=int(other),i
    for i,a in living.items():
        sid=str(i)
        partner=current[sid] or old.get(sid,0)
        if not partner or i>=partner or partner not in living:continue
        b=living[partner]
        other=str(partner)
        key='{}:{}'.format(i,partner)
        if current[sid]==partner and current[other]==i:
            # A newly imported, already married household has no prior history.
            if sid not in old and other not in old:continue
            if (sid not in old and old.get(other)==i) or (other not in old and old.get(sid)==partner):continue
            if old.get(sid)==partner and old.get(other)==i:continue
            split=False
        elif not current[sid] and not current[other] and old.get(sid)==partner and old.get(other)==i:
            from relationships.global_relationship_tuning import RelationshipGlobalTuning as R
            marriage=R.MARRIAGE_RELATIONSHIP_BIT
            if has_relation(a,b,marriage) or has_relation(b,a,marriage):
                current[sid],current[other]=partner,i
                continue
            # Some mods remove the marriage without adding the divorced bit.
            started=pending.get(key,now)
            if now-started<60:
                try:former=family_resource('romantic-divorced',True)
                except LookupError:former=None
                if former is None or not (has_relation(a,b,former) or has_relation(b,a,former)):
                    waiting[key]=started
                    current[sid],current[other]=partner,i
                    continue
            split=True
        else:continue
        if not (a.is_npc and b.is_npc) or services.active_household_id() in (a.household_id,b.household_id):continue
        if any(not p.household or getattr(p.household,'is_player_household',False) or p.household.hidden for p in (a,b)):continue
        queue_home(a,b,split,now,external=True)
        record=book.family.setdefault('couples',{}).setdefault(key,{})
        record.clear()
        if split:
            for p in (a,b):
                state=family_journal(p)
                state.pop('interest',None)
                state['cooldown']=now+7*DAY
        else:record['married']=now
        family_news('externalDivorces' if split else 'externalWeddings',a,b,now)
    book.family['spouses']=current
    book.family['possibleDivorces']=waiting

def grown(p):
    return p.is_human and age_name(p) in ADULTS and not getattr(p,'is_ghost',False) and not getattr(p,'is_dead',False)

def home_busy(h,allow_retained=False):
    if h.hidden or h.id==services.active_household_id() or getattr(h,'is_player_household',False):return True
    if h.home_zone_id and h.home_zone_id==services.current_zone_id():return True
    managers=services.business_service().get_business_managers_for_household(h.id) or {}
    if managers:
        if not allow_retained:return True
        for manager in managers.values():
            zone=getattr(manager,'business_zone_id',0)
            row=book.family.get('ep15',{}).get('buildings',{}).get(str(zone),{})
            if not row:
                row=next((r for r in unit_records() if zone in r['units']),{})
            if not (row.get('detached') or row.get('remodeled') or row.get('apartments') or len(row.get('units',()))>1) or row.get('owner')!=h.id or zone==services.current_zone_id():return True
    for p in h.sim_info_gen():
        ref=getattr(p,'_sim_ref',None)
        if p.is_instanced() or (ref is not None and (not callable(ref) or ref() is not None)):return True
        if getattr(p,'is_pregnant',False) or pack_reserved(p):return True
        if getattr(p,'is_dead',False):return True
        if services.hidden_sim_service().is_hidden(p.sim_id):return True
        work=getattr(getattr(p,'career_tracker',None),'currently_at_work',False)
        if (work() if callable(work) else work):return True
    return False

def empty_inventory(h):
    # The game's inventory transfer requires one active household.
    import build_buy
    if build_buy.is_household_inventory_available(h.id):
        return not build_buy.get_object_ids_in_household_inventory(h.id)
    msg=services.get_persistence_service().get_household_proto_buff(h.id)
    return msg is None or not msg.inventory.objects

def home_plan(a,b,split):
    members=list(a.household.sim_info_gen())
    kids=[p for p in members if p.is_human and not grown(p)]
    children=set(a.genealogy.get_children_sim_ids_gen())
    others=sum(grown(p) for p in members)-1
    if split:
        shared=children.intersection(b.genealogy.get_children_sim_ids_gen())
        siblings=[p for p in kids if p.sim_id in shared]
        def bond(parent):
            return sum(parent.relationship_tracker.get_relationship_score(p.sim_id) or 0 for p in siblings)
        # Keep the shared children at home. Their closer parent stays too.
        if (bond(a),-a.sim_id)>(bond(b),-b.sim_id):
            a,b=b,a
            children=set(a.genealogy.get_children_sim_ids_gen())
        group=[a]+[p for p in kids if p.sim_id in children-shared]
        return group,b,a.household.funds.money//(others+1),len(siblings)
    group=[a]+[p for p in members if p.sim_id!=a.sim_id and
               (not others or (p.is_human and not grown(p) and p.sim_id in children))]
    return group,b,0 if others else a.household.funds.money,0

def vacant_home(h):
    from sims4.resources import Types
    from venues.venue_enums import VenueTypes
    from story_progression.story_progression_lot_selection import StoryProgressionLotSelection as Lots
    data=services.get_persistence_service()
    venues=services.get_instance_manager(Types.VENUE)
    best=(0,0)
    for world in data.get_neighborhoods_proto_buf_gen():
        for lot in world.lots:
            zid=lot.zone_instance_id
            if str(zid) in book.family.get('properties',{}):continue
            if unit_reserved(zid):continue
            if not zid or zid==services.current_zone_id() or not lot.lot_template_id:continue
            if any(owner.household_id for owner in lot.lot_owner):continue
            venue=venues.get(lot.venue_key)
            if not venue or venue.venue_type!=VenueTypes.RESIDENTIAL:continue
            zone=data.get_zone_proto_buff(zid)
            if zone is None or zone.household_id:continue
            beds=Lots.get_household_templates_and_bed_data(zid)
            if beds:
                weight=Lots.get_household_weight(h,*beds)
                if weight>best[0]:best=weight,zid
    return best[1]

def relocate(group,stay,amount,split,lease=None,validate=None):
    from sims.household_enums import HouseholdChangeOrigin
    from sims.funds import transfer_funds
    mgr=services.household_manager()
    src=group[0].household
    dst=mgr.create_household(src.account,starting_funds=0) if split else stay.household
    def switch(p,old,new):
        mgr.switch_sim_from_household_to_target_household(p,old,new,
            destroy_if_empty_household=False,reason=HouseholdChangeOrigin.LIVE_TRANSFER_DIALOG)
        if p.household_id!=new.id:raise RuntimeError('household transfer rejected')
    before=src.funds.money,dst.funds.money
    try:
        if split:dst.name=group[0].last_name or src.name
        if (split and before[1]) or len(group)>dst.free_slot_count or amount<0 or before[1]+amount>dst.funds.MAX_FUNDS:
            raise ValueError('capacity or funds')
        for p in group:switch(p,src,dst)
        if amount and not transfer_funds(amount,from_funds=src.funds,to_funds=dst.funds):
            raise RuntimeError('funds transfer rejected')
        if (src.funds.money,dst.funds.money)!=(before[0]-amount,before[1]+amount):
            raise RuntimeError('balance mismatch')
        if validate is not None:validate(dst)
        if lease is not None:lease(dst)
    except Exception:
        # Never undo membership after the game has assigned the new address.
        if lease is not None and dst.home_zone_id:raise
        # Compensate even if the game raised after a debit or a switch.
        try:
            excess=dst.funds.money-before[1]
            if excess>0:dst.funds.try_remove(excess,reason=dst.funds.funds_transfer_loss_reason)
            missing=before[0]-src.funds.money
            if missing>0:src.funds.add(missing,reason=src.funds.funds_transfer_gain_reason)
        finally:
            for p in reversed(group):
                if p.household_id==dst.id:switch(p,dst,src)
            if split:dst.destroy_household_if_empty()
        raise
    # Membership and payment are committed. Never replay them after a lot error.
    if not any(True for p in src.sim_info_gen()):
        dst.copy_rewards_inventory_from_household(src)
        if src.home_zone_id:src.clear_household_lot_ownership()
        src.destroy_household_if_empty()
    if split and lease is None:
        zid=vacant_home(dst)
        if zid and not services.get_persistence_service().get_zone_proto_buff(zid).household_id:
            dst.move_into_zone(zid)
    if not split or not dst.home_zone_id:
        for p in group:p.inject_into_inactive_zone(dst.home_zone_id or 0)
    return bool(dst.home_zone_id)

def decide_home(job):
    a,b=[services.sim_info_manager().get(i) for i in job['ids']]
    split=job['split']
    if not a or not b or [a.household_id,b.household_id]!=job['homes']:return 'отменено'
    if not grown(a) or not grown(b):return 'отменено'
    if split:
        if a.spouse_sim_id or b.spouse_sim_id:return 'отменено'
        if job.get('external'):
            from relationships.global_relationship_tuning import RelationshipGlobalTuning as R
            if any(has_relation(x,y,R.MARRIAGE_RELATIONSHIP_BIT) for x,y in ((a,b),(b,a))):return 'отменено'
    elif a.spouse_sim_id!=b.sim_id or b.spouse_sim_id!=a.sim_id:return 'отменено'
    if not all(family_ready(p) and not home_busy(p.household) for p in (a,b)):
        job['reason']='семья занята или защищена'
        return
    if split:
        reason=move_permission(a,b,True)
        if reason:
            if move_denied(reason):return reason
            job['reason']=reason
            return
        plan=home_plan(a,b,True)
    else:
        plans=[]
        blocked=[]
        for x,y in ((a,b),(b,a)):
            reason=move_permission(x,y,False)
            if not reason:plans.append(home_plan(x,y,False))
            else:blocked.append(reason)
        if not plans:
            if all(move_denied(r) for r in blocked):return reason
            job['reason']=next(r for r in blocked if not move_denied(r))
            return
        choices=[t for t in plans if len(t[0])<=t[1].household.free_slot_count
                 and t[1].household.funds.money+t[2]<=t[1].household.funds.MAX_FUNDS
                 and (len(t[0])<len(list(t[0][0].household.sim_info_gen())) or empty_inventory(t[0][0].household))]
        if not choices:
            job['reason']='проверьте место, бюджет и багаж семьи'
            return
        plan=max(choices,key=lambda t:(bool(t[1].household.home_zone_id),-len(t[0]),t[1].household.free_slot_count))
    group,stay,amount,count=plan
    housed=relocate(group,stay,amount,split)
    job.update(mover=group[0].sim_id,stay=stay.sim_id,amount=amount,shared=count,housed=housed)
    return 'разъезд' if split else 'переезд'

def process_homes(now):
    if not (enabled and changes_enabled and family_enabled) or book.status in ('read failed','write failed'):return
    jobs=book.family.get('housing',{})
    for key,job in list(jobs.items()):
        book.family['stamp']=now
        try:
            result=decide_home(job) if now-job['time']<7*DAY else 'истёк срок'
        except Exception as exc:
            result='ошибка, проверьте семьи'
            error(exc)
        if not result:continue
        jobs.pop(key)
        log=book.family.setdefault('moves',[])
        job.update(result=result,day=now//DAY+1)
        log.append(job)
        del log[:-30]

def report_homes(out):
    def name(sid):
        p=services.sim_info_manager().get(sid)
        return display_name(p) if p else str(sid%10000)
    jobs=book.family.get('housing',{})
    out('В очереди переездов — {}'.format(len(jobs)))
    for row in list(jobs.values())[:3]:
        out(('Вне мода | ' if row.get('external') else '')+'{} + {} | {}'.format(*map(name,row['ids']),row['reason']))
    for row in reversed(book.family.get('moves',[])[-6:]):
        line='День {} | {} | '.format(row['day'],row['result'])
        if row.get('external'):line+='вне мода | '
        if 'mover' in row:
            line+='{} | {} §'.format(name(row['mover']),row['amount'])
            if row['split']:line+=' | общих детей у {} — {}'.format(name(row['stay']),row['shared'])
            if not row['housed']:line+=' | без участка'
        else:line+=' + '.join(map(name,row['ids']))
        out(line)
