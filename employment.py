# Only ordinary salaried careers. Native tuning and household permissions are mandatory.
WORK_PATHS={
    'astronaut':('Космонавт','space','active genius','fitness logic'),
    'athletic':('Спорт','athlete','active outgoing','fitness charisma'),
    'business':('Бизнес','business','ambitious outgoing materialistic','charisma logic'),
    'criminal':('Преступность','criminal','mean kleptomaniac','mischief fitness'),
    'culinary':('Кулинария','culinary','foodie creative','cooking bartending'),
    'entertainer':('Исполнитель','music comedy','playful outgoing musiclover','comedy guitar piano violin'),
    'painter':('Художник','','creative artlover','painting'),
    'secretagent':('Тайный агент','spy','genius active','logic charisma'),
    'techguru':('Технический специалист','games','geek genius','programming videogaming'),
    'writer':('Писатель','media','creative bookworm','writing'),
    'activist':('Политика','politics','outgoing ambitious','charisma'),
    'critic':('Критик','media','foodie artlover','writing cooking'),
    'socialmedia':('Социальные сети','media','outgoing geek','charisma comedy'),
    'gardener':('Садовод','','lovesoutdoors neat','gardening'),
    'military':('Военная служба','military','active loyal','fitness logic'),
    'conservationist':('Эколог','ocean','lovesoutdoors','logic gardening'),
    'education':('Образование','education','bookworm familyoriented','logic charisma'),
    'engineer':('Инженер','','genius geek','robotics programming handiness'),
    'law':('Юриспруденция','law','ambitious serious','researchdebate charisma'),
    'civildesigner':('Строительный инженер','planning','genius lovesoutdoors','logic fabrication'),
    'corporateworker':('Офисный работник','business','ambitious loyal','logic writing')}
WORK_NAMES={prefix+k:k for prefix in ('career_adult_','careers_adult_') for k in WORK_PATHS}
WORK_EVENTS={'hire':'Приём на работу','switch':'Смена карьеры','quit':'Уход с работы',
             'retire':'Выход на пенсию','restore':'Возврат на прежнюю работу','failure':'Сбой'}
STORY_NAMES.update(resigned='уход по собственному желанию',retired='выход на пенсию',changedjob='смена карьеры')
WORK_RULES={'hire':('career',),'switch':('quit','career'),'quit':('quit',),'retire':('retire',)}

def work_key(job):
    return WORK_NAMES.get(label(job),'')

def work_weight(job,field,resolver):
    condition=getattr(getattr(job,'career_story_progression',None),field,None)
    if condition is None:return 0
    weight=condition.get_multiplier(resolver)
    return float(weight) if weight and weight>0 else 0

def work_fit(key,s,traits,skills):
    title,goals,likes,tokens=WORK_PATHS[key]
    level=max((v for name,v in skills if any(token in name for token in tokens.split())),default=0)
    return 1+4*(s.get('goal') in goals.split())+len(traits.intersection(likes.split()))+min(level,10)*0.25

