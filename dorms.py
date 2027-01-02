# Campus housing uses EP08's roommate registry, not a residential sale or lease.
dorms_enabled=True
STORY_NAMES.update(dormIn='переезд в общежитие',dormOut='выезд из общежития')
NO_SHARE.update(('dormIn','dormOut'))
DORM_END=('GRADUATED','SUSPENDED','DROPOUT')
DORM_LABELS=dict(arrived='заселение',home='домой',relative='к родственникам',search='поиск жилья',
                 full='нет подходящих мест',defer='ожидание',external='переезд вне мода',
                 registered='место EP08',pending='переезд',intermission='перерыв между семестрами')

def dorm_row(c):
    return book.family.get('dorms',{}).get(str(c.sim_id),{})

def campus_member(c):
    zid=getattr(c,'roommate_zone_id',0)
    if not zid:return False
    r=dorm_row(c)
    return bool(r.get('zone')==zid and r.get('house')==c.household_id)

def dorm_note(c,r,key,now):
    r.update(note=key,at=now)
    book.family['stamp']=now
    if key not in ('arrived','home','relative','search'):return
    log=book.family.setdefault('dormLog',[])
    log.append([now,c.sim_id,key,r.get('zone',0),r.get('reason','')])
    del log[:-32]
    guard_effect(remember_story,c.sim_id,'dormIn' if key=='arrived' else 'dormOut',c.sim_id,0,now)

def dorm_beds(zid,zone):
    data=getattr(getattr(zone,'gameplay_zone_data',None),'bed_info_data',None)
    count=getattr(data,'num_beds',0)
    if not count:
        from story_progression.story_progression_lot_selection import StoryProgressionLotSelection as Lots
        beds=Lots.get_household_templates_and_bed_data(zid)
        count=beds[0] if beds else 0
    return max(0,int(count or 0))

def dorm_refresh(svc,zid):
    # Off-zone add_roommate decrements even a new zero-initialized cache,
    # and remove_roommate doesn't increment it. This value is serialized.
    entry=getattr(svc,'_zone_to_roommates',{}).get(zid)
    if entry is None:return
    entry.available_beds=max(0,entry.available_beds)
    zone=services.get_persistence_service().get_zone_proto_buff(zid)
    owner=services.household_manager().get_by_home_zone_id(zid)
    cap=min(dorm_beds(zid,zone),svc.UNPLAYED_HOUSEHOLD_AND_ROOMMATE_CAP)
    entry.available_beds=max(0,cap-svc.get_roommate_count(zid)-(owner.household_size if owner else 0))

def dorm_offer(c,dt,zid,svc):
    from sims.university.university_utils import UniversityUtils as U
    if not zid or zid==services.current_zone_id():return
    zone=services.get_persistence_service().get_zone_proto_buff(zid)
    if zone is None or not zone.HasField('university_housing_configuration'):return
    config=zone.university_housing_configuration
    uid=U._get_university_id_from_configuration(config)
    if uid and uid!=dt.get_university().guid64:return
    if services.travel_group_manager().get_travel_group_by_zone_id(zid):return
    owner=services.household_manager().get_by_home_zone_id(zid)
    if owner:
        if not estate_home(owner) or not story_allow('in',*tuple(owner.sim_info_gen())):return
    elif not rental_empty(zid):return
    cap=min(dorm_beds(zid,zone),svc.UNPLAYED_HOUSEHOLD_AND_ROOMMATE_CAP)
    count=svc.get_roommate_count(zid)
    free=cap-count-(owner.household_size if owner else 0)
    if free<=0 or not U.validate_household_roommate(c.sim_id,zid):return
    friends=0
    for sid in svc.get_roommate_ids_by_zone(zid):
        peer=estate_person(sid)
        if peer and not estate_home(peer.household):return
        if peer and native_rel(c,sid)>15:friends+=1
    return (int(bool(uid)),friends,free,rank_seed(c.sim_id,0,str(zid)),zid)

