# Compiled event categories and contextual transitions, per Sim and per slot.
EVENT_RULES=TUNING['event_rules']
EVENT_BASE=TUNING['event_defaults']
ADULT_EVENTS=set('flirt kiss love steady wedding engaged birth birthfear date askdate dreamdate bad_date spousebreak steadybreak splitfear divorcefear lostlove flirtreject kissreject datereject engagereject betrayal steadyfear job promotion lostjob worktop'.split())
RELATIONAL=set('talk friend bestfriend hug kiss play flirt invite gift tickle massage appreciate entertain dance prank love wedding engaged date askdate steady spousebreak steadybreak splitfear divorcefear lostlove betrayal lostfriend enemy badchat'.split())
FAMILY_EVENTS={'weddings':'wedding','externalWeddings':'wedding','divorces':'divorcefear',
               'externalDivorces':'divorcefear','dates':'date','steady':'steady',
               'breakups':'splitfear','births':'birth'}
REJECTS={'kiss':'kissreject','hug':'hugreject','gift':'giftreject','invite':'rejection',
         'entertain':'jokereject','play':'playreject','flirt':'flirtreject','dance':'dancereject',
         'tickle':'ticklereject','massage':'massagereject','appreciate':'praisereject',
         'askdate':'datereject','sing':'singreject','petcare':'petreject','talk':'badchat'}
RISK.update({v:k for k,v in REJECTS.items()})
WORDS.update(dict(fetch='апорт',greet='познакомиться',invite='пригласить в гости',tickle='пощекотать',massage='массаж',
 friend='подружиться',bestfriend='стать лучшими друзьями',date='свидание',askdate='пригласить на свидание',
 love='влюбиться',wedding='свадьба',engaged='помолвка',birth='завести ребёнка',birthfear='рождение ребёнка',
 dreamdate='идеальное свидание',bad_date='неудачное свидание',skillup='повысить навык',skillmax='освоить навык',
 skilldown='потерять уровень навыка',job='устроиться на работу',promotion='получить повышение',
 worktop='вершина карьеры',income='заработать деньги',lostjob='увольнение',broke='разорение',
 spousebreak='развестись',steadybreak='расстаться',splitfear='расставание',divorcefear='развод',
 lostlove='потерять любовь',party='устроить вечеринку',partyfear='вечеринка',childparty='день рождения',
 goodparty='удачная вечеринка',badparty='плохая вечеринка',study='учиться',stargaze='смотреть на звёзды',
 sick='заболеть',firefear='пожар',familydeath='смерть родственника',deathfear='смерть близкого',
 petdeath='смерть питомца',baby='общение с младенцем',toddler='почитать ребёнку',sing='петь',
 flirtreject='отказ во флирте',playreject='отказ поиграть',jokereject='неудачная шутка',
 praisereject='отказ от комплимента',dancereject='отказ танцевать',ticklereject='отказ от щекотки',
 massagereject='отказ от массажа',datereject='отказ от свидания',engagereject='отказ от помолвки',
 petreject='отказ питомца',singreject='отказ петь',badchat='плохой разговор',steadyfear='начало отношений',
 eat='поесть',coffee='кофе',drink='выпить сок',bar='приготовить напиток',dj='сыграть диджейский сет',
 childstage='детство',teenstage='подростковый возраст',adultstage='взросление',elderstage='старость',
 workreturn='после работы',homeworkreturn='после школы',sleep='сон',steady='начало отношений'))

def possible_event(info,k):
    if k in ADULT_EVENTS and age_name(info) not in ADULTS:return False
    if k=='homework' and age_name(info) not in ('child','teen'):return False
    spouse=getattr(info,'spouse_sim_id',0)
    if k in ('spousebreak','divorcefear') and not spouse:return False
    if k in ('wedding','engaged','engagereject','steadyfear') and spouse:return False
    if k in ('birth','birthfear') and not spouse:return False
    if k in ('splitfear','steadybreak') and not getattr(info,'steady_sim_ids',()):return False
    if k in ('promotion','lostjob','worktop','job'):
        employed=bool(getattr(getattr(info,'career_tracker',None),'careers',{}))
        if employed==(k=='job'):return False
    return True

def branch_context(info,s,peer):
    names,axes=read_traits(info)
    age=age_name(info)
    asp=aspiration_key(info,names)
    if not asp:
        asp={'family':'family','marriages':'family','friends':'popularity','wealth':'fortune',
             'romance':'romance','skills':'knowledge','cheese':'grilledcheese'}.get(s['goal'],'')
    values=read_motives(info)
    rel=bond_score(info,peer,s['stamp']) if peer else None
    return dict(age={'adult' if age=='youngadult' else age},personality=axes,aspiration={asp},
                relationship=rel,mood=sum(values.values())/len(values) if values else None,
                aspirationScore=100*s['points']/max(1,thresholds(age)['perfect']))

def branch_weight(criteria,context):
    total=1
    for dim,weight,strict,values in criteria:
        actual=context.get(dim)
        if isinstance(actual,set):hit=bool(actual.intersection(values))
        else:hit=actual is not None and min(values)<=actual<=max(values)
        if not hit and strict:return 0
        if hit:total+=weight/100
    return max(0,total)

