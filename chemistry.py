# Directional attraction. No changes to CAS, native preference traits or romance bits.
CHEM=TUNING['chemistry']
ZODIAC='Овен Телец Близнецы Рак Лев Дева Весы Скорпион Стрелец Козерог Водолей Рыбы'.split()
TASTES=dict(neat='аккуратность',active='активность',outgoing='общительность',playful='игривость',
    serious='серьёзность',nice='доброта',creative='творчество',genius='интеллект',
    familyoriented='семейность',romantic='романтичность',ambitious='амбициозность',
    wealthy='достаток',skilled='мастерство',fitness='спорт',cooking='кулинария',music='музыка',
    fresh='ухоженность',messy='неряшливость',homebody='домоседство')
TASTE_MAP={'characteristics_clean':'neat','characteristics_messy':'messy','characteristics_highenergy':'active',
 'characteristics_ambitious':'ambitious','characteristics_cerebral':'genius','characteristics_homebody':'homebody',
 'activities_wealthy':'wealthy','activities_highlyskilled':'skilled','skillarchetypes_cooking':'cooking',
 'skillarchetypes_performer':'music','skillarchetypes_academic':'genius',
 'skillarchetypes_drinkmaking':'mixology','skillarchetypes_engineering':'engineering',
 'skillarchetypes_interpersonal':'charisma','skillarchetypes_nature':'nature','skillarchetypes_senseofhumor':'comedy',
 'characteristics_familymotivated':'familyoriented','characteristics_funny':'playful',
 'characteristics_romanceenthusiast':'romantic','characteristics_pessimistic':'gloomy',
 'characteristics_optimistic':'cheerful','characteristics_petenthusiast':'petlover',
 'characteristics_natureenthusiast':'lovesoutdoors','activities_taken':'taken'}
CAS_TITLES=dict(TASTES,mixology='миксология',engineering='инженерия',charisma='обаяние',
    nature='природа',comedy='комедия',gloomy='пессимизм',cheerful='оптимизм',
    petlover='любовь к питомцам',lovesoutdoors='любовь к природе',taken='в отношениях')
FREE_LOVE={'buff_civicpolicy_npcautonomy_freelove','buff_civicpolicy_playertracking_freelove',
           'buff_getaway_hidden_modifierrules_freelove'}

def romance_buffs(info):
    sim=getattr(info,'get_sim_instance',lambda:None)()
    return {label(buff) for buff in getattr(sim,'buff_component',()) or ()}

BOUNDARIES={'emotional':'флирт','physical':'поцелуй','woohoo':'вуху'}
ROMANCE_LOG={'choice':'Выбор между поклонниками','rival':'Соперничество','betrayal':'Нарушение границ'}
STORY_NAMES.update(rival='соперничество',choice='романтический выбор')
NO_SHARE.update(('rival','choice'))
EVENTS.add('rival')
chem_cache={}

def adult_person(p):
    return bool(p and getattr(p,'is_human',False) and age_name(p) in ADULTS
                and not getattr(p,'is_dead',False) and not getattr(p,'is_ghost',False))

def romance_category(name,k):
    key=normalize(name)
    if any(tag in key for tag in ('familykiss','kissfamily','friendly','reject','decline','fail','cancel',
            'toddler','kisscheek','kissoncheek','petkiss','askabout','discuss','gossip','fantasy','talkabout','reaction','idle')):return
    if any(tag in key for tag in ('flirtyintroductionreaction','flirtyemotion','unflirty','kissandmakeup','kissbaby','kissinfant','kisspet','kisscat','kissdog','kisshandfriendly','watchwoohoo','caughtcheating','jealousy')):return
    if any(tag in key for tag in ('civicpolicyfreelove','merfolkkiss','wanttomakeout','relexpectations')):return
    if 'woohoo' in key or 'tryforbaby' in key:
        if any(tag in key for tag in ('transition','joke','criticize','rumor','talk','partner','technique','about','mischief','funny')):return
        if not any(x in key for x in ('ask','propose','invite','attempt','want','prefer','interest')):return 'woohoo'
        return
    if 'blowakiss' in key or k=='askdate':return 'emotional'
    if k=='kiss' or 'holdhands' in key or 'makeout' in key or 'romantichug' in key:return 'physical'
    if k=='flirt' or 'serenade' in key:return 'emotional'

