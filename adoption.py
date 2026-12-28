# Request the game's own family story. TS4 owns creation, slot reservation and genealogy.
ADOPT_KINDS={'adopt':('baby','toddler','child'),'pet':('cat','dog_big','dog_small'),
             'horse':('horse_adult','horse_child','horse_elder')}
ADOPT_NAMES=dict(baby='младенец',toddler='малыш',child='ребёнок',cat='кошка',
    dog_big='крупная собака',dog_small='маленькая собака',horse_adult='лошадь',
    horse_child='жеребёнок',horse_elder='пожилая лошадь')
ADOPT_STATUS={'queued':'Заявка принята','done':'В семье','unknown':'Не подтверждено'}
STORY_NAMES.update(adopted='усыновление',newpet='новый питомец')
MAJOR.add('adopted')
NO_SHARE.add('adopted')
adoption_catalog={}

def adoption_arcs():
    if not adoption_catalog:
        from sims4.resources import Types
        if not hasattr(Types,'STORY_ARC'):return {}
        manager=services.get_instance_manager(Types.STORY_ARC)
        names={'simstoryarc_childrenstories_adopta'+key:key for key in ADOPT_NAMES}
        for kind in manager.types.values():
            key=names.get(label(kind))
            if key:adoption_catalog[key]=kind
    return adoption_catalog

def adoption_log(now,owner,kind,status,member=0):
    rows=book.family.setdefault('adoptionLog',[])
    rows.append([now,owner,kind,status,member])
    del rows[:-48]
    book.family['stamp']=now

def adopt_species(member):
    if member.is_human:return 'human'
    return normalize(getattr(getattr(member,'species',None),'name',''))

def adoption_home(info):
    h=info.household
    if not h.home_zone_id or h.free_slot_count<1 or home_busy(h):return False
    if getattr(getattr(h,'scenario_tracker',None),'active_scenario',None) is not None:return False
    if any(h.id in job['homes'] for job in book.family.get('housing',{}).values()):return False
    spouse=getattr(info,'spouse_sim_id',0)
    if spouse:
        partner=services.sim_info_manager().get(spouse)
        if not partner or partner.household_id!=h.id or partner.spouse_sim_id!=info.sim_id or not family_ready(partner):return False
    return True