def dorm_transfer(c,src,dst):
    from sims.household_enums import HouseholdChangeOrigin
    services.household_manager().switch_sim_from_household_to_target_household(
        c,src,dst,destroy_if_empty_household=False,reason=HouseholdChangeOrigin.LIVE_TRANSFER_DIALOG)
    if c.household_id!=dst.id:raise RuntimeError('dorm household transfer refused')

def dorm_enter(c,dt,zid,svc,now):
    src=c.household
    split=src.household_size>1
    if not uni_student(dt) or not dorm_offer(c,dt,zid,svc) or not away(c):return
    if svc.get_home_zone_id(c.sim_id) or getattr(c,'roommate_zone_id',0):return
    if not search_ready(src) or move_permission(c,c,split) or not story_allow('in',c):return
    if src.home_zone_id==zid:return
    if split and not any(p is not c and grown(p) for p in src.sim_info_gen()):return
    origin=c.zone_id
    r=dict(zone=zid,home=src.id,address=src.home_zone_id,house=src.id,split=split,
           since=now,degreeCount=len(dt.previous_majors),members=[p.sim_id for p in src.sim_info_gen() if p is not c])
    key=str(c.sim_id)
    rows=book.family.setdefault('dorms',{})
    rows[key]=r
    dorm_note(c,r,'pending',now)
    tmp=None
    try:
        # Split with zero initial funds before add_roommate to prevent the
        # service from generating a funded household for a single student.
        if split:
            tmp=services.household_manager().create_household(src.account,starting_funds=0)
            tmp.name=c.last_name or src.name
            if tmp.funds.money or not tmp.can_add_sim_info(c):raise RuntimeError('dorm split')
            r['house']=tmp.id
            dorm_transfer(c,src,tmp)
            if not story_allow('in',c):raise RuntimeError('dorm household rules')
        if c.household.household_size!=1:raise RuntimeError('dorm group')
        try:svc.add_roommate(c,zid,assign_bed=False)
        finally:guard_effect(dorm_refresh,svc,zid)
        if svc.get_home_zone_id(c.sim_id)!=zid or c.roommate_zone_id!=zid:raise RuntimeError('dorm registry')
        c.inject_into_inactive_zone(zid)
        if c.zone_id!=zid:raise RuntimeError('dorm location')
    except Exception:
        # Roll back only this student's new membership. Never evict a peer.
        if svc.get_home_zone_id(c.sim_id)==zid:
            svc.remove_roommate(c)
            guard_effect(dorm_refresh,svc,zid)
        if svc.get_home_zone_id(c.sim_id):raise
        if getattr(c,'roommate_zone_id',0)==zid:c.roommate_zone_id=0
        if tmp is not None:
            if c.household_id==tmp.id:dorm_transfer(c,tmp,src)
            tmp.destroy_household_if_empty()
        if c.household_id==src.id and c.zone_id!=origin:c.inject_into_inactive_zone(origin)
        rows.pop(key,None)
        raise
    dorm_note(c,r,'arrived',now)
    return True

def dorm_parent(c,r,zones):
    h=services.household_manager().get(r.get('home',0))
    if h and h is not c.household and h.home_zone_id and h.home_zone_id not in zones and h.free_slot_count:
        stay=next((x for x in h.sim_info_gen() if grown(x) and x.sim_id in r.get('members',())),None)
        if stay and search_ready(h) and story_allow('in',stay) and h.can_add_sim_info(c):
            if c.household.funds.money+h.funds.money<=h.funds.MAX_FUNDS:return stay
    other=search_relatives(c.household,[c])
    if other and other.household.home_zone_id not in zones and other.household.can_add_sim_info(c):return other

def dorm_finish(c,r,kind,now):
    dorm_note(c,r,kind,now)
    book.family['dorms'].pop(str(c.sim_id),None)
    student=book.family.get('students',{}).get(str(c.sim_id))
    if student is not None:student['dormNext']=now+2*DAY

