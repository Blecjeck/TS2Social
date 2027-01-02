# Child-directed care. Native autonomy owns routing, availability and outcomes.
parenting_enabled=True
parent_scores=0
NURSERY=('baby','newborn','infant')
DEPENDENTS=NURSERY+('toddler','child','teen')
DUTY_NAMES=dict(feed='кормление',diaper='смена подгузника',bath='купание',bed='укладывание',
    soothe='утешение',play='совместная игра',read='чтение',potty='горшок',walk='первые шаги',
    talk='обучение речи',think='занятие с карточками',study='помощь с учёбой',guide='наставление',
    praise='похвала',cuddle='ласка',tummy='игра на животе',manners='хорошие манеры')
DUTY_NEED=dict(feed='hunger',diaper='hygiene',bath='hygiene',bed='energy',potty='bladder',
               soothe='social',play='fun',read='fun',cuddle='social')
DUTY_KEYS=(
 ('diaper','changediaper changedirtydiaper diaperchange'),('potty','pottytrain teachpotty helpwithpotty'),
 ('study','helphomework helpwithhomework homeworkhelp helpwithschoolproject assistwithproject'),
 ('read','readtosleep readtochild readtotoddler readtoinfant readbookto readtoyoungster'),
 ('bed','tuckin puttobed puttosleep putinfanttosleep puttoddlertobed tobedtoddler'),
 ('bath','givebath giveabath givebubblebath batheinfant bathetoddler'),
 ('feed','bottlefeed breastfeed feedbaby feedinfant feedtoddler highchairgivefood'),
 ('walk','teachtowalk practicewalking learntowalk practicestanding'),('talk','teachtotalk talkpractice learntotalk'),
 ('think','flashcard teachshapes teachblocks'),('tummy','tummytime'),
 ('manners','teachmanners teachplease teachsorry teachsayplease'),
 ('praise','encouragebehavior praisegood praisechild parentingencourage'),
 ('guide','parentingdiscipline disciplinecalm influenceToDoHomework discussfeelings teachresponsibility giveadvice'),
 ('soothe','soothe comfort calmDown rockbaby rockinfant bouncebaby'),
 ('cuddle','cuddle snuggle hug familykiss'),('play','playwithbaby playwithinfant playwithtoddler peekaboo tickle playtogether'))
DUTY_KEYS=tuple((k,tuple(tokens.lower().split())) for k,tokens in DUTY_KEYS)

@lru_cache(maxsize=2048)
def duty_kind(name):
    key=normalize(name)
    if any(t in key for t in ('cancel','reject','fail','petcare','punish','yell','harsh','debug','autonomousidle','askfor','behelped')):return
    for kind,tokens in DUTY_KEYS:
        if any(t in key for t in tokens):return kind
    if any(t in key for t in ('baby','infant','toddler','bassinet')):
        if 'feed' in key:return 'feed'
        if 'bath' in key:return 'bath'
        if 'diaper' in key:return 'diaper'
        if 'crib' in key and 'put' in key:return 'bed'

def parenting_ready():
    return (enabled and parenting_enabled and changes_enabled and family_enabled
            and book.status in ('new','loaded','saved') and book.session is services.sim_info_manager())

def caregiver_rank(p,c):
    if p.household_id!=c.household_id or not grown(p):return 0
    parents=kin_ids(c,'parent')
    if p.sim_id in parents or guardian_care(p,c) or c.sim_id in child_ids(p):return 3
    if getattr(p,'spouse_sim_id',0) in parents:return 2
    if p.sim_id in kin_ids(c,'grandparent') or p.sim_id in kin_ids(c,'siblings'):return 1
    for sid in parents:
        relative=estate_person(sid)
        if relative and p.sim_id in kin_ids(relative,'siblings')|kin_ids(relative,'parent'):return 1
    return 0

