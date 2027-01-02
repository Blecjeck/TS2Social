# Native game writes happen only inside a scheduled idle NPC turn.
changes_enabled=True
effects_count=dict(skill=0,simoleons=0,promotions=0,friendship=0,newContacts=0,unchanged=0,failures=0)
last_effect={}
skill_cache={}
SKILLS={'read':'Logic','chess':'Logic','garden':'Gardening','exercise':'Fitness','game':'VideoGaming',
        'write':'Writing','paint':'Painting','guitar':'Guitar','piano':'Piano','violin':'Violin',
        'cook':'HomestyleCooking','dance':'Dancing','clean':'Handiness','repair':'Handiness',
        'talk':'Charisma','greet':'Charisma','appreciate':'Charisma','entertain':'Comedy',
        'play':'Comedy','fish':'Fishing','swim':'Fitness','photo':'Photography'}
CHILD={'chess':'Mental','read':'Mental','homework':'Mental','game':'Mental','paint':'Creativity',
       'piano':'Creativity','violin':'Creativity','dance':'Motor','play':'Motor','swim':'Motor',
       'talk':'Social','appreciate':'Social','entertain':'Social','greet':'Social'}
EXTRA_GOALS={'anniversary','partyguest','graduates','partners','cheese','dreamdates',
             'firstdates','businesses','raisedpets','petcareers'}
ADULTS=('youngadult','adult','elder')

def report_changes(out):
    out('World effects '+('ON' if changes_enabled and enabled else 'OFF')+' | '+
        ' '.join('{}={}'.format(k,v) for k,v in effects_count.items()))
    for key,val in last_effect.items():out('{} {}'.format(key,val))

def verified(key,info,before,after,increment=1):
    if after<=before:
        effects_count['unchanged']+=1
        return
    effects_count[key]+=increment
    last_effect[key]='..{} {:g} -> {:g}'.format(info.sim_id%10000,before,after)

def guard_effect(fn,*args):
    try:fn(*args)
    except Exception as exc:
        effects_count['failures']+=1
        last_effect['failure']=fn.__name__+' '+type(exc).__name__+' '+str(exc)[:72]
        error(exc)

def resolve_skill(short,child):
    key=(short,child)
    if key in skill_cache:return skill_cache[key]
    from sims4.resources import Types
    manager=services.get_instance_manager(Types.STATISTIC)
    if not manager or not manager.types:return None
    prefixes=('statistic_skill_child_',) if child else ('statistic_skill_adultmajor_','statistic_skill_adultminor_','skill_','statistic_skill_')
    names={p+short.lower() for p in prefixes}
    stat=next((t for t in manager.types.values() if label(t) in names and getattr(t,'is_skill',False)),None)
    skill_cache[key]=stat
    return stat

def practice(info,s):
    child=age_name(info)=='child'
    short=(CHILD if child else SKILLS).get(s['activity'])
    if not short:return
    kind=resolve_skill(short,child)
    if kind is None:
        last_effect['unresolved']=short
        return
    stat=info.get_statistic(kind,add=True)
    if stat is None:return
    before=stat.get_value()
    if before>=stat.max_value:return
    stat.add_value(min(18,stat.max_value-before))
    verified('skill',info,before,stat.get_value())

def pack_job(job):
    name=label(job)+' '+label(getattr(job,'current_track_tuning',None))
    if any(token in name for token in ('_active_', 'detective', 'interiordecorator','freelanc','oddjob','_npc')):return True
    gigs=getattr(job,'get_current_gigs',None)
    if gigs and gigs():return True
    for field in ('is_at_active_event','active_assignments'):
        flag=getattr(job,field,False)
        if callable(flag):flag=flag()
        if flag:return True
    return False

def paid_job(info):
    from careers.career_enums import CareerCategory
    tracker=getattr(info,'career_tracker',None)
    if not tracker:return None
    for job in tracker.careers.values():
        if getattr(job,'career_category',None)!=CareerCategory.Work:continue
        if pack_job(job):continue
        text=label(job)+' '+label(job.current_track_tuning)
        if any(w in text for w in ('_npc','volunteer','school','universitycourse','freelanc','retire','oddjob','unpaid')):continue
        if not job.current_track_tuning.career_levels:continue
        return job