def dorm_leave(c,r,zones,svc,now):
    src=c.household
    zid=r['zone']
    if zid==services.current_zone_id() or src.home_zone_id==services.current_zone_id():return
    if not story_allow('out',c) or not free_for_contact(c):return
    if src.id!=r['house']:
        dorm_finish(c,r,'external',now)
        return
    registered=svc.get_home_zone_id(c.sim_id)
    if registered not in (0,zid) or getattr(c,'roommate_zone_id',0) not in (0,zid):
        dorm_finish(c,r,'external',now)
        return
    if src.home_zone_id==zid:
        if zid not in zones:return
        # Existing EP08 household residents are not roommates. Never clear a
        # shared building while other household members are still living there.
        if registered or not search_ready(src) or not story_allow('in',c):return
        if services.household_manager().get_by_home_zone_id(zid) is not src:return
        if src.household_size>1:
            if not all(grown(x) for x in src.sim_info_gen()) or move_permission(c,None,True):return
            share=src.funds.money//src.household_size
            relocate([c],None,share,True,lease=lambda h:None)
            r['house']=c.household_id
            src=c.household
        else:
            src.clear_household_lot_ownership()
            if src.home_zone_id:raise RuntimeError('dorm still owned')
    if src.household_size!=1:return
    if not registered and src.home_zone_id and src.home_zone_id!=r.get('address'):
        dorm_finish(c,r,'external',now)
        return
    if registered:
        if not story_allow('in',c):return
        svc.remove_roommate(c)
        guard_effect(dorm_refresh,svc,zid)
    if svc.get_home_zone_id(c.sim_id) or getattr(c,'roommate_zone_id',0):return
    if src.home_zone_id:
        c.inject_into_inactive_zone(src.home_zone_id)
        if c.zone_id!=src.home_zone_id:raise RuntimeError('dorm return')
        kind='home'
    else:
        c.inject_into_inactive_zone(0)
        kind='search'
        if empty_inventory(src) and search_ready(src):
            stay=dorm_parent(c,r,zones)
            if stay and not move_permission(c,stay,False):
                relocate([c],stay,src.funds.money,False)
                kind='home' if c.household_id==r.get('home') else 'relative'
    dorm_finish(c,r,kind,now)
    return True

def dorm_candidate(c,dt,zones,svc,now):
    if not uni_student(dt) or not dt.get_university() or not dt.get_career_course_slots():return
    if not away(c) or getattr(c,'is_pregnant',False):return
    if getattr(c,'spouse_sim_id',0) or any(x.sim_id in child_ids(c) and not grown(x) for x in c.household.sim_info_gen()):return
    h=c.household
    if h.household_size>1 and not any(x is not c and grown(x) for x in h.sim_info_gen()):return
    if str(h.id) in book.family.get('landlords',{}).get('guests',{}):return
    if h.household_size==1:
        if str(h.id) in book.family.get('mortgage',{}).get('loans',{}):return
        if h.home_zone_id and services.business_service().get_business_manager_for_zone(h.home_zone_id):return
    if not search_ready(h) or not story_allow('out',c) or not story_allow('in',c):return
    row=uni_record(c,now)
    if row.get('dormNext',0)>now:return
    row['dormNext']=now+360
    options=[]
    for zid in zones:
        offer=dorm_offer(c,dt,zid,svc)
        if offer:options.append(offer)
    if not options:
        row['dormNote']='full'
        return
    if dorm_enter(c,dt,max(options)[-1],svc,now):
        row.pop('dormNote',None)
        return True

