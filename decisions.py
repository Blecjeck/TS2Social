# Original advertisements, adapted to positive scores returned by TS4.
AXES=(('neat','sloppy'),('outgoing','shy'),('active','lazy'),('playful','serious'),('nice','mean'))
AXIS_NAMES=('Аккуратность','Общительность','Активность','Игривость','Доброта')
NEED_NAMES={'energy':'Энергия','hunger':'Голод','hygiene':'Гигиена','bladder':'Туалет',
            'social':'Общение','fun':'Досуг','comfort':'Комфорт','room':'Обстановка'}
CHANNELS=dict(SLOTS)
CHANNELS.update({6:'comfort',13:'room'})
# Only count benefits to the actor. Feeding a baby cannot feed the parent.
RELIEF={'eat':'hunger','cook':'hunger','sleep':'energy','nap':'energy','coffee':'energy',
        'bladder':'bladder','bath':'hygiene','shower':'hygiene','hygiene':'hygiene','teeth':'hygiene'}
PARTIAL={'nap':0.7,'coffee':0.38,'cook':0.58,'hygiene':0.35,'teeth':0.27}
LEISURE=set('play chess tv game read write paint guitar violin piano dance fish swim exercise yoga photo relax sit daydream art stargaze'.split())
STYLE={'outgoing':'talk greet entertain invite flirt dance','shy':'read write chess paint',
       'active':'exercise garden swim dance repair','lazy':'tv sit relax nap',
       'playful':'play prank entertain game dance','serious':'chess homework read write',
       'nice':'comfort hug appreciate apology gift baby toddler petcare',
       'mean':'fight irritate prank','neat':'clean shower teeth hygiene','sloppy':'play'}
STYLE={axis:set(actions.split()) for axis,actions in STYLE.items()}
# Collapse identical linear functions once, retaining the distribution by trait.
def compile_offers():
    offers={}
    for kind,slots in TUNING['channels'].items():
        row=offers.setdefault(kind,{})
        for slot,variants in slots.items():
            need=CHANNELS[slot]
            if slot in (5,7,8,9) and RELIEF.get(kind)!=need:continue
            if slot==6 and kind not in ('bath','sit','relax','nap','yoga','tv','homework'):continue
            if slot==13 and kind not in ('clean','garden'):continue
            if slot==14 and kind in ('sleep','eat','cook'):continue
            total=sum(v[3] for v in variants)
            base=sum(b*n for t,b,d,n in variants)/total
            slopes={}
            for t,b,d,n in variants:
                axis=TRAITS[t]
                slopes[axis]=slopes.get(axis,0)+d*n/total
            row[need]=(base,tuple(slopes.items()))
    for kind,(base,span) in TUNING['social_ads'].items():
        if kind not in HOSTILE:offers.setdefault(kind,{})['social']=(base,(('outgoing',span),))
    for kind in LEISURE-{'sit'}:
        offers.setdefault(kind,{}).setdefault('fun',(20,()))
    return offers
OFFERS=compile_offers()

def temperament(info,traits):
    # Stable secondary differences for sims with the same three CAS traits.
    result={'':0.5}
    lessons={}
    if not previewing and age_name(info) in ('toddler','child','teen') and parenting_ready():
        lessons=book.family.get('parenting',{}).get(str(info.sim_id),{}).get('lessons',{})
    for high,low in AXES:
        tilt=int(high in traits)-int(low in traits)
        base=0.5+0.34*tilt+0.18*(rank_seed(info.sim_id,0,high)-0.5)
        if lessons:
            base=max(.02,min(.98,base+.01*(lessons.get(high,0)-lessons.get(low,0))))
        result[high],result[low]=base,1-base
    return result

def read_motives(info,buffs=()):
    values={}
    for stat in getattr(info,'commodity_tracker',None) or ():
        if stat is None:continue
        key=label(stat)
        if 'motive' not in key:continue
        for need in SLOTS.values():
            if key.endswith(('_'+need,'_'+need+'_pet')):
                raw=stat.get_value()
                if isinstance(raw,(int,float)):values[need]=max(-100,min(100,raw))
                break
    for name in buffs:
        if 'unpleasantsurroundings' in name or 'usedirty' in name:values['room']=-65
        elif 'environment_hidden_negative' in name:values['room']=-45
        elif 'environment_hidden_positive' in name:values.setdefault('room',60)
        if 'wakeupuncomfortable' in name or 'fitness-sore' in name:values['comfort']=-55
        elif 'cozyfire' in name or 'seating_cozy' in name:values.setdefault('comfort',60)
    return values

def distress(value):
    return sum(value<=mark for mark in TUNING['distress'])

def decision_state(info,traits,values):
    axes=temperament(info,traits)
    needs={}
    for key,v in values.items():
        deficit=max(0,(50-v)/150)
        sensitivity=1.0
        if key=='social':sensitivity=0.7+0.6*axes['outgoing']
        if key=='fun':sensitivity=0.75+0.5*axes['playful']
        if key in ('hygiene','room'):sensitivity=0.75+0.5*axes['neat']
        needs[key]=(deficit**1.5+distress(v)*0.13)*sensitivity
    vital=[k for k in ('bladder','hunger','energy','hygiene') if k in values]
    urgent=min(vital,key=values.get) if vital else None
    return axes,needs,urgent if urgent and distress(values[urgent]) else None

