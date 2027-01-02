# Personal aspiration state, saved alongside the directed memory journal.
AWARDS=TUNING['life_awards']
TARGETS=TUNING['life_targets']
COSTS=TUNING['fear_costs']
CAREERS={
 'criminal':('criminal','villain'),'police':('detective','police'),
 'planning':('civildesigner','civil_designer'),'ocean':('marinebiolog','conservationist'),
 'comedy':('comedian','comedy'),
 'science':('scientist','science'), 'culinary':('culinary','chef'),
 'athlete':('athletic','athlete'), 'music':('musician','music'),
 'games':('techguru','esport','gamer'), 'politics':('politic','careers_adult_activist'),
 'business':('business','management'), 'education':('education','professor'),
 'law':('career_law','careers_adult_law','lawyer','judge'), 'medicine':('doctor','medical'),
 'military':('military',), 'media':('journalist','socialmedia'),
 'dancecareer':('dancer','ballet'), 'space':('astronaut',), 'spy':('secretagent',)}
PATHS={
 'anniversary':'hug kiss gift talk','partyguest':'invite greet dance entertain',
 'graduates':'homework read talk comfort','partners':'flirt kiss greet',
 'cheese':'cook eat','dreamdates':'flirt hug kiss gift','firstdates':'invite flirt greet',
 'businesses':'checkout serve talk repair','raisedpets':'petcare play','petcareers':'petcare fetch',
 'romance':'flirt kiss hug appreciate invite','marriages':'hug gift talk comfort',
 'petfriends':'petcare fetch play','criminal':'prank game','police':'exercise chess',
 'planning':'repair garden write','ocean':'swim fish garden','comedy':'entertain write',
 'friends':'talk entertain gift hug appreciate invite greet comfort',
 'skills':'piano guitar violin chess exercise cook write garden paint fish',
 'family':'baby toddler hug talk gift comfort petcare',
 'wealth':'write paint fish garden repair',
 'science':'chess repair read garden','culinary':'cook garden fish',
 'athlete':'exercise swim','music':'guitar piano violin','games':'game chess',
 'politics':'talk greet entertain','business':'talk chess write',
 'education':'read write chess','law':'read talk write','medicine':'read chess exercise',
 'military':'exercise swim chess','media':'write photo talk','dancecareer':'dance exercise',
 'space':'repair chess exercise','spy':'exercise chess talk'}
PATHS={k:v.split() for k,v in PATHS.items()}
HOBBIES='read chess garden exercise game write paint guitar piano violin cook dance clean tv play'.split()
SOCIAL_WANTS='talk entertain appreciate hug gift'.split()
RISK={'insult':'irritate','shouting':'irritate','attack':'fight','prank':'prank',
      'enemy':'fight','lostfriend':'irritate','rejection':'invite',
      'kissreject':'kiss','hugreject':'hug','giftreject':'gift'}
LIFE_STATS=dict(ticks=0,away=0,contacts=0,fulfilled=0,feared=0,achieved=0)
alarm_handle=None
alarm_zone=None

def age_name(info):
    return normalize(str(getattr(getattr(info,'age',None),'name','')))

def eligible_life(info):
    return bool(info and info.is_npc and info.is_human and not getattr(info,'is_dead',False)
                and not getattr(info,'is_ghost',False)
                and age_name(info) in ('child','teen','youngadult','adult','elder'))

# These NPCs are managed by pack services. Keep household and progression writes out.
SPECIAL_TRAITS=set(('trait_grimreaper trait_bonehilda trait_guidry trait_isbutler trait_scarecrow '
    'trait_holidaytradition_fatherwinter trait_hidden_landlord trait_roommatenpc_standard '
    'trait_specialnpc_isftueroommate trait_specialnpcs_cryptid trait_specialnpcs_babyariel '
    'trait_hidden_ep14world_npc_horsetrainer trait_hidden_ep14world_npc_mysteriousrancher').split())
SPECIAL_PREFIX=('trait_magicsage_', 'trait_hidden_skeleton', 'trait_hidden_professornpc_',
                'trait_hidden_cottageworld_npc_', 'trait_specialnpcs_ep16specialnpc_')

