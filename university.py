# EP08 owns acceptance, course careers, grades, term transitions and graduation.
uni_enabled=True
uni_grants=True
uni_stipends=False
# TS2 BCON 7F17E3A4:2008/2009 and 7F2D0A4A:101A..101F.
UNI_MERIT=((1000,1200),(975,1100),(925,1000),(825,800),(750,700),(675,600),
           (575,500),(500,400),(425,300))
UNI_EFFORT=((5,8,9),(7,11,14))
uni_stats=dict(applications=0,enrolled=0,studied=0,meetings=0,grants=0,graduates=0,scores=0)
STORY_NAMES.update(uniStart='поступление в университет',uniDegree='университетский диплом',
                   uniGrant='стипендия',uniWarning='испытательный срок',uniStop='отстранение от учёбы')
NO_SHARE.update(('uniWarning','uniStop'))
# TS2 Mansion & Garden, BCON 7F1F7586:1002 (indices 0,1), 1003 (1, scaled to ten).
UNI_AWARD=(1000,750,8)
UNI_GOALS={'biology':'medicine ocean science','physics':'space science military',
 'computer':'games spy','economics':'business politics','communications':'media politics business',
 'culinary':'culinary','fineart':'music dancecareer',
 'arthistory':'education','psychology':'police education spy','villain':'criminal',
 'history':'law politics military','language':'media law','drama':'comedy dancecareer'}
UNI_RU=dict(NONE='без зачисления',ENROLLED='учится',PROBATION='испытательный срок',
 NOT_ENROLLED='между семестрами',GRADUATED='диплом',SUSPENDED='отстранение',DROPOUT='уход',
 apply='заявка',admit='зачисление',study='самоподготовка',paper='курсовая',presentation='презентация',
 exam='подготовка к экзамену',classroom='занятия',group='учебная группа',party='встреча студентов',
 breaktime='отдых',declined='нет доступных программ',hold='проверка зачисления',homework='задание')

def uni_ready():
    return (enabled and changes_enabled and uni_enabled and book.status in ('new','saved','loaded')
            and book.session is services.sim_info_manager())

def uni_status(dt):
    return getattr(dt.get_enrollment_status(),'name','') if dt is not None else ''

def uni_student(dt):
    return uni_status(dt) in ('ENROLLED','PROBATION') and dt.get_major() is not None

def uni_catalog():
    try:
        from sims.university.university_tuning import University
        return tuple(University.ALL_UNIVERSITIES or ()),tuple(University.ALL_DEGREES or ())
    except (ImportError,AttributeError):return (),()

def uni_record(c,now):
    r=book.family.setdefault('students',{}).setdefault(str(c.sim_id),{})
    r['seen']=now
    book.family['stamp']=now
    return r

def uni_mark(r,k,now):
    r.update(last=k,at=now)
    book.family['stamp']=now

def uni_school(c):
    s=book.family.get('school',{}).get(str(c.sim_id),{})
    if s.get('age')!='teen':return 0
    done=s.get('done',0)
    return min(1,max(0,.15*s.get('learned',False)+.35*min(1,done/4)+
                     .3*(s.get('performance',0)>0)+.2*(s.get('level',0)>=4)-
                     .05*s.get('late',0)-.08*s.get('missed',0)))

def uni_skills(c):
    skills=getattr(c,'all_skills',())
    if callable(skills):skills=skills()
    return {getattr(x,'guid64',None):x.get_user_value() for x in skills or ()
            if hasattr(x,'get_user_value') and getattr(x,'guid64',None)
            and not any(t in label(x) for t in ('hidden','toddler','child_','infant'))}

def uni_major(c,dt,catalog,now):
    available=dt.get_available_degrees_to_enroll()
    goal=personal(c,now)['goal']
    skills=uni_skills(c)
    choices=[]
    for u in catalog[0]:
        ids=available.get(u.guid64,())
        if not ids:continue
        for m in catalog[1]:
            if m.guid64 not in ids or not m.courses or not dt.is_accepted_degree(u,m):continue
            name=normalize(label(m))
            fit=any(t in name and goal in goals.split() for t,goals in UNI_GOALS.items())
            levels=[skills.get(getattr(course.course_skill_data.related_skill,'guid64',0),0)
                    for course in m.courses if course is not None]
            score=3*fit+.45*max(levels or [0])+.8*(m in u.prestige_degrees)
            score+=rank_seed(c.sim_id,0,str(u.guid64)+'-'+name)
            choices.append((score,u,m))
    return max(choices,key=lambda item:item[0])[1:] if choices else (None,None)