def event_title(s,k):
    entry=s.get('branches',{}).get(k)
    if not entry or not entry[1]:return localized_term(k)
    return localized_term(k)+' (..{:04d})'.format(entry[1]%10000)

def trim_branches(s):
    s['branches']={k:v for k,v in s.get('branches',{}).items() if k in s['wants'] or k in s['fears']}

def offer_branch(info,s,src,peer,now,previous,delay=0):
    choices={}
    context=None
    for k,points,hours,inherit,prev,criteria,wait,freq in EVENT_RULES.get(src,()):
        if wait!=delay or not possible_event(info,k):continue
        field='wants' if points>0 else 'fears'
        if k in (s['last'],s['lastFear']) or k in s.get('branches',{}):continue
        if context is None:context=branch_context(info,s,peer)
        weight=branch_weight(criteria,context)
        if not weight:continue
        subject=peer if inherit and (k in RELATIONAL or k in REJECTS.values()) else 0
        if k in ('divorcefear','spousebreak'):subject=getattr(info,'spouse_sim_id',0)
        if prev and previous==prev:weight*=2
        if subject:weight*=1.25
        rank=weight*freq**0.35*(0.5+rank_seed(info.sim_id,now//60,src+k))
        if field not in choices or choices[field][0]<rank:
            choices[field]=(rank,k,points,hours,subject)
    for field,(_,k,points,hours,subject) in choices.items():
        slots=s[field]
        links=s.setdefault('branches',{})
        if k in links:continue
        if k not in slots and len(slots)>=(4 if field=='wants' else 3):
            if field=='fears' and src not in ('wedding','love','date','steady','birth','adultstage','teenstage'):
                s['nextFear']=[k,points,subject,src,now,now+hours*60]
                continue
            replace=[item for item in slots if item not in links]
            if not replace:continue
            del slots[min(replace,key=slots.get)]
        slots[k]=now+hours*60
        links[k]=[points,subject,src,now]
        s['treeCount']=s.get('treeCount',0)+1

def process_timers(info,s,now):
    if 'nextFear' in s and len(s['fears'])<3:
        k,points,peer,src,stamp,expiry=s.pop('nextFear')
        if expiry>now and k!=s['lastFear'] and possible_event(info,k) and k not in s['fears']:
            s['fears'][k]=expiry
            s['branches'][k]=[points,peer,src,stamp]
            s['treeCount']=s.get('treeCount',0)+1
    pending=s.get('timers')
    if not pending:return
    s['timers']=[]
    for due,src,peer,prev,delay in pending:
        if now<due:s['timers'].append([due,src,peer,prev,delay])
        elif now-due<1440:
            if peer and not services.sim_info_manager().get(peer):continue
            offer_branch(info,s,src,peer,now,prev,delay)

def tree_event(info,s,k,peer,now):
    if not k or k not in EVENT_RULES:return
    old,who,stamp=s.get('treeLast',['',0,-1440])
    if old==k and who==peer and now-stamp<60:return
    previous=old if not who or not peer or peer==who else ''
    s['treeLast']=[k,peer,now]
    offer_branch(info,s,k,peer,now,previous)
    for delay in sorted(set(row[6] for row in EVENT_RULES[k] if row[6])):
        pending=s.setdefault('timers',[])
        if not any(row[1:3]==[k,peer] and row[4]==delay for row in pending):
            pending.append([now+delay*60,k,peer,previous,delay])
            del pending[:-12]

def clear_invalid(info,s,now,ended=0):
    for field in ('wants','fears'):
        for k in list(s[field]):
            _,peer,src,_=s.get('branches',{}).get(k,[0,0,'',0])
            invalid=not possible_event(info,k)
            if ended and src in ('wedding','engaged','love','steady','date') and peer in (0,ended):
                invalid=True
            if peer and not invalid:
                target=services.sim_info_manager().get(peer)
                invalid=not target or getattr(target,'is_dead',False)
            if invalid:del s[field][k]
    if ended:
        s['timers']=[t for t in s.get('timers',[]) if t[2]!=ended]
        if s.get('nextFear',[0,0,0])[2]==ended:s.pop('nextFear')
    refill(info,s,now)

def resolve_event(info,k,now,peer=0):
    if not k or not info or not eligible_life(info):return
    s=personal(info,now)
    if k in ('skillmax','promotion','lostjob','familydeath','petdeath','firefear','engaged',
             'friend','bestfriend','lostfriend','enemy','dreamdate','bad_date','job','party'):
        remember_story(info.sim_id,k,info.sim_id,peer,now)
    link=s.get('branches',{}).get(k)
    if link and link[1] and peer!=link[1]:return
    positive=k in s['wants']
    if positive or k in s['fears']:
        field,last,counter,total=('wants','last','completed','fulfilled') if positive else ('fears','lastFear','scares','feared')
        del s[field][k]
        s[last]=k
        s[counter]+=1
        if link:score=link[0]
        elif positive:score=EVENT_BASE.get(k,TUNING['goals'][k])[0]
        else:score=COSTS[k]
        add_points(s,score)
        LIFE_STATS[total]+=1
        s.get('branches',{}).pop(k,None)
    tree_event(info,s,k,peer,now)
    if len(s['wants'])<4 or len(s['fears'])<3:refill(info,s,now)

def family_event(kind,a,b,now):
    k=FAMILY_EVENTS.get(kind)
    if not k:return
    for person,peer in ((a,b),(b,a)):
        if k in ('divorcefear','splitfear','birth','steady'):
            extra={'divorcefear':'spousebreak','splitfear':'steadybreak','birth':'birthfear','steady':'steadyfear'}[k]
            resolve_event(person,extra,now,peer.sim_id)
        resolve_event(person,k,now,peer.sim_id)
        if eligible_life(person) and k in ('wedding','divorcefear','splitfear'):
            clear_invalid(person,personal(person,now),now,peer.sim_id if k!='wedding' else 0)

def report_tree(out,info,now):
    s=personal(info,now)
    out('{} | переходов {} | таймеров {}'.format(display_name(info),s.get('treeCount',0),len(s.get('timers',()))))
    for field in ('wants','fears'):
        for k,expiry in s[field].items():
            link=s.get('branches',{}).get(k)
            source=localized_term(link[2]) if link else 'обычное'
            pts=link[0] if link else COSTS[k] if field=='fears' else EVENT_BASE.get(k,TUNING['goals'][k])[0]
            out('{} → {} | {:+d} | {} ч.'.format(source,event_title(s,k),pts,max(0,(expiry-now+59)//60)))

def observe_events(info,s,now):
    # Use transitions, never award an existing skill/job on first load.
    old=s.get('observed',{})
    tracker=getattr(info,'career_tracker',None)
    jobs={str(job.guid64):int(job.user_level) for job in (getattr(tracker,'careers',{}) or {}).values()
          if getattr(job,'guid64',0) and hasattr(job,'user_level')}
    all_skills=getattr(info,'all_skills',())
    if callable(all_skills):all_skills=all_skills()
    skills={str(getattr(stat,'guid64',0) or label(stat)):int(stat.get_user_value())
            for stat in all_skills or () if hasattr(stat,'get_user_value')}
    balance=getattr(getattr(info.household,'funds',None),'money',None)
    fiance=getattr(info,'fiance_sim_id',0) or 0
    s['observed']=dict(jobs=jobs,skills=skills,balance=balance,fiance=fiance)
    if not old:return
    prior=old['skills']
    if any(val>prior.get(k,0) for k,val in skills.items()):fulfill(info,'skillup',now)
    if any(val>=10>prior.get(k,0) for k,val in skills.items()):fulfill(info,'skillmax',now)
    if any(val<prior.get(k,0) for k,val in skills.items()):fright(info,'skilldown',now)
    if old['balance'] is not None and balance is not None and old['balance']>0>=balance:fright(info,'broke',now)
    if fiance and old['fiance']!=fiance:fulfill(info,'engaged',now,fiance)
    for key,value in jobs.items():
        if key not in old['jobs']:fulfill(info,'job',now)
        elif value>old['jobs'][key]:
            fulfill(info,'promotion',now)
            if value>=10:fulfill(info,'worktop',now)
    clear_invalid(info,s,now)
    # Absence of a job alone cannot distinguish resignation from firing.

def hourly_events(info,now):
    s=book.lives.get(str(info.sim_id))
    if not s:return
    work=getattr(getattr(info,'career_tracker',None),'currently_at_work',False)
    busy=bool(work() if callable(work) else work)
    returned=s.get('wasWorking',False) and not busy
    s['wasWorking']=busy
    if returned:
        pupil=age_name(info) in ('child','teen')
        observed=school_ready() and book.family.get('school',{}).get(str(info.sim_id),{}).get('seen')==now
        if not pupil or not observed:
            fulfill(info,'homeworkreturn' if pupil else 'workreturn',now)
    if any(t[0]<=now for t in s.get('timers',())):personal(info,now)
    if info.is_instanced():
        sim=info.get_sim_instance() if hasattr(info,'get_sim_instance') else None
        buffs=[label(b) for b in getattr(sim,'buff_component',()) or ()]
        for k,markers in (('sick',('buff_illness_hasillness','buff_sickness_needtopuke')),
                          ('firefear',('buff_fire_recentfire','buff_fire_onfire','buff_fire_stressed')),
                          ('familydeath',('deathofsim_child','deathofsim_parent','deathofsim_sibling','deathofsim_spouse')),
                          ('deathfear',('deathofsim_friend','deathofsim_bff')),
                          ('petdeath',('deathofpet','deathofsim_pet')),
                          ('lostjob',('buff_career_fired','buff_fired'))):
            active=any(x in buff for buff in buffs for x in markers)
            if active and not s.get('seen_'+k):fright(info,k,now)
            s['seen_'+k]=active