def taste_profile(info,now):
    sid=info.sim_id
    cached=chem_cache.get(sid)
    if cached and cached[0]==now:return cached[1]
    raw={label(t) for t in info.get_traits()}
    names,traits=read_traits(info)
    features=set(names)|traits
    if features & {'doglover','catlover','animalenthusiast','horselover'}:features.add('petlover')
    if getattr(info,'spouse_sim_id',None) or getattr(info,'fiance_sim_id',None) or steady_ids(info):features.add('taken')
    if 'sloppy' in traits:features.add('messy')
    if 'shy' in traits or 'lazy' in traits:features.add('homebody')
    if getattr(getattr(info.household,'funds',None),'money',0)>=50000:features.add('wealthy')
    skills=getattr(info,'all_skills',())
    if callable(skills):skills=skills()
    for stat in skills or ():
        if not hasattr(stat,'get_user_value'):continue
        level=stat.get_user_value()
        if level>=7:features.add('skilled')
        if level<5:continue
        key=label(stat)
        for token,tag in (('fitness','fitness'),('cooking','cooking'),('logic','genius'),('piano','music'),
                          ('guitar','music'),('violin','music'),('painting','creative'),('writing','creative'),
                          ('bartending','mixology'),('mixology','mixology'),('robotics','engineering'),
                          ('handiness','engineering'),('charisma','charisma'),('gardening','nature'),
                          ('fishing','nature'),('comedy','comedy')):
            if token in key:features.add(tag)
    needs=read_motives(info)
    if needs.get('hygiene',0)>60:features.add('fresh')
    if needs.get('hygiene',0)<-50:features.add('messy')
    # Native turn-ons take priority. Use a stable two-on/one-off profile otherwise.
    prefs={}
    native=False
    styles={}
    for name in sorted(raw):
        if not name.startswith('trait_attraction_') or not name.endswith(('_turnon','_turnoff')):continue
        native=True
        tag,polarity=name[len('trait_attraction_'):].rsplit('_',1)
        value=1 if polarity=='turnon' else -1
        if tag in TASTE_MAP:prefs[TASTE_MAP[tag]]=value
        if tag.startswith('romancestyles_'):styles[tag[14:]]=value
    if not native:
        options=sorted(TASTES,key=lambda k:rank_seed(sid,17,'taste-'+k))
        prefs={options[0]:1,options[1]:1,options[2]:-1}
    sign=int(rank_seed(sid,31,'zodiac')*12)
    profile=dict(raw=raw,traits=traits,features=features,sign=sign,prefs=prefs,styles=styles,native=native,
                 aspiration=aspiration_key(info,names),mood=sum(needs.values())/len(needs) if needs else 0)
    if len(chem_cache)>512:chem_cache.clear()
    chem_cache[sid]=(now,profile)
    return profile

def attraction_level(info,peer):
    for bit in info.relationship_tracker.get_all_bits(peer) or ():
        name=label(bit)
        if name.startswith('relbit_attraction_') and '_actor_' in name:
            for level in range(1,6):
                if name.startswith('relbit_attraction_{}_'.format(level)):return level
    return 0

def direction(a,b,now):
    x=taste_profile(a,now)
    y=taste_profile(b,now)
    native=attraction_level(a,b.sim_id)
    small,medium,_=CHEM['affinity']
    hit=sum(value for tag,value in x['prefs'].items() if tag in y['features'])
    # A native directional rating already contains appearance, style and CAS preferences.
    preferences=(0,-45,-20,0,20,40)[native] if native else hit*medium
    zodiac=CHEM['signs'][x['sign']][y['sign']]*small
    shared=small if x['aspiration'] and x['aspiration']==y['aspiration'] else 0
    personality=0
    for high,low in AXES:
        personality+=2*(int(high in x['traits'])-int(low in x['traits']))*(int(high in y['traits'])-int(low in y['traits']))
    get_score=getattr(a.relationship_tracker,'get_compatibility_score',None)
    compatibility=get_score(b.sim_id) if get_score else None
    if isinstance(compatibility,(int,float)):personality+=max(-medium,min(medium,compatibility/5))
    short,long=scales(a,b.sim_id,now)
    anger,_,jealousy,_=book.feelings(a.sim_id,b.sim_id,now)
    score=preferences+zodiac+shared+personality+0.13*short+0.17*long+x['mood']/20
    score+=CHEM['mismatch'][0]*anger+CHEM['mismatch'][1]*jealousy
    if native==1:score=min(score,CHEM['thresholds'][0])
    return round(clip_rel(score)),native

