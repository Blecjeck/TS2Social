# Use the age-specific school career, never a teen's other jobs or clubs.
school_enabled=True
STORY_NAMES.update(gradeup='улучшение оценок',gradedown='ухудшение оценок',learnstudy='научился учиться')
NO_SHARE.update(('gradeup','gradedown','learnstudy'))
school_totals=dict(scores=0,returns=0,lessons=0,peers=0,performance=0)
SCHOOL_RU=dict(classroom='занятия',homework='уроки',study='подготовка',help='с родителем',
               play='игра',game='видеоигры',read='чтение',exercise='спорт',chess='шахматы',
               talk='общение',greet='знакомство',rest='отдых',late='опоздание',returned='после школы')

def school_ready():
    return (enabled and changes_enabled and school_enabled and book.status in ('new','saved','loaded')
            and book.session is services.sim_info_manager())

def school_job(c):
    if not getattr(c,'is_human',False) or age_name(c) not in ('child','teen'):return
    data=getattr(c,'get_school_data',lambda:None)()
    entry=getattr(data,'school_data',{}).get(c.age)
    career=getattr(entry,'school_career',None)
    if career is None:return
    return (getattr(c,'careers',None) or getattr(getattr(c,'career_tracker',None),'careers',{})).get(career.guid64)

def school_row(c,job,now):
    rows=book.family.setdefault('school',{})
    key=str(c.sim_id)
    r=rows.get(key)
    if not r or r.get('job')!=job.guid64 or r.get('age')!=age_name(c):
        r=dict(job=job.guid64,age=age_name(c),progress=0,days=0,done=0,late=0,missed=0,
               returned=-1,lesson=-1,last='',level=job.user_level,performance=0)
        rows[key]=r
    r['seen']=now
    book.family['stamp']=now
    return r

def school_stamp(c,r,k,now):
    r.update(last=k,at=now)
    book.family['stamp']=now

def school_trait(axes):
    weights=TUNING['traits'].get('homework',{})
    return sum(axes.get(k,.5)*v for k,v in weights.items())/max(1,sum(weights.values()))

@lru_cache(maxsize=1024)
def school_kind(name):
    key=normalize(name)
    if any(x in key for x in ('university','college','cheat','debug','helpwith','helphomework','askforhelp','cancel','fail','reject','parenting')):return
    if any(x in key for x in ('dohomework','homeworkdo','finishhomework','homeworkresume','resumehomework','completehomework')):return 'homework'
    if any(x in key for x in ('extracredit','studyforexam','studyforhighschool','schoolproject','homeworkextra','studyforfinal')):return 'study'
    if any(x in key for x in ('gotoschool','attendclass','attendschool','gotoclass')):return 'classroom'
    if any(x in key for x in ('skipclass','skipschool')):return 'skip'