def parent_style(axes,kind,age):
    category='homework' if kind=='study' else 'baby' if age in NURSERY else 'toddler'
    prefs=TUNING['traits'].get(category,{})
    affinity=sum(w*axes.get(t,.5) for t,w in prefs.items())/max(1,sum(prefs.values()))
    axis={'play':'playful','tummy':'playful','walk':'active','talk':'outgoing','read':'serious',
          'study':'serious','think':'serious','diaper':'neat','bath':'neat','potty':'neat'}.get(kind,'nice')
    return .72+.25*affinity+.36*axes[axis]

def duty_target(p,target,name):
    if target is None or not parenting_ready() or not p.is_npc:return
    c=getattr(target,'sim_info',None)
    if not c and hasattr(target,'sim_id') and hasattr(target,'genealogy'):c=target
    if not c or not getattr(c,'is_human',False) or getattr(c,'household_id',None)!=p.household_id:return
    kind=duty_kind(name)
    if not kind or age_name(c) not in DEPENDENTS:return
    if not estate_home(p.household) or not care_allowed(p) or not care_allowed(c) or not caregiver_rank(p,c):return
    return c,kind

def duty_weight(sim,target,name,now):
    global parent_scores
    p=sim.sim_info
    match=duty_target(p,target,name)
    if not match:return 1
    c,kind=match
    traits,own,jobs=snapshot(sim,now)[:3]
    if any(t in jobs for t in ('nanny','service','career','firefighter')):return 1
    needs=read_motives(c)
    need=DUTY_NEED.get(kind)
    value=needs.get(need,0)
    urgent=distress(value)
    if not urgent and any(distress(own.get(k,0)) for k in ('energy','hunger','bladder')):return 1
    row=book.family.get('parenting',{}).get(str(c.sim_id),{})
    parent_scores+=1
    behavior=row.get('behavior')
    if behavior and now-behavior[0]<360 and behavior[1]==kind:return 2.3
    if not urgent and now-row.get('at',-DAY)<35:return .65
    if value>65 and kind in ('bed','feed','bath','diaper','potty'):return .85
    boost=1.35+max(0,-value)/120+.28*urgent
    if kind in ('bed','read') and 19<=now%DAY//60<=22:boost+=.4
    if not urgent and any(distress(needs.get(k,0)) for k in ('energy','hunger','hygiene')):return .8
    return min(3.4,boost*parent_style(temperament(p,traits),kind,age_name(c)))

def log_duty(p,c,kind,now,live):
    state=book.family.setdefault('parenting',{}).setdefault(str(c.sim_id),{})
    state.update(at=now,adult=p.sim_id,last=kind)
    axis={'manners':'nice','soothe':'nice','study':'serious','read':'serious','think':'serious',
          'walk':'active','talk':'outgoing','potty':'neat','bath':'neat','play':'playful'}.get(kind)
    if kind in ('guide','praise'):
        axes=temperament(p,read_traits(p)[1])
        axis=max(('neat','outgoing','active','playful','nice','serious'),key=axes.get)
    if axis and now-state.get('lessonAt',-DAY)>=360:
        lessons=state.setdefault('lessons',{})
        lessons[axis]=min(12,lessons.get(axis,0)+1)
        state['lessonAt']=now
        snapshots.pop(c.sim_id,None)
    if kind in ('guide','praise'):state.pop('behavior',None)
    state.setdefault('times',{})[kind]=now
    log=book.family.setdefault('parentLog',[])
    log.append([now,p.sim_id,c.sim_id,kind,live])
    del log[:-48]
    book.family['stamp']=now

def parenting_done(p,target,name,now):
    if not parenting_ready():return
    if p.is_npc and p.is_human and age_name(p) in ('child','teen'):
        action=action_kind(name)
        if (action in ('homework','clean','apology','fight','irritate') and estate_home(p.household)
                and care_allowed(p)):
            state=book.family.setdefault('parenting',{}).setdefault(str(p.sim_id),{})
            state['behavior']=[now,'guide' if action in ('fight','irritate') else 'praise']
            book.family['stamp']=now
        return
    match=duty_target(p,target,name)
    if not match:return
    c,kind=match
    row=book.family.get('parenting',{}).get(str(c.sim_id),{})
    if now-row.get('at',-DAY)<10 and row.get('last')==kind:return
    log_duty(p,c,kind,now,True)