def chemistry(a,b,now):
    ab,_=direction(a,b,now)
    ba,_=direction(b,a,now)
    mutual=round(0.65*min(ab,ba)+0.35*max(ab,ba))
    if min(ab,ba)<=CHEM['thresholds'][0]:mutual=min(ab,ba)
    return ab,ba,mutual

def bolts(value):
    return sum(value>=v for v in CHEM['thresholds'][1:]) if value>CHEM['thresholds'][0] else -1

def exclusive(observer,category,now):
    names=taste_profile(observer,now)['raw']
    tag='trait_relexpectations_'+category+'exclusivity_'
    if tag+'no' in names:return False
    if tag+'yes' in names:return True
    # No invented jealousy when the native setting is unavailable.
    return None

def romance_weight(a,b,now,category):
    if not category or not adult_person(a) or not adult_person(b):return 1
    if FREE_LOVE & (romance_buffs(a)|romance_buffs(b)):return 1
    if not compatible(a,b) or (category=='woohoo' and not compatible(a,b,True)):return 0.5
    ab,ba,mutual=chemistry(a,b,now)
    if bolts(mutual)<0:return 0.5
    style={'emotional':'flirting','physical':'physicalintimacy','woohoo':'woohoo'}[category]
    value=1+max(-0.42,min(0.36,mutual/130))
    for person,other in ((a,b),(b,a)):
        profile=taste_profile(person,now)
        value*=1+0.09*profile['styles'].get(style,0)
        if current_pair(person) not in (0,other.sim_id):
            if 'loyal' in profile['traits']:value*=0.55
            partner=services.sim_info_manager().get(current_pair(person))
            if adult_person(partner) and exclusive(partner,category,now) is not False:value*=0.76
    return max(0.5,min(1.5,value))

def triangle_log(kind,owner,partner,rival,now,detail):
    log=book.family.setdefault('triangles',[])
    log.append([now,kind,owner.sim_id,partner.sim_id,rival.sim_id,detail])
    del log[:-48]
    book.family['stamp']=now

def witnessed(observer,a,b):
    sims=[p.get_sim_instance() for p in (observer,a,b)]
    watcher=sims[0]
    return all(sims) and all(watcher.can_see(sim) for sim in sims[1:])

