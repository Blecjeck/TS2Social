# Ask TS4 for effective per-household rules. Never rewrite the game settings.
STORY_RULES={'friends':'friendshipupdate','romance':'romanceupdate','child':'havechild',
             'career':'joincareer','in':'movein','out':'moveout','quit':'quitcareer','retire':'retire',
             'adopt':'adoptchild','pet':'adoptpet','horse':'adopthorse','accident':'accidentaldeath'}
STORY_TITLES={'friends':'дружба','romance':'романтика','child':'дети',
              'career':'найм и повышение','in':'въезд','out':'выезд','quit':'увольнение','retire':'пенсия',
              'adopt':'усыновление','pet':'кошки и собаки','horse':'лошади','accident':'несчастные случаи'}
story_catalog={}
story_blocks={}
story_lookup_time=None

def story_resource(key):
    global story_lookup_time
    if key not in story_catalog:
        minute=int(services.time_service().sim_now.absolute_minutes())
        if story_lookup_time==minute:return None
        from sims4.resources import Types
        manager=services.get_instance_manager(Types.USER_INTERFACE_INFO)
        lookup={'storyprogressionruledisplayinfo_'+v:k for k,v in STORY_RULES.items()}
        for rule in manager.types.values():
            found=lookup.get(label(rule))
            if found:story_catalog[found]=rule
        story_lookup_time=minute
    return story_catalog.get(key)

def story_busy(owner,now,ignore=None):
    tracker=owner.story_progression_tracker
    if tracker is None:return 'нет данных событий'
    if any(arc is not ignore for arc in tracker.current_arcs):return 'идёт событие'
    for arc in tracker.historical_arcs:
        for chapter in arc.historical_chapters:
            end=chapter.get_completion_time()
            if end is not None and 0<=now-end.absolute_minutes()<DAY:return 'пауза после события'
    return ''

def story_reason(key,*people,ignore=None):
    try:
        svc=services.get_story_progression_service()
        if svc is None:return 'нет службы'
        if not svc.story_progression_enabled:return 'отключено в игре'
        now=int(services.time_service().sim_now.absolute_minutes())
        rule=story_resource(key) if key else None
        if key and rule is None:return 'не найдено правило '+key
        checked=set()
        for person in people:
            h=person.household
            if h is None:return 'нет семьи'
            if getattr(h,'is_player_household',False) or getattr(h,'hidden',False) or person.household_id==services.active_household_id():
                return 'защищённая семья'
            if person.household_id not in checked:
                checked.add(person.household_id)
                rules=h.story_progression_rule_set
                if not rules.enabled:return 'семья отключена'
                if key and not rules.verify((rule,)):return 'запрещено — '+STORY_TITLES[key]
                reason=story_busy(h,now)
                if reason:return reason
                for member in h.sim_info_gen():
                    if member is person:continue
                    reason=story_busy(member,now)
                    if reason:return reason
            reason=story_busy(person,now,ignore)
            if reason:return reason
        return ''
    except Exception as exc:
        return 'нет данных '+type(exc).__name__+' '+str(exc)[:48]

def story_allow(key,*people):
    reason=story_reason(key,*people)
    if reason:
        story_blocks[reason]=story_blocks.get(reason,0)+1
        return False
    return True

def move_denied(reason):
    return reason.startswith(('запрещено','отключено','семья отключена','новой семье запрещён'))

def move_permission(mover,stay,split):
    reason=story_reason('out',mover)
    if reason:return reason
    if not split:return story_reason('in',stay)
    # A new household initially inherits the unprotected household defaults.
    try:
        rules=services.get_story_progression_service().unprotected_households_rule_set
        rule=story_resource('in')
        if not rule or not rules.verify((rule,)):return 'новой семье запрещён въезд'
    except Exception:return 'нет правил новой семьи'
    return ''

def report_stories(out,suffix):
    clock()
    try:
        svc=services.get_story_progression_service()
        out('Соседские истории '+('ON' if svc.story_progression_enabled else 'OFF')+
            ' | правил {}/{}'.format(sum(story_resource(k) is not None for k in STORY_RULES),len(STORY_RULES)))
        out('Пропущено проверок — '+str(sum(story_blocks.values())))
        for reason,count in sorted(story_blocks.items(),key=lambda row:-row[1])[:4]:
            out('{} — {}'.format(reason,count))
        if suffix and not suffix.isdigit():return out('Укажите цифры ID сима')
        matches=[p for p in services.sim_info_manager().get_all() if eligible_life(p) and str(p.sim_id).endswith(suffix)]
        if suffix and len(matches)>1:return out('Уточните ID сима')
        if not matches:return out('NPC не найден')
        for p in matches[:1 if suffix else 4]:
            reason=story_reason(None,p)
            out(display_name(p)+' | '+(reason or 'семья включена'))
            if not reason:
                out(' | '.join(title+(' н/д' if not story_resource(key) else ' −' if story_reason(key,p) else ' +') for key,title in STORY_TITLES.items()))
    except Exception as exc:out('Проверка недоступна — '+type(exc).__name__+' '+str(exc)[:64])
