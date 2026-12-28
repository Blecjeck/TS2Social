# Only request TS4's accidental-death arc. Never assign a cause or edit genealogy.
ACCIDENT_ARC='simstoryarc_accidentaldeath'
ACCIDENT_CHANCE=0.001
ACCIDENT_INTERVAL=14*DAY
accident_guard_ready=False
accident_binding=None
ACCIDENT_LABELS={'queued':'Заявка принята','cancel':'Отменено','dead':'Гибель подтверждена',
                 'unknown':'Исход не подтверждён','refused':'Игра отклонила заявку'}

def accident_arc():
    from sims4.resources import Types
    if not hasattr(Types,'STORY_ARC'):return None
    manager=services.get_instance_manager(Types.STORY_ARC)
    return next((cls for cls in manager.types.values() if label(cls)==ACCIDENT_ARC),None)

def accident_enabled():
    return (accident_guard_ready and enabled and changes_enabled and not book.family.get('accidentOff',False)
            and book.status in ('new','loaded','saved') and book.session is services.sim_info_manager())

def accident_reason(info,ignore=None):
    if not accident_enabled():return 'симуляция выключена или нет журнала'
    if not family_ready(info) or not grown(info):return 'сим недоступен'
    h=info.household
    if not h.home_zone_id or home_busy(h):return 'семья занята'
    played=getattr(h,'is_played_household',False)
    if callable(played):played=played()
    if played:return 'семья игрока'
    if info.is_death_disabled() or getattr(info,'death_tracker',None) is None:return 'защита игры'
    if getattr(getattr(h,'scenario_tracker',None),'active_scenario',None) is not None:return 'идёт сценарий'
    if str(h.id) in book.family.get('adoptPending',{}):return 'ожидается пополнение'
    if any(h.id in job['homes'] for job in book.family.get('housing',{}).values()):return 'ожидается переезд'
    members=list(h.sim_info_gen())
    if not any(p is info for p in members):return 'изменился состав семьи'
    others=[p for p in members if p.sim_id!=info.sim_id]
    if others and not any(grown(p) for p in others):return 'единственный взрослый'
    return story_reason('accident',info,ignore=ignore)

def bind_accident():
    global accident_binding
    accident_binding=None
    pending=book.family.get('accidentPending')
    if pending:
        person=services.sim_info_manager().get(pending['sid'])
        tracker=getattr(person,'story_progression_tracker',None)
        if tracker:
            incident=next((arc for arc in tracker.current_arcs if label(arc)==ACCIDENT_ARC),None)
            if incident is not None:accident_binding=(book.session,incident)

def accident_record(now,request,status,detail=''):
    global accident_binding
    rows=book.family.setdefault('accidentLog',[])
    rows.append([now,request['sid'],request['name'],status,detail])
    del rows[:-32]
    book.family['stamp']=now
    if status!='queued':
        book.family.pop('accidentPending',None)
        accident_binding=None
    if status=='dead':book.family['accidentNext']=now+ACCIDENT_INTERVAL

def accident_turn(info,now):
    if not accident_enabled() or book.family.get('accidentPending') or now<book.family.get('accidentNext',0):return
    if not grown(info) or now%DAY<480:return
    day=now//DAY
    if rank_seed(info.sim_id,day,'accidental-death')>=ACCIDENT_CHANCE:return
    if accident_reason(info):return
    arc=accident_arc()
    if not arc or not native_story_candidate(info,arc):return
    if book.family.get('accidentPending'):return
    tracker=info.story_progression_tracker
    if accident_reason(info) or not tracker.can_add_arc(arc):return
    request=dict(sid=info.sim_id,home=info.household_id,name=display_name(info),time=now)
    if not tracker.add_arc(arc,zone_candidate=None):return
    book.family['accidentPending']=request
    book.family['accidentNext']=now+ACCIDENT_INTERVAL
    accident_record(now,request,'queued')
    bind_accident()
    tracker.cache_active_arcs()

def observe_accident(now):
    request=book.family.get('accidentPending')
    if not request:return
    info=services.sim_info_manager().get(request['sid'])
    tracker=getattr(info,'story_progression_tracker',None)
    if tracker and any(label(arc)==ACCIDENT_ARC and (not accident_binding or accident_binding[1] is arc)
                       for arc in tracker.current_arcs):return
    if now-request['time']>=DAY:accident_record(now,request,'unknown')

def install_accident_guard():
    global accident_guard_ready
    from story_progression.story_progression_actions.story_progression_action_death import DeathStoryProgressionAction
    from story_progression.story_progression_result import StoryProgressionResult,StoryProgressionResultType
    original=DeathStoryProgressionAction._run_story_progression_action
    if getattr(original,'ts2_accidents',False):return
    def checked(action,*args,**kwargs):
        # Leave stories started by the game alone. Only recheck our outstanding request.
        request=book.family.get('accidentPending')
        arc=getattr(action,'_owner_arc',None)
        if not request or label(arc)!=ACCIDENT_ARC:return original(action,*args,**kwargs)
        info=arc.sim_info
        if info.sim_id!=request['sid'] or book.session is not services.sim_info_manager():
            return original(action,*args,**kwargs)
        if accident_binding and accident_binding[0] is book.session and accident_binding[1] is not arc:
            return original(action,*args,**kwargs)
        now=request['time']
        try:
            now=int(services.time_service().sim_now.absolute_minutes())
            reason=accident_reason(info,arc)
            if info.household_id!=request['home']:reason='семья изменилась'
            if not 0<=now-request['time']<7*DAY:reason='истёк срок'
        except Exception as exc:
            error(exc)
            reason='проверка недоступна'
        if reason:
            accident_record(now,request,'cancel',reason)
            return StoryProgressionResult(StoryProgressionResultType.FAILED_TESTS,'TS2 Social: household no longer eligible')
        result=original(action,*args,**kwargs)
        try:
            cause=getattr(getattr(action,'_death_type',None),'name','')
            status='dead' if result and info.is_dead else ('unknown' if result else 'refused')
            accident_record(now,request,status,cause if status=='dead' else '')
        except Exception as exc:error(exc)
        return result
    checked.ts2_accidents=True
    DeathStoryProgressionAction._run_story_progression_action=checked
    accident_guard_ready=True

def report_accidents(out):
    now=clock()
    out('Несчастные случаи мода '+('ON' if accident_enabled() else 'OFF')+
        ' | правило '+('найдено' if story_resource('accident') else 'н/д')+
        ' | сценарий '+('найден' if accident_arc() else 'н/д'))
    pending=book.family.get('accidentPending')
    service=services.get_story_progression_service()
    out('Соседские истории '+('ON' if service and service.story_progression_enabled else 'OFF'))
    if pending:out('Ожидает решения TS4 — '+pending['name'])
    elif now<book.family.get('accidentNext',0):
        out('Следующая заявка возможна с дня '+str(book.family['accidentNext']//DAY+1))
    rows=book.family.get('accidentLog',[])
    if not rows:return out('Заявок мода пока нет')
    for stamp,sid,name,status,detail in reversed(rows[-8:]):
        out('День {} | {} | {} {}'.format(stamp//DAY+1,name,ACCIDENT_LABELS[status],detail))