def dorm_check(c,dt,zones,svc,now,busy):
    key=str(c.sim_id)
    rows=book.family.setdefault('dorms',{})
    r=rows.get(key)
    status=uni_status(dt)
    registered=svc.get_home_zone_id(c.sim_id)
    address=c.household.home_zone_id
    if not r:
        # Observe EP08 students already in residence without adopting ordinary
        # roommates, including when the game's own enrollment happened first.
        if registered and registered not in zones:return
        zid=registered or address
        if zid in zones:
            if status not in ('ENROLLED','PROBATION')+DORM_END or (registered and address==registered):return
            if registered and (c.household.household_size!=1 or c.roommate_zone_id!=registered):return
            if not story_allow(None,c):return
            r=dict(zone=zid,house=c.household_id,address=address,since=now,
                   native=True,degreeCount=len(dt.previous_majors))
            rows[key]=r
            dorm_note(c,r,'registered',now)
        else:
            if c.sim_id in busy or not 7<=now%DAY//60<=21 or not care_allowed(c):return
            if dorm_candidate(c,dt,zones,svc,now):busy.add(c.sim_id)
            return
    if c.household_id!=r['house'] or registered not in (0,r['zone']):
        dorm_finish(c,r,'external',now)
        return
    if not care_allowed(c,campus=True) or getattr(c,'is_pregnant',False):return
    if registered and address and address!=r.get('address') and address!=r['zone']:
        # Respect a new permanent address on return.
        r['address']=address
    if status in DORM_END or len(dt.previous_majors)>r.get('degreeCount',0):
        reason=status if status in DORM_END else 'GRADUATED'
    elif status in ('NONE','NOT_ENROLLED'):
        # Don't fight the native reenrollment job or the end-of-term dialog.
        start=r.setdefault('pause',now)
        if now-start<2*DAY:
            if r['note']!='intermission':dorm_note(c,r,'intermission',now)
            return
        reason=status
    else:
        r.pop('pause',None)
        if r['note']=='intermission':dorm_note(c,r,'registered',now)
        if registered:
            if r['zone'] in zones:return
        elif address==r['zone']:
            if address not in zones:dorm_finish(c,r,'external',now)
            return
        # EP08 removed our assignment (e.g. following a remodel).
        reason='external'
    if c.sim_id in busy or c.zone_id==services.current_zone_id():return
    r['reason']=reason
    if dorm_leave(c,r,zones,svc,now):busy.add(c.sim_id)

def dorm_tick(now,people,busy):
    if not dorms_enabled or not uni_ready() or not family_enabled or not all(uni_catalog()):return
    from sims.university.university_housing_tuning import UniversityHousingTuning
    svc=services.get_roommate_service()
    if svc is None:return
    zones=set(UniversityHousingTuning.get_university_housing_zone_ids())
    if not zones:return
    candidates=[]
    for c in people:
        if not eligible_life(c) or age_name(c) not in ADULTS:continue
        dt=getattr(c,'degree_tracker',None)
        if dt is None:continue
        tracked=bool(dorm_row(c))
        if not tracked and not uni_student(dt) and uni_status(dt) not in DORM_END:continue
        if not estate_home(c.household) or getattr(c,'is_played_sim',False):continue
        if c.zone_id==services.current_zone_id() or c.household.home_zone_id==services.current_zone_id():continue
        candidates.append((not tracked,rank_seed(c.sim_id,now//DAY,'dorm'),c,dt))
    for _,score,c,dt in sorted(candidates,key=lambda item:item[:2]):
        guard_effect(dorm_check,c,dt,zones,svc,now,busy)

def report_dorms(out,mode):
    global dorms_enabled
    if mode in ('on','off'):dorms_enabled=mode=='on'
    rows=book.family.get('dorms',{})
    waiting=sum(r.get('dormNote')=='full' and r.get('status') in ('ENROLLED','PROBATION')
                for r in book.family.get('students',{}).values())
    out('Общежития {} | записей {} | ждут места {}'.format('ON' if dorms_enabled else 'OFF',len(rows),waiting))
    for key,r in sorted(rows.items(),key=lambda item:-item[1]['at'])[:4]:
        c=estate_person(int(key))
        out('{} ..{} | №{} | {}'.format(getattr(c,'first_name',''),key[-4:],r['zone'],DORM_LABELS.get(r['note'],'—')))
    for stamp,sid,k,zid,reason in book.family.get('dormLog',[])[-5:]:
        out('День {} ..{} | №{} | {} {}'.format(stamp//DAY,sid%10000,zid,DORM_LABELS.get(k,k),UNI_RU.get(reason,reason)))