def pack_reserved(info,campus=False):
    resident=campus and campus_member(info)
    if getattr(info,'travel_group_id',0) or (getattr(info,'roommate_zone_id',0) and not resident):return True
    travel=getattr(info,'is_in_travel_group',False)
    if callable(travel):travel=travel()
    if travel:return True
    jobs=getattr(getattr(info,'career_tracker',None),'careers',{}) or {}
    if any('_npc_' in label(job) for job in jobs.values()):return True
    for trait in getattr(info,'get_traits',lambda:())() or ():
        name=label(trait)
        if resident and name=='trait_roommatenpc_standard':continue
        if name in SPECIAL_TRAITS or name.startswith(SPECIAL_PREFIX):return True
        if name.startswith('trait_batuu_') and name.endswith('_identifier'):return True
    return False

def away(info,campus=False):
    if not eligible_life(info) or not getattr(info,'household_id',0):return False
    if info.household_id==services.active_household_id():return False
    if info.is_instanced():return False
    ref=getattr(info,'_sim_ref',None)
    if ref is not None and (not callable(ref) or ref() is not None):return False
    home=getattr(info,'household',None)
    if not home or getattr(home,'hidden',False) or getattr(home,'is_player_household',False):return False
    hidden=getattr(services,'hidden_sim_service',lambda:None)()
    if hidden and hidden.is_hidden(info.sim_id):return False
    if pack_reserved(info,campus):return False
    work=getattr(getattr(info,'career_tracker',None),'currently_at_work',False)
    return not (work() if callable(work) else work)

def career_paths(info):
    careers=getattr(getattr(info,'career_tracker',None),'careers',{}) or {}
    for career in careers.values():
        name=label(career)+' '+label(getattr(career,'current_track_tuning',None))
        for key,parts in CAREERS.items():
            if any(p in name for p in parts):yield key,career

def select_life(info,traits):
    extra=extra_goal(info,traits)
    if extra:return extra
    current=next(career_paths(info),None)
    if current:return current[0]
    aspiration=normalize(label(getattr(info,'primary_aspiration',None)))
    if 'family' in aspiration or 'familyoriented' in traits:return 'family' if info.sim_id%2 else 'marriages'
    if ('romance' in aspiration or 'romantic' in traits) and age_name(info) not in ('child','teen'):return 'romance'
    if 'catlover' in traits or 'doglover' in traits:return 'petfriends'
    if 'fortune' in aspiration or 'wealth' in aspiration or 'materialistic' in traits:return 'wealth'
    if 'popularity' in aspiration or 'outgoing' in traits:return 'friends'
    if 'knowledge' in aspiration or 'serious' in traits:return 'skills'
    return ('skills','friends','wealth')[info.sim_id%3]

def contacts(info):
    tracker=info.relationship_tracker
    return (other for other in tracker.get_target_sim_infos()
            if other and other.is_human and other.sim_id!=info.sim_id and not getattr(other,'is_dead',False))

def actual_progress(info,goal):
    target=TARGETS[goal]
    if goal in EXTRA_GOALS:
        s=book.lives.get(str(info.sim_id),{})
        return extra_progress(info,goal,s,s.get('stamp',0)),target
    if goal=='petfriends':
        tracker=info.relationship_tracker
        return sum(bool(p and getattr(p,'is_pet',False) and tracker.get_relationship_score(p.sim_id)>=80)
                   for p in tracker.get_target_sim_infos()),target
    if goal=='romance':
        def lover(p):
            return any(label(b) in ('romanticcombo_lovers','romanticcombo_sweethearts')
                       for b in info.relationship_tracker.get_all_bits(p.sim_id) or ())
        return sum(lover(p) for p in contacts(info)),target
    if goal=='friends':
        return sum(stage==2 for stage in book.lives.get(str(info.sim_id),{}).get('stages',{}).values()),target
    if goal=='wealth':
        return int(getattr(getattr(info.household,'funds',None),'money',0)),target
    if goal=='skills':
        skills=info.all_skills
        if callable(skills):skills=skills()
        return sum(s.get_user_value()>=10 for s in skills),target
    if goal in ('family','marriages'):
        ids=set()
        for sid in info.genealogy.get_children_sim_ids_gen():
            child=services.sim_info_manager().get(sid)
            if not child:continue
            if goal=='family':ids.update(child.genealogy.get_children_sim_ids_gen())
            elif child.spouse_sim_id:ids.add(sid)
        return len(ids),target
    for key,career in career_paths(info):
        if key==goal:return int(career.user_level),target
    return 0,target

def thresholds(age):
    return TUNING['levels'].get(age,TUNING['levels']['adult'])

def level(s):
    return max((n for n,v in thresholds(s['age']).items() if v<=s['points']),
               key=lambda n:thresholds(s['age'])[n],default='rock bottom')

