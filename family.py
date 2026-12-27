# Adult-only family decisions in the same scheduler as other off-lot actions.
family_enabled=True
DAY=1440
family_stats=dict(checked=0,romance=0,dates=0,steady=0,weddings=0,breakups=0,divorces=0,pregnancies=0,births=0,
                  externalWeddings=0,externalDivorces=0)
family_note=''
family_names={'romance':'Симпатия','dates':'Свидание','steady':'Начали встречаться',
              'externalWeddings':'Брак вне мода','externalDivorces':'Развод вне мода',
              'weddings':'Брак','breakups':'Расставание','divorces':'Развод',
              'pregnancies':'Беременность','births':'Рождение ребёнка'}

def report_family(out,details):
    out('Family '+('ON' if enabled and changes_enabled and family_enabled else 'OFF')+' | '+
        ' '.join('{}={}'.format(k,v) for k,v in family_stats.items()))
    if details:
        for stamp,k,a,b in reversed(book.family.get('news',[])[-7:]):
            def title(sid):
                person=services.sim_info_manager().get(sid)
                return display_name(person) if person else '..'+str(sid%10000)
            out('День {} | {} | {} + {}'.format(stamp//DAY+1,family_names.get(k,k),title(a),title(b)))
        if family_note:out(family_note)
        if last_error:out(last_error)

def family_news(k,a,b,now):
    if k in ('weddings','divorces','externalWeddings','externalDivorces'):
        track_parents(k,a.sim_id,b.sim_id,now)
    family_stats[k]+=1
    news=book.family.setdefault('news',[])
    news.append([now,k,a.sim_id,b.sim_id])
    del news[:-40]
    guard_effect(family_story,k,a,b,now)
    guard_effect(family_event,k,a,b,now)

def family_ready(info):
    return bool(info and age_name(info) in ADULTS and away(info) and info.household
                and not getattr(info.household,'hidden',False))

def steady_ids(info):
    return set(getattr(info,'steady_sim_ids',()) or ())

def available_pair(a,b):
    if a.sim_id==b.sim_id or not family_ready(a) or not family_ready(b):return False
    for x,y in ((a,b),(b,a)):
        if x.spouse_sim_id and x.spouse_sim_id!=y.sim_id:return False
        if x.fiance_sim_id and x.fiance_sim_id!=y.sim_id:return False
        if steady_ids(x)-{y.sim_id}:return False
    return (a.spouse_sim_id==b.sim_id)==(b.spouse_sim_id==a.sim_id)

def compatible(a,b,physical=False):
    from sims.global_gender_preference_tuning import GenderPreferenceType
    kind=GenderPreferenceType.WOOHOO if physical else GenderPreferenceType.ROMANTIC
    return all(x.incest_prevention_test(y) and y.gender in x.get_attracted_genders(kind)
               for x,y in ((a,b),(b,a)))

@lru_cache(maxsize=8)
def family_resource(name,bit=False):
    from sims4.resources import Types
    mgr=services.get_instance_manager(Types.RELATIONSHIP_BIT if bit else Types.STATISTIC)
    found=next((t for t in mgr.types.values() if label(t)==name),None)
    if found is None:raise LookupError(name)
    return found

def has_relation(a,b,bit):
    return bit in (a.relationship_tracker.get_all_bits(b.sim_id) or ())

def love_score(a,b):
    return a.relationship_tracker.get_relationship_score(b.sim_id,family_resource('ltr_romance_main')) or 0

def love_delta(a,b,amount):
    before=love_score(a,b)
    a.relationship_tracker.add_relationship_score(b.sim_id,amount,family_resource('ltr_romance_main'))
    return love_score(a,b)-before

def drop_steady(a,b):
    from relationships.global_relationship_tuning import RelationshipGlobalTuning as R
    bit=R.STEADY_RELATIONSHIP_BIT
    if has_relation(a,b,bit):a.relationship_tracker.remove_relationship_bit(b.sim_id,bit)
    if has_relation(a,b,bit) or has_relation(b,a,bit):return
    for x,y in ((a,b),(b,a)):
        if y.sim_id in steady_ids(x):x.update_steady_sim_ids(y.sim_id,False)

def set_relationship(a,b,kind):
    from relationships.global_relationship_tuning import RelationshipGlobalTuning as R
    if not available_pair(a,b) or not story_allow('romance',a,b):return False
    marriage=R.MARRIAGE_RELATIONSHIP_BIT
    steady=R.STEADY_RELATIONSHIP_BIT
    tracker=a.relationship_tracker
    if kind in ('weddings','steady'):
        if not compatible(a,b) or a.spouse_sim_id or b.spouse_sim_id:return False
        bit=marriage if kind=='weddings' else steady
        tracker.add_relationship_bit(b.sim_id,bit)
        if not has_relation(a,b,bit) or not has_relation(b,a,bit):return False
        if kind=='steady':return True
        if a.spouse_sim_id!=b.sim_id or b.spouse_sim_id!=a.sim_id:
            raise RuntimeError('Marriage not confirmed by both SimInfos')
        if has_relation(a,b,R.ENGAGEMENT_RELATIONSHIP_BIT):
            tracker.remove_relationship_bit(b.sim_id,R.ENGAGEMENT_RELATIONSHIP_BIT)
        drop_steady(a,b)
        return True
    divorce=kind=='divorces'
    old=marriage if divorce else steady
    if not has_relation(a,b,old):return False
    former=family_resource('romantic-divorced' if divorce else 'romantic-broken_up',True)
    if divorce:
        tracker.remove_relationship_bit(b.sim_id,marriage)
        if a.spouse_sim_id or b.spouse_sim_id or has_relation(a,b,marriage):
            raise RuntimeError('Divorce not confirmed by game')
    drop_steady(a,b)
    if has_relation(a,b,old) or has_relation(b,a,old):return False
    if not has_relation(a,b,former):tracker.add_relationship_bit(b.sim_id,former)
    if not has_relation(a,b,former):raise RuntimeError('Former partner bit missing')
    return True

def family_journal(info):
    return book.family.setdefault('people',{}).setdefault(str(info.sim_id),{})

def child_ids(info):
    return set(info.genealogy.get_children_sim_ids_gen())

def observe_birth(info,now):
    rec=family_journal(info)
    if 'expecting' not in rec or info.is_pregnant:return
    sid,stamp,previous=rec['expecting']
    peer=services.sim_info_manager().get(sid)
    kids=child_ids(info)-set(previous)
    if peer and kids & child_ids(peer):
        family_news('births',info,peer,now)
        del rec['expecting']
    elif now-stamp>14*DAY:del rec['expecting']

def try_child(a,b,now):
    if not story_allow('child',a,b):return
    if not available_pair(a,b) or a.spouse_sim_id!=b.sim_id or b.spouse_sim_id!=a.sim_id:return
    if not compatible(a,b) or not compatible(a,b,True):return
    if any(x.is_pregnant or len(child_ids(x))>=3 or 'expecting' in family_journal(x)
           or now-family_journal(x).get('childAt',-100*DAY)<14*DAY for x in (a,b)):return
    if now-book.family.get('lastPregnancy',-100*DAY)<3*DAY:return
    flags={x.sim_id:{label(t) for t in x.get_traits()} for x in (a,b)}
    for parent,partner in ((a,b),(b,a)):
        if age_name(parent) not in ('youngadult','adult'):continue
        if 'trait_genderoptions_pregnancy_canbeimpregnated' not in flags[parent.sim_id]:continue
        if 'trait_genderoptions_pregnancy_canimpregnate' not in flags[partner.sim_id]:continue
        if 'trait_genderoptions_pregnancy_cannot_beimpregnated' in flags[parent.sim_id]:continue
        if 'trait_genderoptions_pregnancy_cannotimpregnate' in flags[partner.sim_id]:continue
        if any('trait_hateschildren' in v for v in flags.values()):continue
        if parent.household.free_slot_count<1 or not parent.household.home_zone_id:continue
        pt=parent.pregnancy_tracker
        if not pt or not pt.is_pregnancy_supported:continue
        before=list(child_ids(parent))
        pt.start_pregnancy(parent,partner)
        if parent.is_pregnant:
            book.family['lastPregnancy']=now
            for person in (a,b):family_journal(person)['childAt']=now
            family_journal(parent)['expecting']=[partner.sim_id,now,before]
            family_news('pregnancies',parent,partner,now)
        return

def current_pair(info):
    ids=steady_ids(info)
    if len(ids)>1:return -1
    return info.spouse_sim_id or info.fiance_sim_id or next(iter(ids),0)

def pick_partner(a,now):
    sid=current_pair(a)
    if sid:return services.sim_info_manager().get(sid) if sid>0 else None
    locked=family_journal(a).get('interest')
    ranked=[]
    for b in contacts(a):
        if not available_pair(a,b) or current_pair(b):continue
        if a.household_id==b.household_id or not story_allow('romance',b):continue
        rec=family_journal(b)
        if rec.get('cooldown',0)>now or now-rec.get('turn',-DAY)<DAY:continue
        interest=rec.get('interest')
        reciprocal=interest and interest[0]==a.sim_id and now-interest[1]<3*DAY
        friend=bond_score(a,b.sim_id,now)
        if friend<20 or not compatible(a,b):continue
        if any(book.feelings(x.sim_id,y.sim_id,now)[0] for x,y in ((a,b),(b,a))):continue
        love=love_score(a,b)
        if love<0:continue
        spark=chemistry(a,b,now)[2]
        if bolts(spark)<0:continue
        prior=locked and locked[0]==b.sim_id and now-locked[1]<3*DAY
        score=friend+love+0.7*spark+rank_seed(b.sim_id,now//DAY,'pair')*7
        score+=12 if prior else 0
        score+=15 if reciprocal else 0
        if interest and not reciprocal and now-interest[1]<3*DAY:score-=20
        ranked.append((score,b,bool(love>0 or prior or reciprocal)))
    if not ranked:return
    ranked.sort(key=lambda row:row[0],reverse=True)
    best=ranked[0][1]
    suitors=[b for _,b,interested in ranked if interested]
    if len(suitors)>1 and suitors[0] is best:
        state=family_journal(a)
        if now-state.get('choice',-DAY)>=DAY:
            state['choice']=now
            triangle_log('choice',a,best,suitors[1],now,'')
            remember_story(a.sim_id,'choice',best.sim_id,suitors[1].sim_id,now)
    return best

def family_turn(a,now):
    global family_note
    if not (enabled and changes_enabled and family_enabled and family_ready(a)):return
    if book.status in ('read failed','write failed'):return
    book.family['stamp']=now
    observe_birth(a,now)
    first=family_journal(a)
    if now-first.get('turn',-DAY)<DAY or first.get('cooldown',0)>now:return
    if now-first.get('scanned',-DAY)<360:return
    first['scanned']=now
    if not a.spouse_sim_id and not story_allow('romance',a):return
    b=pick_partner(a,now)
    if not b or not available_pair(a,b):return
    second=family_journal(b)
    if now-second.get('turn',-DAY)<DAY or second.get('cooldown',0)>now:return
    married=a.spouse_sim_id==b.sim_id
    can_romance=story_allow('romance',a,b)
    if not can_romance and not (married and story_allow('child',a,b)):return
    dating=b.sim_id in steady_ids(a) or a.sim_id in steady_ids(b)
    engaged=a.fiance_sim_id==b.sim_id or b.fiance_sim_id==a.sim_id
    if not married and not compatible(a,b):return
    if not (married or dating or engaged) and a.household_id==b.household_id:return
    family_stats['checked']+=1
    pair=sorted((a.sim_id,b.sim_id))
    key='{}:{}'.format(*pair)
    record=book.family.setdefault('couples',{}).setdefault(key,{})
    for state in (first,second):state['turn']=now
    friend=min(bond_score(x,y.sim_id,now) for x,y in ((a,b),(b,a)))
    love=love_score(a,b)
    anger=max(book.feelings(x.sim_id,y.sim_id,now)[0] for x,y in ((a,b),(b,a)))
    betrayal=any(betrayed(sentiment(x,y.sim_id)) for x,y in ((a,b),(b,a)))
    crush,deep,low=RULES['attraction']
    day=now//DAY
    def roll(name):return rank_seed(pair[0]+pair[1]*17,day,name)
    # Relationship crises require observations on consecutive days.
    # Do not let hearsay alone trigger divorce or nostalgia mask a native crisis.
    native=min(native_rel(a,b.sim_id),native_rel(b,a.sim_id))
    crisis=native<=low or love<=low or (anger>=0.65 or betrayal) and (love<20 or friend<20)
    if crisis and not can_romance:return
    if crisis and (married or dating):
        if now-record.get('lastBad',-10*DAY)>2*DAY:record['bad']=0
        record['bad']=record.get('bad',0)+1
        record['lastBad']=now
        if a.is_pregnant or b.is_pregnant:return
        if love>-80:love_delta(a,b,-8)
        kind='divorces' if married else 'breakups'
        if record['bad']<(4 if married else 2) or roll('split')>0.4:return
        if married and now-book.family.get('lastDivorce',-10*DAY)<7*DAY:return
        if engaged and not married:return
        if set_relationship(a,b,kind):
            if married:
                book.family['lastDivorce']=now
                queue_home(a,b,True,now)
            family_news(kind,a,b,now)
            for state in (first,second):
                state.pop('interest',None)
                state['cooldown']=now+7*DAY
            record.clear()
        return
    if can_romance:record['bad']=0
    if anger or betrayal or friend<15 or love<0:return
    if not compatible(a,b):return
    spark=chemistry(a,b,now)[2]
    if bolts(spark)<0:return
    attraction=max(0.55,min(1.45,1+spark/100))
    if married:
        since=record.setdefault('married',now)
        if now-since>=3*DAY and friend>=50 and love>=50 and roll('child')<0.18:
            try_child(a,b,now)
    if not can_romance:return
    if not (married or dating or engaged) and love==0 and roll('attraction')>0.38*attraction:return
    if not married:
        first['interest']=[b.sim_id,now]
        second['interest']=[a.sim_id,now]
    if love<95:
        gain=round((5+int(friend/15)+int(roll('spark')*5))*attraction)
        if love_delta(a,b,min(100-love,gain))>0:
            if love<=0 or love<crush<=love+gain:family_news('romance',a,b,now)
    love=love_score(a,b)
    if not (dating or engaged or married):
        if love>=crush and friend>=35 and set_relationship(a,b,'steady'):
            record['dating']=now
            family_news('steady',a,b,now)
        return
    if roll('date')<0.64*attraction:
        family_news('dates',a,b,now)
        rating=round((friend+love)*5)
        for who,peer in ((a,b),(b,a)):
            state=personal(who,now)
            state.setdefault('dates',{})[str(peer.sim_id)]=1
            if rating>=RULES['date_levels'][4]:state.setdefault('goldDates',{})['away-'+key+'-'+str(day)]=1
            book.add(who.sim_id,peer.sim_id,now,'appreciate',50)
    since=record.setdefault('dating',now)
    if not married and now-since>=3*DAY and love>=deep and friend>=55 and roll('marry')<0.45*attraction:
        if now-book.family.get('lastWedding',-DAY)<DAY:return
        if set_relationship(a,b,'weddings'):
            record['married']=now
            book.family['lastWedding']=now
            queue_home(a,b,False,now)
            family_news('weddings',a,b,now)