def job_day(info,s,now):
    if age_name(info) not in ADULTS or getattr(info.career_tracker,'retirement',None) is not None:return
    day=now//1440
    if s.get('workDay',-1)>=day or now%1440<480:return
    if getattr(info.career_tracker,'has_custom_career',False):return
    careers=getattr(getattr(info,'career_tracker',None),'careers',{}) or {}
    if any(pack_job(job) for job in careers.values()):return
    job=paid_job(info)
    if job is None and s['activity'] not in ('paint','write','garden','guitar','piano','violin','fish','repair'):return
    amount=max(0,min(400,int(job.get_hourly_pay())*2)) if job else 35
    if not amount:return
    from protocolbuffers import Consts_pb2
    funds=info.household.funds
    before=funds.money
    s['workDay']=day
    funds.add(amount,Consts_pb2.TELEMETRY_MONEY_CAREER,sim=None,count_as_earnings=True)
    gained=funds.money-before
    verified('simoleons',info,before,funds.money,gained)
    if gained>0:
        save_guest_income(info,gained)
        fulfill(info,'income',now)
    if not job or gained<=0:return
    ident=str(job.guid64)
    old=job.user_level
    if s.get('jobKey')!=ident or s.get('jobLevel')!=old:
        s.update(jobKey=ident,jobLevel=old,shifts=0)
    s['shifts']+=1
    track=job.current_track_tuning
    if not story_allow('career',info):
        s['shifts']=0
        return
    if s['shifts']<5 or old>=10 or not job.can_change_level():return
    if job.level+1>=len(track.career_levels) and not track.branches:return
    if not away(info):return
    job.promote(levels_to_promote=1,allow_branch_popup_for_npc=False)
    verified('promotions',info,old,job.user_level)
    if job.user_level>old:
        s.update(shifts=0,jobLevel=job.user_level)
        if 'observed' in s:s['observed']['jobs'][ident]=job.user_level
        fulfill(info,'promotion',now)
        if job.user_level>=10:fulfill(info,'worktop',now)

def friendship(info,s,now,campus=False):
    if not s['met']:return
    peer=services.sim_info_manager().get(s['met'])
    if not peer or not away(peer,campus) or peer.sim_id==info.sim_id:return
    if not story_allow('friends',info,peer):return
    ledger=s.setdefault('socialDays',{})
    day=now//1440
    key=str(peer.sim_id)
    reverse=book.lives.get(key,{}).get('socialDays',{})
    if ledger.get(key,-1)>=day or reverse.get(str(info.sim_id),-1)>=day:return
    tracker=info.relationship_tracker
    before=tracker.get_relationship_score(peer.sim_id)
    if before is None:before=0
    if before<0 or before>=100:return
    s['socialDays']={k:v for k,v in ledger.items() if v>=day}
    s['socialDays'][key]=day
    tracker.add_relationship_score(peer.sim_id,min(100-before,4 if s['activity']=='greet' else 2))
    after=tracker.get_relationship_score(peer.sim_id)
    verified('friendship',info,before,after or 0)
    if s['activity']=='greet' and after and after>before:
        pair_result(info,peer,'greet',now)
        effects_count['newContacts']+=1
        book.add(info.sim_id,peer.sim_id,now,'greet',50)
        book.add(peer.sim_id,info.sim_id,now,'greet',50)