def reaction(observer,partner,rival,category,now,committed):
    if not eligible_life(observer) or not adult_person(observer) or observer.sim_id in (partner.sim_id,rival.sim_id):return
    if not witnessed(observer,partner,rival):return
    buffs=romance_buffs(observer)
    if 'buff_jealousy_compersion' in buffs or FREE_LOVE & (buffs|romance_buffs(partner)|romance_buffs(rival)):return
    setting=exclusive(observer,category,now)
    if setting is False or (committed and setting is None):return
    if 'trait_player' in taste_profile(partner,now)['raw']:return
    if any(row[2:5]==[observer.sim_id,partner.sim_id,rival.sim_id] and now-row[0]<360
           and row[1] in ('betrayal','rival') for row in book.family.get('triangles',())):return
    tier={'emotional':0,'physical':2,'woohoo':4}[category]
    strength,penalty=CHEM['social_jealousy'][tier]
    traits=taste_profile(observer,now)['traits']
    if 'jealous' in traits:strength=min(100,strength+15)
    if committed:
        old=book.rows.get((observer.sim_id,partner.sim_id),())
        if not any(k=='betrayal' and now-t<RULES['anger_hours']*60 for t,k,v in old):
            book.add(observer.sim_id,partner.sim_id,now,'betrayal',strength)
            alter_relation(observer,partner.sim_id,now,'betrayal',-penalty,-max(1,penalty//3))
            remember_story(observer.sim_id,'betrayal',partner.sim_id,observer.sim_id,now)
            fright(observer,'betrayal',now,partner.sim_id)
    hurt=CHEM['jealousy'][tier][1]
    book.add(observer.sim_id,rival.sim_id,now,'rival',strength//2)
    alter_relation(observer,rival.sim_id,now,'rival',-hurt,0)
    remember_story(observer.sim_id,'rival',rival.sim_id,partner.sim_id,now)
    triangle_log('betrayal' if committed else 'rival',observer,partner,rival,now,category)

def witness_romance(a,b,k,name,now):
    if not enabled or not changes_enabled or not family_enabled or not adult_person(a) or not adult_person(b):return
    category=romance_category(name,k)
    if not category or a.sim_id==b.sim_id or not compatible(a,b):return
    if category=='woohoo' and not compatible(a,b,True):return
    manager=services.sim_info_manager()
    for partner,rival in ((a,b),(b,a)):
        ids=steady_ids(partner)|{getattr(partner,'spouse_sim_id',0),getattr(partner,'fiance_sim_id',0)}
        for sid in ids:
            if sid and sid!=rival.sim_id:reaction(manager.get(sid),partner,rival,category,now,True)
        for sim in manager.instanced_sims_gen():
            watcher=sim.sim_info
            if watcher.sim_id in ids or watcher.sim_id in (a.sim_id,b.sim_id) or not adult_person(watcher):continue
            interest=book.family.get('people',{}).get(str(watcher.sim_id),{}).get('interest')
            if interest and interest[0]==partner.sim_id and now-interest[1]<3*DAY and not current_pair(watcher):
                reaction(watcher,partner,rival,category,now,False)

def report_chemistry(out,first,second):
    now=clock()
    mgr=services.sim_info_manager()
    if first:
        options=[p for p in mgr.get_all() if adult_person(p) and str(p.sim_id).endswith(first)]
        if len(options)!=1:return out('Уточните ID первого взрослого сима')
    else:
        options=[s.sim_info for s in mgr.instanced_sims_gen() if adult_person(s.sim_info) and s.sim_info.is_npc]
    if not options:return out('На участке нет взрослых NPC')
    a=options[0]
    if second:
        peers=[p for p in mgr.get_all() if adult_person(p) and str(p.sim_id).endswith(second) and p.sim_id!=a.sim_id]
        if len(peers)!=1:return out('Уточните ID второго взрослого сима')
    else:peers=[p for p in contacts(a) if adult_person(p) and compatible(a,p)][:5]
    for p in ([a]+peers if second else [a]):
        x=taste_profile(p,now)
        signs={True:'+',False:'−',None:'?'}
        tastes=[signs[v>0]+CAS_TITLES[k] for k,v in x['prefs'].items()]
        out('{} | {} | {}'.format(display_name(p),ZODIAC[x['sign']],('CAS ' if x['native'] else '')+', '.join(tastes)))
        if x['native']:
            out('CAS — '+', '.join(n[17:] for n in sorted(x['raw']) if n.startswith('trait_attraction_') and n.endswith(('_turnon','_turnoff'))))
        out('Ревность — '+', '.join(title+signs[exclusive(p,k,now)] for k,title in BOUNDARIES.items()))
    if not peers:return out('Нет подходящих знакомых')
    for b in peers:
        if not compatible(a,b):return out('Романтика недоступна по правилам родства или предпочтений')
        ab,ba,total=chemistry(a,b,now)
        levels=attraction_level(a,b.sim_id),attraction_level(b,a.sim_id)
        if any(levels):out('Влечение TS4 (1–5) — {} / {}'.format(levels[0] or '?',levels[1] or '?'))
        out('{} → {} | туда {} / обратно {} | вместе {} | молнии {}'.format(
            display_name(a),display_name(b),ab,ba,total,bolts(total)))

def report_triangles(out):
    clock()
    def title(sid):
        p=services.sim_info_manager().get(sid)
        return display_name(p) if p else '..'+str(sid%10000)
    rows=book.family.get('triangles',[])
    if not rows:return out('Треугольников пока нет')
    for stamp,kind,a,b,c,key in reversed(rows[-7:]):
        out('День {} | {} {} | {} → {} | третий сим {}'.format(
            stamp//DAY+1,ROMANCE_LOG[kind],BOUNDARIES.get(key,''),title(a),title(b),title(c)))