def work_options(info,s,now,current,resolver):
    from careers.career_enums import CareerCategory
    names,axes=read_traits(info)
    traits=set(names)|axes
    skills=getattr(info,'all_skills',())
    if callable(skills):skills=skills()
    skills=[(label(stat),stat.get_user_value()) for stat in skills or () if hasattr(stat,'get_user_value')]
    old_fit=work_fit(work_key(current),s,traits,skills) if current else 0
    best=None
    top=0
    for kind in services.get_career_service().get_career_list():
        key=work_key(kind)
        if not key or kind.guid64 in info.career_tracker.careers:continue
        if kind.career_category!=CareerCategory.Work or not kind.is_valid_career(sim_info=info):continue
        weight=work_weight(kind,'joining',resolver)
        if not weight:continue
        fit=work_fit(key,s,traits,skills)
        if current and fit<old_fit+1:continue
        score=weight*fit*(0.75+rank_seed(info.sim_id,now//DAY,'offer-'+key)*0.5)
        if score>top:best,top=kind,score
    return best

def work_ready(info):
    tracker=getattr(info,'career_tracker',None)
    if tracker is None or not hasattr(tracker,'retirement') or tracker.retirement is not None:return False
    if not enabled or not changes_enabled or book.status in ('read failed','write failed'):return False
    if not away(info) or age_name(info) not in ADULTS or getattr(info,'is_pregnant',False):return False
    if tracker.has_custom_career or len(tracker.careers)>1:return False
    if tracker.careers:
        current=next(iter(tracker.careers.values()))
        if not work_key(current) or not current.can_quit or current.is_work_time or paid_job(info) is not current:return False
    return not services.get_career_service().is_sim_info_in_pending_career_event(info)

def work_log(info,now,action,old,new):
    rows=book.family.setdefault('employment',[])
    rows.append([now,info.sim_id,action,work_key(old),work_key(new)])
    del rows[:-60]
    book.family['stamp']=now

def work_add(tracker,instance,level=1,track=None):
    tracker.add_career(instance,show_confirmation_dialog=False,career_track=track,
        user_level_override=level,give_skipped_rewards=False,post_quit_msg=False,
        show_join_msg=False,show_icon_override_picker=False)

def change_work(info,s,now,action,old,new=None):
    if not work_ready(info) or not all(story_allow(rule,info) for rule in WORK_RULES[action]):return
    tracker=info.career_tracker
    if next(iter(tracker.careers.values()),None) is not old:return
    if old:
        if action=='retire' and age_name(info)!='elder':return
        old_level,old_track=old.user_level,old.current_track_tuning
    if new:
        if not new.is_valid_career(sim_info=info):return
        candidate=new(info)
    # The game's add_career performs the switch. Never resign before an offer.
    s.update(workDay=now//DAY,workLock=now+3*DAY)
    try:
        if new:
            work_add(tracker,candidate)
            if len(tracker.careers)!=1 or tracker.careers.get(new.guid64) is not candidate:
                raise RuntimeError('New job not confirmed')
        elif action=='retire':
            tracker.retire_career(old.guid64)
            if tracker.retirement is None or tracker.careers:raise RuntimeError('Retirement not confirmed')
        else:
            tracker.remove_career(old.guid64,post_quit_msg=False)
            if tracker.careers:raise RuntimeError('Resignation not confirmed')
    except Exception:
        work_log(info,now,'failure',old,new)
        if old and new and tracker.careers.get(old.guid64) is old and tracker.careers.get(new.guid64) is candidate:
            tracker.remove_career(new.guid64,post_quit_msg=False)
        if old and not tracker.careers and tracker.retirement is None:
            work_add(tracker,type(old)(info),old_level,old_track)
            restored=tracker.careers.get(old.guid64)
            if not restored or restored.user_level!=old_level or restored.current_track_tuning!=old_track:
                raise RuntimeError('Check previous career after failed transfer')
            work_log(info,now,'restore',old,old)
        raise
    key=new.guid64 if new else 0
    s.update(workLock=now+(3 if action=='quit' else 7)*DAY,workSeen=key,workSince=now,shifts=0)
    s.pop('jobKey',None)
    s.pop('jobLevel',None)
    if 'observed' in s:s['observed']['jobs']={str(key):candidate.user_level} if new else {}
    work_log(info,now,action,old,new)
    event={'switch':'changedjob','hire':'job','retire':'retired','quit':'resigned'}[action]
    if action!='hire':remember_story(info.sim_id,event,info.sim_id,0,now)
    if new:fulfill(info,'job',now)

def employment_turn(info,s,now):
    day=now//DAY
    if now%DAY<480 or s.get('workCheck',-1)>=day or not work_ready(info):return
    if not story_allow(None,info) or uni_job_hold(info,now):return
    s['workCheck']=day
    current=next(iter(info.career_tracker.careers.values()),None)
    uid=current.guid64 if current else 0
    if s.get('workSeen',uid)!=uid:
        s.update(workLock=now+3*DAY,workSince=now,shifts=0)
    s['workSeen']=uid
    if s.get('workLock',0)>now:return
    elder=age_name(info)=='elder'
    def roll(key):return rank_seed(info.sim_id,day,'employment-'+key)
    from event_testing.resolver import SingleSimResolver
    resolver=SingleSimResolver(info)
    if not current:
        if elder or not story_allow('career',info):return
        if roll('hire')>=(0.42 if 'job' in s.get('wants',{}) else 0.22):return
        offer=work_options(info,s,now,None,resolver)
        if offer:change_work(info,s,now,'hire',None,offer)
        return
    joined=current.join_time
    start=s.setdefault('workSince',int(joined.absolute_minutes()) if joined is not None else now)
    tenure=now-start
    if elder:
        if tenure<3*DAY or not story_allow('retire',info):return
        weight=work_weight(current,'retiring',resolver)
        if roll('retire')<min(0.4,0.15*weight):change_work(info,s,now,'retire',current)
        return
    if tenure<7*DAY or not story_allow('quit',info):return
    weight=work_weight(current,'quitting',resolver)
    if not weight:return
    if story_allow('career',info) and roll('switch')<min(0.25,0.07*weight):
        offer=work_options(info,s,now,current,resolver)
        if offer:change_work(info,s,now,'switch',current,offer)
        return
    if tenure<14*DAY or info.household.funds.money<5000 or current.user_level>=8:return
    if s.get('goal') in WORK_PATHS[work_key(current)][1].split():return
    if roll('quit')<min(0.05,0.012*weight):change_work(info,s,now,'quit',current)

def report_careers(out,suffix):
    clock()
    if suffix and not suffix.isdigit():return out('Укажите последние цифры ID сима')
    rows=[row for row in book.family.get('employment',[]) if str(row[1]).endswith(suffix)]
    if not rows:return out('Карьерных событий мода пока нет')
    def title(key):return WORK_PATHS[key][0] if key in WORK_PATHS else '—'
    for stamp,sid,action,before,after in reversed(rows[-8:]):
        p=services.sim_info_manager().get(sid)
        out('День {} | {} | {} | {} → {}'.format(stamp//DAY+1,display_name(p) if p else str(sid),WORK_EVENTS[action],title(before),title(after)))