def introduce(info,s,now):
    if not changes_enabled or not enabled or age_name(info) not in ADULTS:return
    day=now//1440
    if s.get('introDay',-1)>=day or rank_seed(info.sim_id,day,'intro')>=0.24:return
    if not story_allow('friends',info):return
    known={x.sim_id for x in contacts(info)}
    if len(known)>=45:return
    group=tuple(services.sim_info_manager().get_all())
    if not group:return
    offset=(info.sim_id+day*19)%len(group)
    for j in range(min(32,len(group))):
        p=group[(offset+j)%len(group)]
        if p.sim_id in known or p.sim_id==info.sim_id or not away(p):continue
        if age_name(p) not in ADULTS or info.household_id==p.household_id:continue
        if book.feelings(info.sim_id,p.sim_id,now)[0] or book.feelings(p.sim_id,info.sim_id,now)[0]:continue
        if not story_allow('friends',p):continue
        s.update(activity='greet',met=p.sim_id,introDay=day)
        return

def apply_progress(info,s,now):
    if not enabled or not changes_enabled or not away(info):return
    if not story_allow(None,info):return
    if s.get('effectPeriod',-1)>=now//360:return
    s['effectPeriod']=now//360
    guard_effect(practice,info,s)
    guard_effect(friendship,info,s,now)
    if away(info):guard_effect(employment_turn,info,s,now)
    if away(info):guard_effect(job_day,info,s,now)

def family_members(info):
    household=getattr(info,'household',None)
    return list(household.sim_info_gen()) if hasattr(household,'sim_info_gen') else []

def businesses(info):
    service=services.business_service()
    if not service:return []
    group=service.get_business_managers_for_household(info.household_id)
    return list(group.values() if isinstance(group,dict) else group or ())

def extra_goal(info,traits):
    if age_name(info) not in ADULTS:return None
    aspiration=normalize(label(getattr(info,'primary_aspiration',None)))
    index=info.sim_id
    if 'grilledcheese' in aspiration or ('foodie' in traits and index%3==0):return 'cheese'
    if getattr(info,'spouse_sim_id',0) and index%3==0:return 'anniversary'
    if 'party' in aspiration or ('outgoing' in traits and index%4==1):return 'partyguest'
    if 'catlover' in traits or 'doglover' in traits:
        return ('raisedpets','petcareers',None)[index%3]
    if 'family' in aspiration or 'familyoriented' in traits:
        if index%3==1:return 'graduates'
    if 'romanc' in aspiration or 'romantic' in traits:
        return ('firstdates','dreamdates','partners',None)[index%4]
    if 'entrepreneur' in aspiration or 'businessowner' in aspiration:return 'businesses'
    if 'fortune' in aspiration or 'materialistic' in traits:
        if hasattr(services,'business_service') and businesses(info):return 'businesses'
    return None

def observe_milestones(info,s,now):
    goal=s['goal']
    if goal=='anniversary':
        spouse=getattr(info,'spouse_sim_id',0)
        if s.get('spouse')!=spouse:s.update(spouse=spouse,marriedSince=now)
    if goal in ('raisedpets','petcareers'):
        for pet in family_members(info):
            if not getattr(pet,'is_pet',False) or getattr(pet,'is_dead',False):continue
            pid=str(pet.sim_id)
            if goal=='raisedpets':
                young=s.setdefault('youngPets',{})
                if age_name(pet) in ('baby','toddler','child','puppy','kitten'):
                    young[pid]=now
                elif pid in young and now>young[pid] and age_name(pet) in ADULTS:
                    s.setdefault('raised',{})[pid]=1
            else:
                learned={label(t) for t in pet.get_traits() if 'pets_trainingcommand_' in label(t)}
                if len(learned)>=5:s.setdefault('trained',{})[pid]=1