def decision_weight(k,values,state):
    axes,needs,urgent=state
    main=RELIEF.get(k)
    offers=OFFERS.get(k,{})
    gains=[]
    for need,(base,slopes) in offers.items():
        if need not in needs:continue
        power=base+sum(slope*axes.get(axis,0.5) for axis,slope in slopes)
        gains.append(needs[need]*min(0.56,max(0,power)/100)*PARTIAL.get(k,1))
    weight=1.0
    if gains:weight+=max(gains)*0.55+sum(gains)*0.45
    if main in values:
        weight+=needs[main]*0.27*PARTIAL.get(k,1)
        if values[main]>65 and k!='cook':weight-=0.17*(values[main]-65)/35
    if k in LEISURE and values.get('fun',0)>75:weight*=0.92
    for axis,actions in STYLE.items():
        if k in actions:weight*=1+0.44*(axes[axis]-0.5)
    if urgent:
        severity=distress(values[urgent])
        if main==urgent:
            weight=max(weight,1+PARTIAL.get(k,1)*(0.36+0.12*severity))
        elif main and distress(values.get(main,100)):
            weight=min(weight,1.30)
        elif k in LEISURE or k in SOCIAL or k in ('clean','garden','cook','homework'):
            weight*=0.78-0.065*severity
    return max(0.5,min(1.85,weight))

def routine_multiplier(sid,k,now,axes):
    recent=history.get(sid)
    if not recent:return 1
    stamp,last,_=recent[-1]
    if not 0<=now-stamp<45:return 1
    if last=='bladder' and k=='hygiene':return 1.08+0.28*axes['neat']
    if last=='exercise' and k in ('bath','shower'):return 1.10+0.16*axes['neat']
    if last=='cook' and k=='eat':return 1.18
    if last=='eat' and k in ('clean','teeth'):return 1+0.28*axes['neat']
    return 1

def bound_decision(k,weight,values,state):
    urgent=state[2]
    if urgent:
        main=RELIEF.get(k)
        if main==urgent and k not in PARTIAL:
            weight=max(weight,1.36+0.12*distress(values[urgent]))
        elif main and main!=urgent:
            weight=min(weight,1.30)
        elif not main and (k in LEISURE or k in SOCIAL or k in ('clean','homework','study','garden')):
            weight=min(weight,1.12-0.08*distress(values[urgent]))
    return max(0.5,min(1.85,weight))

def record_candidate(sim,k,base,mult,now):
    # Keep only the latest minute of evaluations per NPC, never save objects.
    if previewing or not sim.sim_info.is_human:return
    sid=sim.sim_info.sim_id
    if len(candidate_log)>256:candidate_log.clear()
    if sid not in candidate_log or candidate_log[sid][0]!=now:candidate_log[sid]=(now,{})
    row=candidate_log[sid][1]
    if k not in row or row[k][1]<base*mult:row[k]=(base,base*mult)

candidate_log={}

def choose_pastime(info,pool,period,state,previous):
    # Stable weighted draw, so a duplicate tick cannot reroll an activity.
    values,decision=state
    weights=[]
    for k in pool:
        w=decision_weight(k,values,decision)**2
        weights.append(w*(0.48 if k==previous and len(pool)>1 else 1))
    point=rank_seed(info.sim_id,period,'pastime')*sum(weights)
    for k,w in zip(pool,weights):
        point-=w
        if point<0:return k
    return pool[-1]

def decision_report(sim,now,out):
    traits,values,_,_,_,_,state=snapshot(sim,now)
    axes,needs,urgent=state
    out(display_name(sim.sim_info)+' | '+('Срочно — '+NEED_NAMES[urgent] if urgent else 'Нет критических потребностей'))
    out(' · '.join('{} {:.1f}'.format(name,axes[pair[0]]*10) for name,pair in zip(AXIS_NAMES,AXES)))
    out(' · '.join('{} {:+.0f}'.format(NEED_NAMES[k],v) for k,v in values.items()) or 'Нет данных о потребностях')
    keys='bladder eat sleep nap shower bath clean sit talk play chess exercise read'.split()
    ranked=sorted(((decision_weight(k,values,state),k) for k in keys),reverse=True)
    out('До проверки доступности и целей — '+' · '.join('{} ×{:.2f}'.format(k,w) for w,k in ranked[:6]))
    stamp,row=candidate_log.get(sim.sim_info.sim_id,(0,{}))
    if row and 0<=now-stamp<=60:
        top=sorted(row,key=lambda k:row[k][1],reverse=True)[:5]
        out('Оценки TS4 → мод ({} мин. назад) — '.format(now-stamp)+
            ' · '.join('{} {:.2f}→{:.2f}'.format(k,*row[k]) for k in top))