def school_weight(sim,target,name,k,now):
    c=sim.sim_info
    if not school_ready() or not c.is_npc or age_name(c) not in ('child','teen'):return 1
    action=school_kind(name)
    peer=getattr(target,'sim_info',None)
    if not action and k not in ('play','greet','talk','read','chess','game','exercise','homework'):return 1
    if not estate_home(c.household) or not care_allowed(c):return 1
    job=school_job(c)
    if job is None:return 1
    r=book.family.get('school',{}).get(str(c.sim_id),{})
    axes,needs,urgent=snapshot(sim,now)[-1]
    school_totals['scores']+=1
    focus=school_trait(axes)
    if action=='classroom':return 1 if job.taking_day_off else 1.65+focus
    if urgent:return 1
    if action=='skip':return .95-.4*focus
    if action in ('study','homework') or k=='homework':
        if r.get('progress',0)>=100 and action!='study':return 1
        return 1.14+.65*focus+.28*(job.work_performance<0)+.24*(15<=now%DAY//60<21)
    if peer and peer is not c and age_name(peer)==age_name(c) and k in ('play','talk','greet'):
        return 1.08+.32*axes['outgoing']
    if r.get('pending') and now%DAY//60>=18 and k in ('play','game'):return .85
    return 1

def school_done(c,name,now):
    if not school_enabled or not c.is_npc or age_name(c) not in ('child','teen') or not school_ready():return
    kind=school_kind(name)
    if kind not in ('study','homework') or not estate_home(c.household) or not care_allowed(c):return
    job=school_job(c)
    if job is None:return
    r=school_row(c,job,now)
    # An interaction can end before the homework object reaches 100 percent.
    # Keep native work out of the simulated assignment and reward path.
    r.update(native=now,lesson=now)
    if kind=='homework':r.update(pending=False,nativeHW=now//DAY)
    school_stamp(c,r,kind,now)

def school_return(c,r,now):
    if r['returned']==now//DAY:return
    if r.get('pending'):
        r['missed']+=1
        if parenting_ready():
            book.family.setdefault('parenting',{}).setdefault(str(c.sim_id),{})['behavior']=[now,'guide']
    native=r.get('nativeHW')==now//DAY and now-r.get('native',-DAY)<90
    r.update(returned=now//DAY,pending=not native,progress=0,prepared=False)
    r['days']+=1
    school_totals['returns']+=1
    school_stamp(c,r,'returned',now)
    fulfill(c,'homeworkreturn',now)

def school_watch(c,now,busy,pupils):
    if not estate_home(c.household) or not care_allowed(c):return
    job=school_job(c)
    if job is None or not story_allow(None,c):return
    r=school_row(c,job,now)
    day=now//DAY
    if r['level']!=job.user_level:
        improved=job.user_level>r['level']
        r.update(change=1 if improved else -1,changeDay=day)
        guard_effect(remember_story,c.sim_id,'gradeup' if improved else 'gradedown',c.sim_id,0,now)
        if parenting_ready():
            book.family.setdefault('parenting',{}).setdefault(str(c.sim_id),{})['behavior']=[now,'praise' if improved else 'guide']
    r.update(level=job.user_level,performance=round(job.work_performance,1))
    if job.taking_day_off or (getattr(job,'should_skip_next_shift',False) is True and not job.currently_at_work):
        r.pop('session',None)
        r.pop('schedule',None)
        return
    # Store the actual next interval while it is still visible before class.
    if not job.currently_at_work and not job.is_work_time:
        window=r.get('schedule')
        if not window or window[1]<=now or now<window[0]:
            r.pop('schedule',None)
            if not job.requested_day_off:
                _,start,end=job.get_next_work_time()
                if start is not None and end is not None:
                    a,b=int(start.absolute_minutes()),int(end.absolute_minutes())
                    if now<=a<b and b-a<=720:r['schedule']=[a,b]
    window=r.get('schedule')
    scheduled=window and window[0]<=now<window[1] and not job.requested_day_off
    if job.currently_at_work or job.is_work_time or scheduled:
        busy.add(c.sim_id)
        r['session']=day
        if job.currently_at_work:r['attended']=day
        late=job.is_work_time and not job.currently_at_work and getattr(job,'is_late',False)
        if callable(late):late=late()
        if late and r.get('lateDay')!=day:
            r.update(lateDay=day,late=r['late']+1)
        school_stamp(c,r,'late' if late else 'classroom',now)
        return
    if r.pop('session',None)==day:
        school_return(c,r,now)
    if away(c):pupils.append((c,job,r))

def school_assignment(c,job,r,now,helped=False):
    if not r.get('pending') or now-r['lesson']<55:return
    axes=temperament(c,read_traits(c)[1])
    progress=65+int(32*school_trait(axes))+min(12,3*r['done'])
    if helped:
        progress+=45
        r['helped']=r.get('helped',0)+1
    if r.get('learned'):progress+=25
    r.update(lesson=now,progress=min(100,r['progress']+progress))
    school_stamp(c,r,'help' if helped else 'homework',now)
    school_totals['lessons']+=1
    if not helped:guard_effect(duty_skill,c,'study')
    if r['progress']<100:return
    r.update(pending=False,done=r['done']+1)
    if not r.get('learned') and (r.get('helped',0)>=2 or r['done']>=5):
        r['learned']=True
        guard_effect(remember_story,c.sim_id,'learnstudy',c.sim_id,0,now)
    if parenting_ready():
        book.family.setdefault('parenting',{}).setdefault(str(c.sim_id),{})['behavior']=[now,'praise']
    guard_effect(fulfill,c,'homework',now)
    # One small contribution per simulated assignment. TS4 owns grade changes.
    if r.get('credit')==now//DAY or not away(c) or job.currently_at_work:return
    if not getattr(job.current_level_tuning,'performance_stat',None):return
    r['credit']=now//DAY
    before=job.work_performance
    job.add_work_performance(3 if helped else 2,None)
    after=job.work_performance
    r.update(performance=round(after,1),delta=round(after-before,1))
    if after>before:school_totals['performance']+=1

def school_help(c,now):
    if not school_ready() or not away(c):return
    r=book.family.get('school',{}).get(str(c.sim_id))
    if not r or not r.get('pending') or r.get('seen')!=now:return
    job=school_job(c)
    if job is not None:school_assignment(c,job,r,now,True)

def school_outing(c,r,peers,busy,now,axes):
    day=now//DAY
    if r.get('peerDay')==day or not story_allow('friends',c):return False
    options=[]
    for other,job,row in peers:
        if other.sim_id in busy or other.household_id==c.household_id or row.get('peerDay')==day:continue
        if age_name(other)!=r['age'] or job.guid64!=r['job']:continue
        if book.feelings(c.sim_id,other.sim_id,now)[0] or book.feelings(other.sim_id,c.sim_id,now)[0]:continue
        value=native_rel(c,other.sim_id)
        if value<0:continue
        novelty=axes['outgoing'] if not value else min(.9,.4+value/150)
        options.append((novelty+rank_seed(c.sim_id+other.sim_id,day,'classmate'),other,row,value))
    for _,other,row,value in sorted(options,key=lambda item:-item[0])[:4]:
        if not story_allow('friends',other):continue
        if any(distress(v) for k,v in read_motives(other).items() if k in ('hunger','energy','bladder','hygiene')):continue
        kind='greet' if not value else 'play' if r['age']=='child' else 'talk'
        busy.update((c.sim_id,other.sim_id))
        for actor,peer,state in ((c,other,r),(other,c,row)):
            state.update(peerDay=day,peer=peer.sim_id)
            school_stamp(actor,state,kind,now)
            s=personal(actor,now)
            s.update(activity=kind,met=peer.sim_id)
            guard_effect(fulfill,actor,kind,now,peer.sim_id)
        guard_effect(friendship,c,personal(c,now),now)
        guard_effect(pair_result,c,other,'awaycontact',now)
        if value>0:guard_effect(relay_story,c,other,now)
        school_totals['peers']+=1
        return True
    return False

def school_free(c,job,r,peers,busy,now):
    hour=now%DAY//60
    if c.sim_id in busy or not away(c) or not 9<=hour<=21:return
    if now-r.get('native',-DAY)<90 or now-r['lesson']<55:return
    state=personal(c,now)
    axes,needs,urgent=decision_state(c,read_traits(c)[1],read_motives(c))
    if urgent:
        school_stamp(c,r,'rest',now)
        return
    focus=school_trait(axes)
    day=now//DAY
    wishes=state['wants']
    if r.get('pending') and (hour>=14 or r['returned']<day):
        chance=.17+.43*focus+.22*('homework' in wishes)+.16*(job.work_performance<0)
        chance+=.14*(hour>=18)+.18*(r['returned']<day)+min(.15,.03*r['missed'])
        chance-=.18*needs.get('fun',0)
        if r.get('learned'):chance+=.12
        if rank_seed(c.sim_id,now//60,'assignment')<chance:
            busy.add(c.sim_id)
            state.update(activity='homework',met=0)
            school_assignment(c,job,r,now)
            return
    if hour>=21 or now-r.get('freeAt',-DAY)<150:return
    if 15<=hour<=19 and rank_seed(c.sim_id,now//60,'friends')<.12+.4*axes['outgoing']+.15*('talk' in wishes):
        if school_outing(c,r,peers,busy,now,axes):return
    if r.get('leisureDay')==day:return
    if r['age']=='teen' and not r.get('pending') and not r.get('prepared') and hour>=16 and rank_seed(c.sim_id,day,'study')<focus*.65:
        kind='study'
        r['prepared']=True
        guard_effect(duty_skill,c,'study')
    else:
        pool=['play','chess','read','game'] if r['age']=='child' else ['exercise','game','read','chess']
        kind=max(pool,key=lambda k:rank_seed(c.sim_id,day,k)+.45*(k in wishes)+
                 .4*axes[{'play':'playful','game':'playful','exercise':'active','read':'serious','chess':'serious'}[k]])
        guard_effect(practice,c,dict(activity=kind))
    r.update(leisureDay=day,freeAt=now)
    state.update(activity=kind,met=0)
    busy.add(c.sim_id)
    school_stamp(c,r,kind,now)
    fulfill(c,kind,now)

def school_morning(now,people,busy,pupils):
    if not school_ready():return
    for c in people:
        if eligible_life(c) and age_name(c) in ('child','teen'):
            guard_effect(school_watch,c,now,busy,pupils)
    rows=book.family.get('school',{})
    for key in tuple(rows):
        if now-rows[key]['seen']>14*DAY:rows.pop(key,None)

def school_afternoon(now,pupils,busy):
    if not pupils or not school_ready():return
    pupils.sort(key=lambda item:rank_seed(item[0].sim_id,now//DAY,'order'))
    for c,job,r in pupils:
        guard_effect(school_free,c,job,r,pupils,busy,now)

def report_school(out,mode):
    global school_enabled
    if mode in ('on','off'):school_enabled=mode=='on'
    rows=book.family.get('school',{})
    out('Школа {} | готово={} | учеников={} | {}'.format('ON' if school_enabled else 'OFF',school_ready(),
        len(rows),' '.join('{}={}'.format(k,v) for k,v in school_totals.items())))
    for key,r in sorted(rows.items(),key=lambda item:-item[1].get('at',0))[:6]:
        c=estate_person(int(key))
        name=getattr(c,'first_name','') or ''
        trend={1:'↑',-1:'↓'}.get(r.get('change'),'') if r.get('changeDay')==r['seen']//DAY else ''
        homework='в игре' if r.get('nativeHW',-2)==r['returned'] else str(r['progress'])+'%' if r['days'] else '—'
        out('{} ..{} | ур. {} | усп. {} | ДЗ {} | готово {} | не закончено {} | опоздания {} | {}'.format(
            name,key[-4:],str(r['level'])+trend,r['performance'],homework,r['done'],r['missed'],r['late'],SCHOOL_RU.get(r['last'],'—')))