def child_options(c,now,row):
    age=age_name(c)
    small=age in NURSERY
    hour=now%DAY//60
    needs=read_motives(c)
    times=row.get('times',{})
    elapsed=now-row.get('at',-DAY)
    if elapsed<55:return []
    options=[]
    def offer(kind,base,delay=240):
        v=needs.get(DUTY_NEED.get(kind),0)
        level=distress(v)
        if now-times.get(kind,-3*DAY)<(60 if level else delay):return
        if not level and (base<=0 or v>65):return
        if not level and (elapsed<(115 if small else 175) or hour<6 or hour>=22):return
        if kind in ('play','read','cuddle') and (hour>=21 or hour<6):return
        options.append((base+level*25+max(0,-v)*.32,kind))
    if small or age=='toddler':
        offer('feed',36 if hour in (7,12,18) or small and hour in (10,15,21) else 0,180)
        if small:offer('diaper',27 if hour in (8,14,19) else 0,240)
        if age=='toddler':
            offer('potty',30 if hour in (6,11,17) else 0,300)
            offer('bath',32 if hour==19 else 0,720)
    if age!='teen':offer('bed',47 if hour==(20 if small or age=='toddler' else 21) else 0,600)
    offer('soothe',0)
    school=book.family.get('school',{}).get(str(c.sim_id),{}) if school_ready() else {}
    watched=school.get('seen')==now
    if age in ('child','teen') and not watched and 8<=hour<15:return []
    if 6<=hour<21:
        offer('play',14)
        offer('cuddle',16,480)
        if age=='infant':offer('tummy',20,480)
        if age in ('child','toddler','infant'):offer('read',31 if hour>=18 else 15,720)
        if age=='toddler':
            for kind in ('walk','talk','think','manners'):offer(kind,21,900)
        if age in ('child','teen'):
            if 15<=hour<=19:
                if not watched:offer('study',35,1200)
                elif school.get('pending') and (school['performance']<0 or school['progress'] or
                         rank_seed(c.sim_id,now//DAY,'help')<.32):offer('study',35,1200)
            behavior=row.get('behavior')
            if behavior and 0<=now-behavior[0]<720:offer(behavior[1],40,360)
            else:offer('guide',18,960)
            if age=='child':offer('manners',16,960)
            if row.get('last') in ('study','manners','guide'):offer('praise',22,900)
    return options

def duty_relief(c,kind):
    need=DUTY_NEED.get(kind,'social')
    amount={'feed':42,'diaper':45,'bath':45,'bed':32,'potty':38,'soothe':27,'play':24}.get(kind,12)
    for stat in getattr(c,'commodity_tracker',None) or ():
        name=label(stat)
        if 'motive' in name and name.endswith('_'+need):
            delta=min(75,stat.max_value)-stat.get_value()
            if delta>0:stat.add_value(min(delta,amount))
            break

def duty_skill(c,kind):
    age=age_name(c)
    if age=='toddler':
        short={'potty':'potty','walk':'movement','talk':'communication','think':'thinking',
               'read':'imagination','play':'imagination','manners':'communication'}.get(kind)
        if not short:return
        key=('nursery',short)
        if key not in skill_cache:
            from sims4.resources import Types
            manager=services.get_instance_manager(Types.STATISTIC)
            if not manager or not manager.types:return
            names=('statistic_skill_toddler_'+short,'skill_toddler_'+short)
            skill_cache[key]=next((t for t in manager.types.values() if label(t) in names and getattr(t,'is_skill',False)),None)
        cls=skill_cache[key]
    elif age in ('child','teen'):
        short={'study':'Mental','read':'Mental','play':'Motor','manners':'Social','guide':'Social'}.get(kind) if age=='child' else {'study':'Logic','guide':'Charisma'}.get(kind)
        if not short:return
        cls=resolve_skill(short,age=='child')
    else:return
    if cls is None:return
    stat=c.get_statistic(cls,add=True)
    if stat is None:return
    before=stat.get_value()
    if before<stat.max_value:
        stat.add_value(min(10,stat.max_value-before))
        verified('skill',c,before,stat.get_value())

def duty_bond(p,c,now):
    before=native_rel(p,c.sim_id)
    if before<95:p.relationship_tracker.add_relationship_score(c.sim_id,min(1,95-before))
    alter_relation(p,c.sim_id,now,'parenting',1,1)
    alter_relation(c,p.sim_id,now,'parenting',2,1)

def household_duties(h,now,busy):
    if not estate_home(h) or not h.home_zone_id:return
    members=list(h.sim_info_gen())
    kids=[c for c in members if c.sim_id not in busy and c.is_human and age_name(c) in DEPENDENTS and care_allowed(c) and free_for_contact(c)]
    if not kids or not story_allow(None,kids[0]):return
    adults=[]
    for p in members:
        if p.sim_id in busy or not grown(p) or not care_allowed(p) or not free_for_contact(p):continue
        own=read_motives(p)
        strain=max(distress(own.get(need,0)) for need in ('energy','hunger','bladder'))
        if strain>=3:continue
        adults.append((p,temperament(p,read_traits(p)[1]),strain))
    if not adults:return
    records=book.family.get('parenting',{})
    choices=[]
    for c in kids:
        row=records.get(str(c.sim_id),{})
        options=child_options(c,now,row)
        if not options:continue
        age=age_name(c)
        wait=min(DAY,now-row.get('at',now-DAY))/90
        for p,axes,strain in adults:
            rank=caregiver_rank(p,c)
            if not rank:continue
            for base,kind in options:
                if strain and base<40:continue
                score=base*parent_style(axes,kind,age)+wait+rank*4-strain*8
                if row.get('adult')==p.sim_id:score-=6
                score+=5*rank_seed(c.sim_id+p.sim_id,now//60,kind)
                choices.append((score,p,c,kind))
    for score,p,c,kind in sorted(choices,key=lambda x:-x[0]):
        if p.sim_id in busy or c.sim_id in busy:continue
        busy.update((p.sim_id,c.sim_id))
        row=records.get(str(c.sim_id),{})
        bond=now-row.get('bond',-DAY)>=720
        log_duty(p,c,kind,now,False)
        guard_effect(duty_relief,c,kind)
        guard_effect(duty_skill,c,kind)
        if kind=='study':guard_effect(school_help,c,now)
        if bond:
            book.family['parenting'][str(c.sim_id)]['bond']=now
            guard_effect(duty_bond,p,c,now)

def process_parenting(now,people,busy):
    if not parenting_ready():return
    homes={}
    ids=set()
    for c in people:
        if c.is_npc and c.is_human and age_name(c) in DEPENDENTS:
            ids.add(str(c.sim_id))
            if c.household_id:homes[c.household_id]=c.household
    for h in homes.values():guard_effect(household_duties,h,now,busy)
    rows=book.family.get('parenting',{})
    for key in tuple(rows):
        if key not in ids and now-rows[key].get('at',now)>7*DAY:rows.pop(key,None)

def report_parenting(out,mode):
    global parenting_enabled
    if mode in ('on','off'):parenting_enabled=mode=='on'
    out('Воспитание {} | готово={} | оценок={}'.format('ON' if parenting_enabled else 'OFF',parenting_ready(),parent_scores))
    for stamp,adult,child,kind,live in book.family.get('parentLog',[])[-6:]:
        out('День {} {:02d}:{:02d} ..{} → ..{} | {} ({})'.format(stamp//DAY,stamp%DAY//60,stamp%60,
            adult%10000,child%10000,DUTY_NAMES.get(kind,kind),'участок' if live else 'фон'))