def adoption_options(info,now,members,arcs):
    adults=[p for p in members if grown(p)]
    kids=sum(p.is_human and not grown(p) for p in members)
    animals=sum(getattr(p,'is_pet',False) for p in members)
    traits=set()
    goals=set()
    for person in adults:
        traits.update(label(t) for t in person.get_traits())
        goals.add(book.lives.get(str(person.sim_id),{}).get('goal'))
    family='trait_familyoriented' in traits or bool(goals & {'family','graduates'})
    pets='trait_animalenthusiast' in traits or bool(goals & {'raisedpets','petfriends','petcareers'})
    weights={}
    if kids<3 and 'trait_hateschildren' not in traits:
        if len(child_ids(info))<3 and info.household.funds.money>=2000:
            weights['adopt']=0.045 if family else 0.012
    if animals<3 and info.household.funds.money>=1000:
        weights['pet']=0.06 if pets or traits & {'trait_catlover','trait_doglover'} else 0.018
        if info.household.funds.money>=5000 and not any(adopt_species(p)=='horse' for p in members):
            weights['horse']=0.035 if 'trait_horselover' in traits else 0.004
    options=[]
    for key,chance in weights.items():
        if now-book.family.get('adoptLast',{}).get(key,-DAY)<DAY:continue
        if not story_allow(key,info):continue
        roll=rank_seed(info.household_id,now//DAY,'adopt-'+key)
        if roll>=chance:continue
        for kind in ADOPT_KINDS[key]:
            if kind not in arcs:continue
            score=rank_seed(info.sim_id,now//DAY,'species-'+kind)
            if kind=='cat' and 'trait_catlover' in traits:score+=1
            if kind.startswith('dog') and 'trait_doglover' in traits:score+=1
            options.append((roll/chance,-score,key,kind))
    return sorted(options)

def adoption_candidate(info,arc):
    tracker=info.story_progression_tracker
    if not tracker.can_add_arc(arc) or not info.household.story_progression_rule_set.verify(arc.required_rules):return False
    selector=arc.candidate_selection_function
    test=getattr(selector,'sim_filter',None)
    if test is not None:
        result=services.sim_filter_service().submit_filter(test,callback=None,sim_constraints=(info.sim_id,),
            required_story_progression_arc=arc,allow_yielding=False,gsi_source_fn=lambda:'TS2 Social adoption')
        return any(row.sim_info is info and row.score>0 for row in result or ())
    if 'selectsimcandidatefromdemographiclist' in label(selector):
        candidate,_,_=arc.select_candidates([info],[],[])
        return candidate is info
    return False

def adoption_turn(info,now):
    if not (enabled and changes_enabled and family_enabled) or book.status in ('read failed','write failed'):return
    if now%DAY<480 or not family_ready(info):return
    arcs=adoption_arcs()
    if not arcs:return
    hid=str(info.household_id)
    if hid in book.family.get('adoptPending',{}):return
    if now<book.family.get('adoptUntil',{}).get(hid,0):return
    if book.family.get('adoptDay',{}).get(hid,-1)>=now//DAY:return
    if not story_allow(None,info) or not adoption_home(info):return
    members=list(info.household.sim_info_gen())
    if not any(p is info for p in members):return
    days=book.family.setdefault('adoptDay',{})
    if len(days)>512:
        for old,day in list(days.items()):
            if day<now//DAY:days.pop(old)
    for old,until in list(book.family.get('adoptUntil',{}).items()):
        if until<=now:book.family['adoptUntil'].pop(old)
    days[hid]=now//DAY
    book.family['stamp']=now
    for _,__,key,kind in adoption_options(info,now,members,arcs):
        arc=arcs[kind]
        if not adoption_candidate(info,arc):continue
        if str(info.household_id)!=hid or not family_ready(info) or not story_allow(key,info) or not adoption_home(info):return
        tracker=info.story_progression_tracker
        if not tracker.can_add_arc(arc):return
        known=[p.sim_id for p in members]
        if not tracker.add_arc(arc,zone_candidate=None):return
        book.family.setdefault('adoptPending',{})[hid]=[now,info.sim_id,kind,known]
        book.family.setdefault('adoptLast',{})[key]=now
        book.family.setdefault('adoptUntil',{})[hid]=now+14*DAY
        adoption_log(now,info.sim_id,kind,'queued')
        tracker.cache_active_arcs()
        return

def adoption_receipt(tracker,name,start):
    # Use native completion records only as read-only evidence. Never infer an
    # adoption from an unrelated birth, move or pet purchase in the same home.
    for arc in tracker.historical_arcs:
        if label(arc)!=name:continue
        for chapter in arc.historical_chapters:
            end=chapter.get_completion_time()
            if end is None or end.absolute_minutes()<start:continue
            for action in getattr(chapter,'_story_progression_actions',()) or ():
                sid=getattr(action,'_new_family_member_id',0)
                if sid:return sid
    return 0

def observe_adoptions(now):
    if not enabled or book.status in ('read failed','write failed'):return
    pending=book.family.get('adoptPending',{})
    for hid,(start,sid,kind,known) in list(pending.items()):
        person=services.sim_info_manager().get(sid)
        match=None
        if person and str(person.household_id)==hid:
            tracker=person.story_progression_tracker
            name='simstoryarc_childrenstories_adopta'+kind
            if tracker and any(label(a)==name for a in tracker.current_arcs):continue
            receipt=adoption_receipt(tracker,name,start) if tracker else 0
            arrived=[p for p in person.household.sim_info_gen() if p.sim_id==receipt and p.sim_id not in known]
            if not arrived:found=[]
            elif kind in ADOPT_KINDS['adopt']:
                children=child_ids(person)
                found=[p for p in arrived if p.is_human and p.sim_id in children and not grown(p)]
            else:
                species=('dog','smalldog') if kind.startswith('dog') else (kind.split('_')[0],)
                found=[p for p in arrived if adopt_species(p) in species]
            if len(found)==1:match=found[0]
        if not match and now-start<3*DAY:continue
        del pending[hid]
        adoption_log(now,sid,kind,'done' if match else 'unknown',match.sim_id if match else 0)
        if match:
            event='adopted' if match.is_human else 'newpet'
            remember_story(sid,event,sid,match.sim_id,now)
            if match.is_human:remember_story(match.sim_id,event,sid,match.sim_id,now)
        else:book.family['adoptUntil'][hid]=now+DAY

def report_adoptions(out,suffix):
    clock()
    if suffix and not suffix.isdigit():return out('Укажите цифры ID сима')
    arcs=adoption_arcs()
    out('Сценарии TS4 | '+' | '.join('{} {}/{}'.format(STORY_TITLES[k],sum(v in arcs for v in kinds),len(kinds))
        for k,kinds in ADOPT_KINDS.items()))
    out('Ожидают подтверждения — {}'.format(sum(str(row[1]).endswith(suffix) for row in book.family.get('adoptPending',{}).values())))
    rows=[r for r in book.family.get('adoptionLog',[]) if str(r[1]).endswith(suffix)]
    if not rows:return out('Заявок мода пока нет')
    def title(sid):
        p=services.sim_info_manager().get(sid)
        return display_name(p) if p else '..'+str(sid%10000)
    for stamp,sid,kind,status,new in reversed(rows[-8:]):
        out('День {} | {} | {} | {}{}'.format(stamp//DAY+1,title(sid),ADOPT_STATUS[status],
            ADOPT_NAMES[kind],' — '+title(new) if new else ''))