def uni_grant(c,dt,r,now):
    if not uni_grants or 'grant' in r:return
    if dt.get_active_scholarships() or dt.get_accepted_scholarships() or dt.get_pending_scholarships():return
    merit,skill,minimum=UNI_AWARD
    amount=merit if uni_school(c)>=.75 else skill if max(uni_skills(c).values(),default=0)>=minimum else 0
    if not amount:return
    from protocolbuffers import Consts_pb2
    funds=c.household.funds
    before=funds.money
    if before+amount>funds.MAX_FUNDS:return
    r['grant']=0
    funds.add(amount,Consts_pb2.TELEMETRY_MONEY_CAREER,sim=None,count_as_earnings=False)
    r['grant']=max(0,funds.money-before)
    if r['grant']:
        uni_stats['grants']+=1
        remember_story(c.sim_id,'uniGrant',c.sim_id,0,now)

def uni_term_award(c,dt,r,now):
    term=r.get('term')
    if not r.get('ours') or term is None or r.get('paidTerm')==term:return
    if dt.current_credits<=r.get('credits',0):return
    r['paidTerm']=term
    gpa=dt.get_gpa()
    if not uni_grants or not uni_stipends or not away(c,campus=True) or gpa is None:return
    if dt.get_active_scholarships() or dt.get_accepted_scholarships() or dt.get_pending_scholarships():return
    points=max(0,min(1000,round(gpa*250)))
    amount=next((v for cutoff,v in UNI_MERIT if points>=cutoff),0)
    if not amount:return
    from protocolbuffers import Consts_pb2
    funds=c.household.funds
    before=funds.money
    if before+amount>funds.MAX_FUNDS:return
    funds.add(amount,Consts_pb2.TELEMETRY_MONEY_CAREER,sim=None,count_as_earnings=False)
    r['stipend']=max(0,funds.money-before)
    if r['stipend']:
        uni_stats['grants']+=1
        remember_story(c.sim_id,'uniGrant',c.sim_id,0,now)