def add_points(state,points):
    ceiling=thresholds(state['age'])['perfect']
    state['points']=ceiling if state['done'] else max(0,min(ceiling,state['points']+int(points)))

def decay(s,now):
    elapsed=max(0,(now-s['decay'])//60)
    if not elapsed:return
    s['decay']+=elapsed*60
    marks=thresholds(s['age'])
    # Completed lifetime wants keep the top level. Routine decay stops at neutral.
    if s['done']:
        s['points']=marks['perfect']
    elif s['points']>marks['neutral']:
        s['points']=max(marks['neutral'],s['points']-elapsed*marks['perfect']//240)

def check_life(info,state,now):
    if now-state['checked']<360:return
    state['checked']=now
    guard_effect(observe_events,info,state,now)
    observe_milestones(info,state,now)
    guard_effect(watch_contacts,info,state,now)
    if state['done']:return
    p,total=actual_progress(info,state['goal'])
    state['progress'],state['target']=p,total
    if p>=total:
        state['done']=True
        add_points(state,AWARDS[state['goal']])
        LIFE_STATS['achieved']+=1

def rank_seed(sid,round_id,key):
    val=(sid%2147483647+round_id*7919)%2147483647
    for ch in key:val=(val*131+ord(ch))%2147483647
    return ((val*48271)%2147483647)/2147483647

def refill(info,s,now,traits=None):
    for field in ('wants','fears'):
        for k,t in list(s[field].items()):
            if t<=now:del s[field][k]
    trim_branches(s)
    process_timers(info,s,now)
    if len(s['wants'])>=4 and len(s['fears'])>=3:return
    names,axes=read_traits(info)
    if traits is None:traits=axes
    ages,asp=profile(info,names)
    pool=HOBBIES+SOCIAL_WANTS+['swim','fish','photo','bath','nap','repair','petcare',
                             'invite','tickle','sing','stargaze','greet','skillup','eat','study']
    if getattr(getattr(info,'career_tracker',None),'careers',{}) and age_name(info) in ADULTS:pool+=['income','promotion']
    age=age_name(info)
    if age in ('child','teen'):pool+=['homework']
    if age not in ('child','teen'):pool+=['flirt','kiss']
    if age=='child':pool=[k for k in pool if k not in ('repair','cook','exercise','garden','guitar','write')]
    edges=TUNING['next_actions'].get(s['last'],{})
    def rank(k):
        bias=0.5*(k in PATHS[s['goal']])+0.4*ages.get(k,0)+0.45*asp.get(k,0)
        prefs=TUNING['traits'].get(k,{})
        if any(t in prefs for t in traits):bias+=0.24
        if k in edges:bias+=0.5
        return rank_seed(info.sim_id,s['roll'],k)+bias
    for k in sorted(pool,key=rank,reverse=True):
        if len(s['wants'])>=4:break
        if k in s['wants'] or k==s['last'] or TUNING['goals'].get(k,[0])[0]<=0:continue
        hours=EVENT_BASE[k][1] if k in EVENT_BASE else max(3,min(72,TUNING['hours'].get(k,24)))
        s['wants'][k]=now+hours*60
    fears=[k for k in COSTS if possible_event(info,k) and k not in ('deathfear','familydeath','petdeath')]
    def dread(k):
        bias=0.45 if k=='betrayal' and 'jealous' in traits else 0
        if k in ('lostfriend','enemy') and s['goal']=='friends':bias+=0.32
        if k in ('rejection','hugreject') and 'shy' in traits:bias+=0.4
        return rank_seed(info.sim_id,s['roll']+47,k)+bias
    for k in sorted(fears,key=dread,reverse=True):
        if len(s['fears'])>=3:break
        if k in s['fears'] or k==s['lastFear']:continue
        s['fears'][k]=now+EVENT_BASE.get(k,(0,24))[1]*60
    s['roll']+=1

def personal(info,now):
    if not eligible_life(info):return None
    key=str(info.sim_id)
    s=book.lives.get(key)
    if not s:
        axes=read_traits(info)[1]
        s=dict(goal=select_life(info,axes),points=thresholds(age_name(info))['neutral'],progress=0,target=0,done=False,
               checked=-360,stamp=now,decay=now,wants={},fears={},roll=now//360,last='',lastFear='',
               period=-1,activity='',met=0,completed=0,scares=0,age=age_name(info))
        book.lives[key]=s
    if s['age']!=age_name(info):
        remember_story(info.sim_id,'growing',info.sim_id,0,now)
        s['age']=age_name(info)
        if not s['done'] and s['goal'] not in CAREERS:
            s['goal']=select_life(info,read_traits(info)[1])
            s['checked']=-360
        s['wants'].clear()
        s['fears'].clear()
        s.pop('nextFear',None)
        s.update(branches={},timers=[],treeLast=['',0,-1440])
        tree_event(info,s,{'teen':'teenstage','youngadult':'adultstage','elder':'elderstage'}.get(s['age']),0,now)
    if now!=s['stamp'] or not s['wants'] or not s['fears']:
        decay(s,now)
        s['stamp']=now
        refill(info,s,now)
    return s

def restore_lives(data,now):
    valid={}
    for key,s in data.items():
        if not key.isdigit() or s['stamp']>now or s['goal'] not in AWARDS:continue
        if not all(k in TUNING['goals'] and type(t)==int for k,t in s['wants'].items()):continue
        if not all(k in COSTS and type(t)==int for k,t in s['fears'].items()):continue
        if not all(type(s[x])==int for x in ('points','roll','checked','period','progress','target','met','completed','scares','decay')):continue
        if not all(type(s[x])==str for x in ('last','lastFear','activity','age')):continue
        valid[key]=s
    return valid

def fulfill(info,k,now,peer=0):
    if k not in COSTS:resolve_event(info,k,now,peer)

def fright(info,k,now,peer=0):
    if k in COSTS:resolve_event(info,k,now,peer)

def lived_event(actor,other,k,name,now):
    peer=getattr(other,'sim_id',0)
    if 'reject' in name or 'decline' in name:
        if 'propos' in name:event='engagereject'
        elif 'date' in name:event='datereject'
        else:event=REJECTS.get(k)
        if event:fright(actor,event,now,peer)
        return
    if not k:return
    if other and getattr(other,'is_npc',False):
        if k=='irritate':fright(other,'shouting' if 'yell' in name else 'insult',now,actor.sim_id)
        if k=='fight' and ('slap' in name or 'shove' in name):fright(other,'attack',now,actor.sim_id)
        if k=='prank':fright(other,'prank',now,actor.sim_id)
    fulfill(actor,k,now,peer)
def personal_factor(info,k,now,idx,peer=0):
    if previewing:return 1
    s=personal(info,now)
    if not s:return 1
    mult=1.0
    if not s['done'] and k in PATHS[s['goal']]:mult*=1.12
    if k in s['wants'] and s.get('branches',{}).get(k,[0,0])[1] in (0,peer):
        stats['goals']+=1
        mult*=1.24+min(0.16,s.get('branches',{}).get(k,EVENT_BASE.get(k,TUNING['goals'][k]))[0]/10000)
    if any(RISK.get(x)==k and s.get('branches',{}).get(x,[0,0])[1] in (0,peer) for x in s['fears']) and (k in HOSTILE or idx<130):
        mult*=0.78
    if s['points']<thresholds(s['age'])['neutral'] and k in ('talk','comfort','apology'):mult*=1.1
    if s['points']>=thresholds(s['age'])['gold'] and k in ('greet','entertain','appreciate'):mult*=1.08
    if s['done'] and k in ('entertain','play','relax'):mult*=1.08
    if s['activity']==k and now//360==s['period']:mult*=0.91
    return mult

def background_one(info,now):
    if not away(info) or not story_allow(None,info):return
    s=personal(info,now)
    period=now//360
    if s['period']>=period:return
    try:check_life(info,s,now)
    except Exception as exc:error(exc)
    s['period']=period
    s['met']=0
    active=[k for k in s['wants'] if k in HOBBIES or k=='homework']
    desired={entry[1] for key,entry in s.get('branches',{}).items()
             if key in s['wants'] and key in ('friend','bestfriend','talk','entertain','appreciate') and entry[1]}
    wants_contact=bool(desired) or any(k in SOCIAL_WANTS for k in s['wants'])
    drive=0.2+0.28*wants_contact+0.18*(s['goal']=='friends')
    _,traits=read_traits(info)
    values=read_motives(info)
    decision=decision_state(info,traits,values)
    drive+=0.30*(decision[0]['outgoing']-0.5)+0.20*decision[1].get('social',0)
    if decision[2]:drive*=0.5
    if rank_seed(info.sim_id,period,'contact')<drive and story_allow('friends',info):
        options=[]
        for peer in contacts(info):
            if not away(peer) or peer.sim_id==info.sim_id or not story_allow('friends',peer):continue
            friendship=bond_score(info,peer.sim_id,now)
            if friendship is None or friendship<=0:continue
            if friendship<RULES['contact_levels'][1] and (info.sim_id,peer.sim_id) not in book.rows and peer.sim_id not in desired:continue
            anger,_,jealous,last=book.feelings(info.sim_id,peer.sim_id,now)
            reverse=book.feelings(peer.sim_id,info.sim_id,now)
            if anger or jealous or reverse[0] or reverse[2] or (last is not None and last<360):continue
            options.append(peer)
            if friendship>=RULES['contact_levels'][0]:options.append(peer)
            if len(options)>=12 and not desired:break
        if options:
            options=[peer for peer in options if peer.sim_id in desired] or options
            peer=options[(info.sim_id+period)%len(options)]
            k=next((item for item in s['wants'] if item in ('talk','entertain','appreciate')
                    and s.get('branches',{}).get(item,[0,0])[1] in (0,peer.sim_id)),'talk')
            s['activity']=k
            s['met']=peer.sim_id
            book.add(info.sim_id,peer.sim_id,now,'awaycontact',50)
            book.add(peer.sim_id,info.sim_id,now,'awaycontact',50)
            if changes_enabled:
                pair_result(info,peer,'awaycontact',now)
                guard_effect(relay_story,info,peer,now)
            LIFE_STATS['contacts']+=1
    if not s['met'] and changes_enabled:
        guard_effect(introduce,info,s,now)
    if not s['met']:
        preferred=[k for k in PATHS[s['goal']] if k in HOBBIES]
        pool=(active if rank_seed(info.sim_id,period,'wish')<0.43 else []) or preferred or HOBBIES
        if age_name(info)=='child':pool=[k for k in pool if k in ('homework','read','tv','chess','play','game','piano','dance')] or ['play']
        if school_ready() and book.family.get('school',{}).get(str(info.sim_id),{}).get('seen')==now:
            pool=[k for k in pool if k!='homework'] or ['read']
        s['activity']=choose_pastime(info,pool,period,(values,decision),s.get('activity'))
    if changes_enabled:apply_progress(info,s,now)
    if changes_enabled and family_enabled:
        guard_effect(family_turn,info,now)
        guard_effect(adoption_turn,info,now)
    if changes_enabled:guard_effect(accident_turn,info,now)
    fulfill(info,s['activity'],now,s['met'])
    LIFE_STATS['away']+=1

def background_tick(handle):
    if not enabled or handle is not alarm_handle:return
    try:
        if services.current_zone() is not alarm_zone:return
        now=clock()
        manager=services.sim_info_manager()
        LIFE_STATS['ticks']+=1
        # One sixth of the population per hour, no catch-up on loading a save.
        people=tuple(manager.get_all())
        guard_effect(observe_adoptions,now)
        guard_effect(observe_accident,now)
        try:observe_marriages(people,now)
        except Exception as exc:error(exc)
        busy_parents=set()
        students=[]
        guard_effect(uni_tick,now,people,busy_parents,students)
        guard_effect(dorm_tick,now,people,busy_parents)
        pupils=[]
        guard_effect(school_morning,now,people,busy_parents,pupils)
        guard_effect(process_parenting,now,people,busy_parents)
        guard_effect(school_afternoon,now,pupils,busy_parents)
        guard_effect(uni_evening,now,students,busy_parents)
        for info in people:
            try:
                if not eligible_life(info):continue
                hourly_events(info,now)
                if info.sim_id%6!=now//60%6:continue
                if info.is_instanced():
                    check_life(info,personal(info,now),now)
                elif info.sim_id not in busy_parents:background_one(info,now)
            except Exception as exc:error(exc)
        guard_effect(review_shared,now)
        guard_effect(manage_rentals,now)
        guard_effect(process_resale,now,people)
        guard_effect(pay_share_rent,now)
        guard_effect(process_mortgages,now,people)
        guard_effect(process_portfolio,now,people)
        guard_effect(process_buyouts,now,people)
        guard_effect(process_stakes,now,people)
        guard_effect(process_block_sales,now,people)
        guard_effect(process_homebuy,now)
        guard_effect(process_unhoused,now,people)
        guard_effect(process_rehousing,now)
        guard_effect(process_guest_moves,now)
        guard_effect(process_shared_exits,now)
        guard_effect(refill_shared,now,people)
        guard_effect(process_shared,now,people)
        guard_effect(process_address_search,now,people)
        guard_effect(process_rentals,now,people)
        guard_effect(process_properties,now,people)
        process_homes(now)
        process_support(now)
    except Exception as exc:error(exc)

def schedule():
    global alarm_handle,alarm_zone
    current=services.current_zone()
    if current is None or (current is alarm_zone and alarm_handle is not None):return
    import alarms
    from date_and_time import create_time_span
    if alarm_handle is not None:
        try:alarms.cancel_alarm(alarm_handle)
        except Exception:pass
    alarm_handle=alarms.add_alarm(services.sim_info_manager(),create_time_span(hours=1),
                                  background_tick,repeating=True,cross_zone=False)
    alarm_zone=current

def install_background():
    from sims.sim_info_manager import SimInfoManager
    original=SimInfoManager.on_loading_screen_animation_finished
    def ready(self,*args,**kwargs):
        result=original(self,*args,**kwargs)
        try:
            now=clock()
            bind_memory(now)
            schedule()
            observe_marriages(tuple(self.get_all()),now)
        except Exception as exc:error(exc)
        return result
    SimInfoManager.on_loading_screen_animation_finished=ready

WORDS={
 'anniversary':'Золотая годовщина','partyguest':'Знаменитый гость','graduates':'Дети с дипломом',
 'partners':'Разные партнёры по вуху','cheese':'Сэндвичи с сыром','dreamdates':'Золотые свидания',
 'firstdates':'Первые свидания','businesses':'Пятизвёздочные предприятия',
 'raisedpets':'Выращенные щенки и котята','petcareers':'Обученные питомцы',
 'friends':'Близкие друзья','family':'Внуки','marriages':'Дети в браке','wealth':'Средства семьи',
 'skills':'Навыки уровня 10','petfriends':'Дружба с питомцами','romance':'Возлюбленные',
 'science':'Наука','culinary':'Кулинария','athlete':'Спорт','music':'Музыка','games':'Видеоигры',
 'politics':'Политика','business':'Бизнес','education':'Образование','law':'Право','medicine':'Медицина',
 'military':'Военная служба','media':'Медиа','dancecareer':'Танцы','space':'Космос','spy':'Разведка',
 'criminal':'Преступность','police':'Полиция','planning':'Градостроительство','ocean':'Океанология','comedy':'Сцена',
 'insult':'оскорбление','prank':'розыгрыш','attack':'пощёчина','shouting':'крик','betrayal':'измена',
 'enemy':'нажить врага','lostfriend':'потерять друга','rejection':'отказ от приглашения',
 'kissreject':'отказ в поцелуе','hugreject':'отказ в объятии','giftreject':'отказ от подарка',
 'read':'почитать','chess':'шахматы','garden':'садоводство','exercise':'тренировка','game':'видеоигры',
 'write':'писать','paint':'рисовать','guitar':'гитара','piano':'пианино','violin':'скрипка','cook':'готовка',
 'dance':'танцы','clean':'уборка','tv':'телевизор','play':'поиграть','talk':'поговорить','entertain':'пошутить',
 'appreciate':'сделать комплимент','hug':'обнять','gift':'подарить подарок','swim':'плавание','fish':'рыбалка',
 'photo':'сделать фото','bath':'принять ванну','nap':'вздремнуть','repair':'починить','petcare':'уход за питомцем',
 'homework':'уроки','flirt':'флирт','kiss':'поцелуй','perfect':'платина','gold':'золото','silver':'серебро',
 'bronze':'бронза','neutral':'обычный','severe failure':'кризис','rock bottom':'отчаяние'}
def localized_term(k):return WORDS.get(k,k or '-')

def display_name(info):
    return '{} ..{}'.format(getattr(info,'first_name','NPC'),info.sim_id%10000)

def describe_life(out,info,s):
    out('{} | {} {}/{} | {} ({} очк.){}'.format(display_name(info),localized_term(s['goal']),
        s['progress'],s['target'],localized_term(level(s)),s['points'],' | цель достигнута' if s['done'] else ''))
    out('Желания — '+', '.join(event_title(s,k) for k in s['wants']))
    out('Страхи — '+', '.join(event_title(s,k) for k in s['fears']))
    out('Исполнено {} | сбывшиеся страхи {} | последнее занятие вне участка — {}'.format(
        s['completed'],s['scares'],localized_term(s['activity'])))