def extra_progress(info,goal,s,now):
    if goal=='anniversary':
        if not s.get('spouse') or s['spouse']!=getattr(info,'spouse_sim_id',0):return 0
        return max(0,(now-s['marriedSince'])//1440)
    if goal=='businesses':
        return sum(b.get_star_rating()>=5 for b in businesses(info)) if hasattr(services,'business_service') else 0
    if goal=='graduates':
        ids=set()
        for sid in info.genealogy.get_children_sim_ids_gen():
            child=services.sim_info_manager().get(sid)
            if not child:continue
            degrees=getattr(getattr(child,'degree_tracker',None),'previous_majors',())
            if callable(degrees):degrees=degrees()
            if degrees:ids.add(sid)
        return len(ids)
    if goal=='cheese':
        found=next((stat.get_value() for stat in getattr(info,'commodity_tracker',()) or ()
                    if stat and label(stat)=='commodity_grilledcheeseaspiration_grilledcheeseate'),0)
        return max(int(found),s.get('cheese',0))
    key={'partners':'partners','firstdates':'dates','dreamdates':'goldDates',
         'partyguest':'parties','raisedpets':'raised','petcareers':'trained'}[goal]
    return len(s.get(key,{}))

def observe_interaction(actor,other,name,now,interaction=None):
    if not enabled or any(x in name for x in ('reject','decline','cancel','failed','askabout','talkabout')):return
    if 'woohoo' in name and other and 'tryforbaby' not in name:
        if romance_category(name,None)!='woohoo':return
        if age_name(actor) not in ADULTS or age_name(other) not in ADULTS:return
        for who,peer in ((actor,other),(other,actor)):
            s=personal(who,now)
            if s and who.sim_id!=peer.sim_id:s.setdefault('partners',{})[str(peer.sim_id)]=1
    if 'eat' in name.split('_') or 'eatfood' in name:
        target=getattr(interaction,'target',None)
        recipe=getattr(getattr(target,'crafting_process',None),'recipe',None)
        if 'grilledcheese' in normalize(name+label(recipe)):
            s=personal(actor,now)
            if s and now-s.get('lastCheese',-15)>=15:
                s.update(lastCheese=now,cheese=s.get('cheese',0)+1)

def event_result(event):
    name=label(event)
    date=name.startswith(('situation_date','date_situation','situation_romanticdate','situation_cad_blinddate_date_',
        'situation_cad_gettoknow_date_','situation_cad_recovery_date_','situation_cad_romantic_date_',
        'situation_npc_invite_date','situation_npcinvite_restaurant_date','situation_planned_date'))
    party='party' in name or 'houseparty' in name
    if not (date or party):return
    if not getattr(event,'should_give_rewards',True):return
    guest=event.guest_list
    ids=set(guest.get_invited_sim_ids())
    if guest.host_sim_id:ids.add(guest.host_sim_id)
    people={sim.sim_info.sim_id:sim.sim_info for sim in event.all_sims_in_situation_gen()
            if sim and sim.sim_info.is_human and sim.sim_info.sim_id in ids}
    if date and (len(people)!=2 or not all(adult_person(p) for p in people.values())):return
    now=clock()
    token=str(getattr(event,'id',0))+'-'+str(now//60)
    gold=False
    if date or party:
        from situations.situation_types import SituationMedal
        medal=event.get_level_data(event.get_level()).medal if hasattr(event,'get_level_data') else None
        gold=medal==SituationMedal.GOLD
    for sid,person in people.items():
        if age_name(person) not in ADULTS:continue
        s=personal(person,now)
        if not s:continue
        if s.get('lastSocialEvent')==[name,token]:continue
        s['lastSocialEvent']=[name,token]
        if date:
            peer=next(x for x in people if x!=sid)
            fulfill(person,'date',now,peer)
            if gold:fulfill(person,'dreamdate',now,peer)
            elif medal==0:fright(person,'bad_date',now,peer)
            s.setdefault('dates',{})[str(peer)]=1
            if gold:s.setdefault('goldDates',{})[token]=1
        elif sid!=guest.host_sim_id:
            s.setdefault('parties',{})[token]=1
        else:
            fulfill(person,'party',now)
            fright(person,'partyfear',now)
            if 'birthday' in name:fulfill(person,'childparty',now)
            if gold:fulfill(person,'goodparty',now)
            elif medal==0:fright(person,'badparty',now)

def install_events():
    from situations.base_situation import BaseSituation
    original=BaseSituation.run_situation_ended_events
    def ended(self,*args,**kwargs):
        result=original(self,*args,**kwargs)
        if enabled:guard_effect(event_result,self)
        return result
    BaseSituation.run_situation_ended_events=ended