def uni_apply(c,dt,now,catalog,busy):
    # Do not switch existing majors, enroll over a job, or retry a partial enrollment.
    if age_name(c)!='youngadult' or not dt.allowed_to_enroll or dt.get_major() is not None:return
    if c.career_tracker is None or getattr(c,'is_played_sim',False) or dt.previous_majors or dt.course_infos or c.career_tracker.careers or c.career_tracker.has_custom_career:return
    if getattr(c,'is_pregnant',False) or not c.household.home_zone_id or not away(c):return
    if any(('highschool' in label(t) and ('dropout' in label(t) or 'expelled' in label(t))) for t in c.get_traits()):return
    day=now//DAY
    r=book.family.get('students',{}).get(str(c.sim_id),{})
    if 'attempt' in r or day<r.get('next',0) or not story_allow('career',c):return
    if dt.get_pending_scholarships():return
    root=book.family
    if root.get('uniIntake',-1)==day:return
    axes=temperament(c,read_traits(c)[1])
    school=uni_school(c)
    if 'applied' in r and now-r['applied']>7*DAY:
        r.pop('applied')
        r['next']=day+4
        r['last']='declined'
        return
    if 'applied' not in r:
        if rank_seed(c.sim_id,day//4,'university')>.12+.32*axes['serious']+.35*school:return
        if root.get('uniApplicationsDay')!=day:root.update(uniApplicationsDay=day,uniApplications=0)
        if root['uniApplications']>=3:return
        root['uniApplications']+=1
        r=uni_record(c,now)
        r.update(applied=now,next=day+1)
        uni_mark(r,'apply',now)
        uni_stats['applications']+=1
        return
    if now-r['applied']<1440:return
    uni_record(c,now)
    r['next']=day+4
    dt.process_acceptance(False)
    u,m=uni_major(c,dt,catalog,now)
    if m is None:
        uni_mark(r,'declined',now)
        return
    count=2+int(school>=.6 or axes['serious']>.65)
    if any(age_name(x) in ('infant','baby','toddler') for x in c.household.sim_info_gen()):count=1
    count=min(count,len(m.courses),dt.TERM_COURSE_COUNT.upper_bound,dt.get_credits_remaining(u.guid64,m.guid64))
    if count<max(1,dt.TERM_COURSE_COUNT.lower_bound) or len(dt.ALL_UNIVERSITY_COURSE_CAREER_SLOTS)<count:return
    if not away(c) or uni_status(dt)!='NONE' or not dt.allowed_to_enroll:return
    root['uniIntake']=day
    r['attempt']=now
    uni_mark(r,'hold',now)
    busy.add(c.sim_id)
    dt.enroll(m,u,count,[])
    if not uni_student(dt) or dt.get_major() is not m or dt.get_university() is not u:return
    if len(dt.get_career_course_slots())!=count:return
    r.update(ours=True,major=label(m),campus=label(u),status=uni_status(dt),credits=dt.current_credits)
    uni_mark(r,'admit',now)
    uni_stats['enrolled']+=1
    guard_effect(remember_story,c.sim_id,'uniStart',c.sim_id,0,now)
    guard_effect(uni_grant,c,dt,r,now)

@lru_cache(maxsize=2048)
def uni_kind(name):
    key=normalize(name)
    if any(x in key for x in ('cheat','fail','cancel','reject','sabotage','plagiar','dropout','withdraw')):return
    for k,words in (('classroom',('gotoclass','attendclass','attendlecture','takefinalexam')),
                    ('paper',('termpaper','courseworkessay')),('presentation',('coursepresentation','presentationboard','givefinalpresentation')),
                    ('study',('studyfor','studycourse','universitystudy','studygroup','tutoring')),
                    ('homework',('dohomework','homeworkdo','universityhomework','finishhomework'))):
        if any(t in key for t in words):return k

def uni_bonus(sim,target,name,k,now):
    c=sim.sim_info
    action=uni_kind(name)
    if not action and k not in ('talk','greet','homework','study'):return 1
    dt=getattr(c,'degree_tracker',None)
    if not uni_student(dt) or not estate_home(c.household) or not care_allowed(c,campus=True):return 1
    if not action and k in ('talk','greet'):
        peer=getattr(target,'sim_info',None)
        other=getattr(peer,'degree_tracker',None)
        if not uni_student(other) or other.get_university()!=dt.get_university():return 1
        return 1.26 if other.get_major()==dt.get_major() else 1.12
    if action=='classroom':return 2.1
    axes,needs,urgent=snapshot(sim,now)[-1]
    if urgent or dt.term_started_time is None:return 1
    r=book.family.get('students',{}).get(str(c.sim_id),{})
    if now-r.get('studied',-DAY)<90:return 1
    uni_stats['scores']+=1
    return 1.18+.48*axes['serious']+.42*(uni_status(dt)=='PROBATION')+.34*(r.get('left',9)<=1)

def uni_done(c,name,now):
    if not uni_enabled or not c.is_npc or not uni_kind(name) or not uni_ready() or age_name(c) not in ADULTS:return
    dt=getattr(c,'degree_tracker',None)
    if not uni_student(dt) or not estate_home(c.household) or not care_allowed(c,campus=True):return
    r=uni_record(c,now)
    r['studied']=now
    uni_mark(r,uni_kind(name),now)

def uni_watch(c,dt,status,now,busy,students):
    r=uni_record(c,now)
    old=r.get('status')
    if status not in ('DROPOUT','SUSPENDED','PROBATION'):
        guard_effect(uni_term_award,c,dt,r,now)
    r.update(status=status,credits=dt.current_credits,gpa=dt.get_gpa())
    if old!=status:
        uni_mark(r,status,now)
        event={'GRADUATED':'uniDegree','SUSPENDED':'uniStop','PROBATION':'uniWarning'}.get(status)
        if event:guard_effect(remember_story,c.sim_id,event,c.sim_id,0,now)
        if status=='GRADUATED':
            uni_stats['graduates']+=1
            for sid in kin_ids(c,'parent'):
                p=estate_person(sid)
                if p and estate_home(p.household) and care_allowed(p):
                    guard_effect(remember_story,sid,'uniDegree',c.sim_id,sid,now)
    if not uni_student(dt):return
    slots=list(dt.get_career_course_slots())
    r.update(major=label(dt.get_major()),campus=label(dt.get_university()),courses=len(slots))
    if not slots or dt.term_started_time is None:return
    start=int(dt.term_started_time.absolute_minutes())
    if r.get('term')!=start:
        r.update(term=start,terms=r.get('terms',0)+1,practice={},sessions=0)
    left=dt.get_remaining_days_in_term()
    r['left']=left if left is not None else 9
    if any(slot.currently_at_work or slot.is_work_time for slot in slots):
        busy.add(c.sim_id)
        uni_mark(r,'classroom',now)
        return
    if away(c,campus=True) and now-r.get('studied',-DAY)>=120:
        students.append((c,dt,r,slots))

def uni_review(c,dt,r,slots,now):
    choices=[]
    for slot in slots:
        data=dt.get_course_data(slot.guid64)
        if data is None:continue
        key=str(slot.guid64)
        runs=r['practice'].get(key,0)
        final=getattr(data.final_requirement_type,'name','').lower()
        info=dt.course_infos.get(slot.guid64)
        preparing=final in ('paper','presentation','exam') and not getattr(info,'final_requirement_completed',False)
        priority=slot.work_performance+9*runs-(12 if preparing and r['left']<=1 else 0)
        kind=final if preparing and (runs or r['left']<=1) else 'homework' if not runs else 'study'
        choices.append((priority,key,kind,data.course_skill_data.related_skill))
    if not choices:return
    _,key,kind,skill=min(choices,key=lambda item:item[0])
    r['practice'][key]=r['practice'].get(key,0)+1
    r.update(studied=now,sessions=r['sessions']+1,sessionDay=now//DAY)
    uni_mark(r,kind,now)
    uni_stats['studied']+=1
    s=personal(c,now)
    s.update(activity='study',met=0)
    guard_effect(fulfill,c,'study',now)
    # Course grade calculation already includes skill gains. Never add daily
    # performance again or mark a final requirement as submitted.
    if skill is None or not getattr(skill,'is_skill',False):return
    stat=c.get_statistic(skill,add=True)
    if stat is None:return
    before=stat.get_value()
    if before<stat.max_value:
        values=read_motives(c)
        mood=sum(values.values())/max(1,len(values))
        band=0 if mood<-20 else 2 if mood>25 else 1
        amount=UNI_EFFORT[int(r['left']<=1)][band]
        stat.add_value(min(amount,stat.max_value-before))
        verified('skill',c,before,stat.get_value())

def uni_meet(c,dt,r,students,busy,now):
    day=now//DAY
    if r.get('metDay')==day or not story_allow('friends',c):return False
    matches=[]
    for other,other_dt,row,slots in students:
        if other.sim_id in busy or row.get('metDay')==day or other.household_id==c.household_id:continue
        if dt.get_university()!=other_dt.get_university():continue
        same=dt.get_major()==other_dt.get_major()
        matches.append((same+rank_seed(c.sim_id+other.sim_id,day,'campus'),other,row,same,other_dt,slots))
    for _,other,row,same,other_dt,slots in sorted(matches,key=lambda item:-item[0])[:5]:
        if not away(other,campus=True) or not story_allow('friends',other) or native_rel(c,other.sim_id)<0:continue
        if book.feelings(c.sim_id,other.sim_id,now)[0] or book.feelings(other.sim_id,c.sim_id,now)[0]:continue
        if any(distress(v) for k,v in read_motives(other).items() if k in ('energy','hunger','bladder')):continue
        group=same and r.get('studied',-DAY)//DAY!=day and row.get('studied',-DAY)//DAY!=day
        busy.update((other.sim_id,c.sim_id))
        if group:
            guard_effect(uni_review,other,other_dt,row,slots,now)
            guard_effect(uni_review,c,dt,r,list(dt.get_career_course_slots()),now)
        action='talk' if native_rel(c,other.sim_id)>0 else 'greet'
        for actor,peer,state in ((c,other,r),(other,c,row)):
            state.update(metDay=day,peer=peer.sim_id)
            uni_mark(state,'group' if group else 'party',now)
            personal(actor,now).update(activity=action,met=peer.sim_id)
            guard_effect(fulfill,actor,action,now,peer.sim_id)
        guard_effect(friendship,c,personal(c,now),now,True)
        guard_effect(pair_result,c,other,'awaycontact',now)
        if action=='talk':guard_effect(relay_story,c,other,now)
        uni_stats['meetings']+=1
        return True
    return False

def uni_free(c,dt,r,slots,students,busy,now):
    if c.sim_id in busy or not away(c,campus=True):return
    day=now//DAY
    axes,needs,urgent=decision_state(c,read_traits(c)[1],read_motives(c))
    if urgent:
        uni_mark(r,'breaktime',now)
        return
    if 17<=now%DAY//60<21 and rank_seed(c.sim_id,now//60,'meet')<.1+.4*axes['outgoing']:
        if uni_meet(c,dt,r,students,busy,now):return
    if r.get('sessionDay')==day or r.get('studied',-DAY)//DAY==day:return
    interest=.11+.29*axes['serious']+.15*('study' in personal(c,now)['wants'])
    interest+=.25*(r['left']<=1)+.28*(r['status']=='PROBATION')-.1*needs.get('fun',0)
    if rank_seed(c.sim_id,now//60,'course')>=interest:return
    busy.add(c.sim_id)
    uni_review(c,dt,r,slots,now)

def uni_tick(now,people,busy,students):
    if not uni_ready():return
    hour=now%DAY//60
    catalog=uni_catalog()
    if not all(catalog):return
    rows=book.family.get('students',{})
    intake=[]
    for c in people:
        try:
            if not eligible_life(c) or age_name(c) not in ADULTS:continue
            dt=getattr(c,'degree_tracker',None)
            if dt is None:continue
            status=uni_status(dt)
            r=rows.get(str(c.sim_id),{})
            candidate=status=='NONE' and not dorm_row(c) and age_name(c)=='youngadult' and 9<=hour<16
            if not candidate and status not in ('ENROLLED','PROBATION') and not r:continue
            if not estate_home(c.household) or not care_allowed(c,campus=True) or getattr(c,'is_played_sim',False):continue
            if candidate:
                intake.append((r.get('applied',now),rank_seed(c.sim_id,now//DAY,'queue'),c,dt))
            elif status!='NONE' and story_allow(None,c):uni_watch(c,dt,status,now,busy,students)
        except Exception as exc:error(exc)
    for _,score,c,dt in sorted(intake,key=lambda item:item[:2]):
        if book.family.get('uniIntake',-1)==now//DAY:break
        guard_effect(uni_apply,c,dt,now,catalog,busy)
    for key in tuple(rows):
        if now-rows[key].get('seen',now)>28*DAY and not rows[key].get('attempt'):rows.pop(key,None)

def uni_evening(now,students,busy):
    if not 15<=now%DAY//60<=21 or not uni_ready():return
    students.sort(key=lambda item:rank_seed(item[0].sim_id,now//DAY,'studyorder'))
    for c,dt,r,slots in students:guard_effect(uni_free,c,dt,r,slots,students,busy,now)

def uni_job_hold(c,now):
    if not uni_ready():return False
    dt=getattr(c,'degree_tracker',None)
    if dt is None:return False
    if uni_student(dt) or (uni_status(dt)=='NOT_ENROLLED' and dt.get_major() is not None):return True
    row=book.family.get('students',{}).get(str(c.sim_id),{})
    return row.get('last')=='apply' and 0<=now-row['applied']<3*DAY

def report_university(out,mode):
    global uni_enabled,uni_grants,uni_stipends
    if mode in ('on','off'):uni_enabled=mode=='on'
    if mode in ('grants_on','grants_off'):uni_grants=mode=='grants_on'
    if mode in ('stipends_on','stipends_off'):uni_stipends=mode=='stipends_on'
    campuses,majors=uni_catalog()
    rows=book.family.get('students',{})
    out('Университет {} | готово={} | вузов={} программ={} | гранты={} выплаты за оценки={}'.format(
        'ON' if uni_enabled else 'OFF',uni_ready() and bool(campuses and majors),len(campuses),len(majors),uni_grants,uni_grants and uni_stipends))
    out(' '.join('{}={}'.format(k,v) for k,v in uni_stats.items()))
    for key,r in sorted(rows.items(),key=lambda x:-x[1].get('at',0))[:6]:
        c=estate_person(int(key))
        out('{} ..{} | {} | {} | кредиты {} | GPA {} | занятий {} | грант §{} | за оценки §{} | {}'.format(
            getattr(c,'first_name',''),key[-4:],UNI_RU.get(r.get('status'),'—'),r.get('major','—'),
            r.get('credits',0),r.get('gpa') if r.get('gpa') is not None else '—',r.get('sessions',0),
            r.get('grant',0),r.get('stipend',0),UNI_RU.get(r.get('last'),'—')))
