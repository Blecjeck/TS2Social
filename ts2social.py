# Mapping and locally generated data are inserted at build time.
CURVES = None
TUNING = None
from functools import lru_cache
import services
import sims4.commands as commands
from autonomy.autonomy_modes import _MixerAutonomy, FullAutonomy
from interactions.base.interaction import Interaction

stats = dict(full=0, mixer=0, changes=0, memories=0, sentiments=0, pets=0, jobs=0, needs=0, goals=0, errors=0)
trace = dict(primaryCalls=0,mixerCalls=0,completed=0,empty=0,household=0,special=0,nonpositive=0,unknown=0,matched=0,profiles=0)
examples = {}
trace.update(ignored=0,grudges=0,jealousy=0,initiatives=0)
enabled = True
previewing = False
last_error = ''
history = {}
snapshots = {}
zone = None
PERSONALITY = {
    'nice': ('good','kind','compassionate','generous'),
    'mean': ('mean','evil','hotheaded'),
    'neat': ('neat','perfectionist'),
    'sloppy': ('slob','messy'),
    'active': ('active','highenergy','energetic'),
    'lazy': ('lazy','couchpotato'),
    'outgoing': ('outgoing','insider','sociallygifted'),
    'shy': ('loner','sociallyawkward','shy'),
    'playful': ('goofball','childish','playful'),
    'serious': ('genius','bookworm','ambitious')}
TRAITS = ('','nice','mean','active','lazy','','','playful','serious','outgoing','shy','neat','sloppy')
SLOTS = {5:'energy',7:'hunger',8:'hygiene',9:'bladder',14:'social',15:'fun'}
ESSENTIAL = {'eat':'hunger','bladder':'bladder','sleep':'energy','nap':'energy',
             'shower':'hygiene','bath':'hygiene','teeth':'hygiene','coffee':'energy'}
SOCIAL = set(CURVES) | {'apology','comfort','greet','gift','prank','jealous','invite'}
HOSTILE = {'fight','irritate','prank'}
FRIENDLY = {'hug','comfort','appreciate','talk','gift','entertain'}
# DECISION_CODE
# MEMORY_CODE
# LIFE_CODE
# PROGRESS_CODE
# FAMILY_CODE
# HOUSING_CODE
# CARE_CODE
# PARENTING_CODE
# EVENT_CODE
# RELATION_CODE
# SCHOOL_CODE
# UNIVERSITY_CODE
# DORMS_CODE
# CHEMISTRY_CODE
# NEIGHBORHOOD_CODE
# EMPLOYMENT_CODE
# ADOPTION_CODE
# ACCIDENT_CODE
# ESTATE_CODE
# ASSET_CODE
# PROPERTY_CODE
# RENTAL_CODE
# DETACHED_CODE
# UNITS_CODE
# LANDLORD_CODE
# REHOUSE_CODE
# SHARED_RENT_CODE
# HOMEBUY_CODE
# MORTGAGE_CODE
# MARKET_CODE
# OWNERS_CODE
# DIRECT_CODE
# PORTFOLIO_CODE
# BLOCK_SALES_CODE
# BLOCK_ESTATES_CODE
# SHARES_CODE
# SHARE_DEALS_CODE
# BUYOUT_CODE
# AUCTION_CODE
# RESALE_CODE
EXTRA_TRAITS={
    'nice':'familyoriented familysim loyal cheerful doglover catlover animalenthusiast generous lovebug',
    'mean':'grouch hateschildren snob highmaintenance selfabsorbed',
    'neat':'proper squeamish',
    'sloppy':'glutton slob messy',
    'active':'lovesoutdoors adventurous danceMachine gymrat overachiever',
    'lazy':'couchpotato laidback',
    'outgoing':'bro selfassured romantic insider gregarious partyanimal lovesocializing',
    'shy':'unflirty gloomy paranoid sociallyawkward loner',
    'playful':'creative musiclover geek erratic insane childish clumsy cringeworthy',
    'serious':'artlover foodie materialistic skeptical practiceMakesPerfect perfectionist macabre'}
TRAIT_MAP={word:k for k,words in PERSONALITY.items() for word in words}
for axis,words in EXTRA_TRAITS.items():
    for word in words.lower().split():TRAIT_MAP.setdefault(word,axis)
DIRECT={
    'jealous':{'jealous':1.17},'romantic':{'flirt':1.14,'kiss':1.10},
    'unflirty':{'flirt':0.78},'familyoriented':{'baby':1.2,'toddler':1.2},
    'loyal':{'apology':1.15,'comfort':1.1},'foodie':{'cook':1.16},
    'geek':{'game':1.16,'chess':1.1},'creative':{'paint':1.17,'write':1.17},
    'musiclover':{'piano':1.18,'violin':1.18,'guitar':1.18,'dance':1.12},
    'artlover':{'paint':1.18},'bookworm':{'read':1.18},'glutton':{'eat':1.08},
    'materialistic':{'gift':1.1},'catlover':{'petcare':1.2},'doglover':{'petcare':1.2},
    'outgoing':{'invite':1.15},'selfassured':{'greet':1.12},
    'clumsy':{'repair':0.94},'vegetarian':{'cook':1.08},
    'kleptomaniac':{'prank':1.06},'noncommittal':{'flirt':1.06},
    'cheerful':{'comfort':1.14},'lovesoutdoors':{'garden':1.16,'fish':1.16}}
def read_traits(info):
    tracker=getattr(info,'trait_tracker',None)
    equipped=getattr(tracker,'personality_traits',())
    if callable(equipped):equipped=equipped()
    raw=list(equipped or ())
    if not raw:
        raw=[t for t in info.get_traits() if not any(x in label(t) for x in
             ('hidden','ghost','reward','fear_','gender','species','preference','trait_role','trait_attraction_','trait_relexpectations_',
              'trait_notification_','trait_idle_','trait_cas_story_','trait_roommatenpc_'))]
    names=[]
    found=set()
    for t in raw:
        name=label(t)
        key=normalize(name.split('trait_')[-1])
        names.append(key)
        candidates=[key,normalize(name).replace('trait','')]
        candidates.extend(normalize(x) for x in name.split('_'))
        for word in candidates:
            if word in DIRECT:found.add(word)
            if word in TRAIT_MAP:
                found.add(TRAIT_MAP[word])
                break
    return names,found
ASPIRATIONS={
    'grilledcheese':('grilledcheese',),
    'family':('family','parent','domestic'),
    'romance':('romance','love','soulmate','alluring'),
    'knowledge':('knowledge','academic','renaissance','quicklearner'),
    'popularity':('popularity','friend','gregarious'),
    'fortune':('fortune','wealth','business','rich'),
    'pleasureseeker':('pleasure','party','fun','playful','goofball'),
    'growup':('child','growup')}
def aspiration_key(info,names):
    age=normalize(str(getattr(getattr(info,'age',None),'name','')))
    if age=='youngadult':age='adult'
    aspiration=getattr(info,'primary_aspiration',None)
    track=normalize(label(aspiration)) if aspiration else ''
    category=''
    for source in (track,' '.join(names)):
        category=next((name for name,keys in ASPIRATIONS.items()
                       if any(key in source for key in keys)), '')
        if category:break
    if not category and age=='child':category='growup'
    return category

def profile(info,names):
    age=age_name(info)
    if age=='youngadult':age='adult'
    category=aspiration_key(info,names)
    rows=TUNING['profiles']
    return rows.get('age_'+age,{}),rows.get('aspiration_'+category,{})

def eligible(score,action):
    if type(score) not in (int,float):
        trace['special']+=1
        examples['special']=type(score).__name__
        return None
    if score<=0:
        trace['nonpositive']+=1
        return None
    name=label(action)
    kind=action_kind(name)
    if kind=='idle':
        trace['ignored']+=1
        return None
    if not kind:
        trace['unknown']+=1
        examples['unmatched']=name[:72]
    else:trace['matched']+=1
    return kind

def changed(kind,mult):
    stats['changes']+=1
    examples['lastChange']='{} x{:.3f}'.format(kind,mult)
def error(e):
    global last_error
    stats['errors'] += 1
    last_error = type(e).__name__ + ':' + str(e)[:90]

@lru_cache(maxsize=4096)
def action_kind(name):
    key = normalize(name)
    if any(x in key for x in ('debug','cheatcommand','death','emergency','rabbithole','cancelinteraction','leavenow','gohome','situationexit','emotionidle','traitidle','autonomousidle','routefailure','standidle')):
        return 'idle'
    if any(x in key for x in ('baby','infant','toddler')) and any(x in key for x in
            ('givebath','giveabath','bathe','feed','cuddle','changediaper','puttobed','puttosleep','readtosleep')):
        return 'toddler' if 'toddler' in key else 'baby'
    # Do not override pack-directed situations, service actions or non-romantic kisses.
    if any(t in key for t in ('civicpolicyfreelove','battleroyale','interrogationtable','activecareer',
            'mixersocialmermaidmerfolkkiss','wanttomakeout','woohootransition','holidaytradition',
            'careerevent','situationgoal','roleinteraction','clubgathering','getawaymodifierrules',
            'relexpectations','humanoidrobot','roboticsstation','vampiredrink','werewolframpage',
            'horsecompetition','horsetraining','vetexam','petexam','magicduel')):return 'idle'
    if any(t in key for t in ('vampiricduel','simandvampireduel','vampireandsimduel','schoolfight',
                               'pretendtobeslapped','intimatekisstargetedlooping','romanticblanketlooping')):return 'idle'
    if 'airkisscheekintroduction' in key:return 'greet'
    if 'woohoo' in key and 'jokeabout' in key:return 'entertain'
    if 'woohoo' in key and 'criticize' in key:return 'irritate'
    if any(t in key for t in ('simtopet','socialspets','pettosim')) and ('kiss' in key or 'hug' in key):return 'petcare'
    if any(t in key for t in ('kissfamily','familykiss','kisscheek','kissoncheek','friendlykiss','kissfriendly')):return 'hug'
    if 'woohoo' in key and ('transition' in key or 'woohooask' in key):return 'idle'
    if 'askondate' in key or 'askoutondate' in key:return 'askdate'
    if 'tickle' in key:return 'tickle'
    if 'singkaraoke' in key or 'singduet' in key:return 'sing'
    if 'drinkjuice' in key:return 'drink'
    if 'romantic' in key and any(w in key for w in ('firstkiss','kiss','makeout')):return 'kiss'
    if ('romance' in key or 'romantic' in key) and any(w in key for w in ('flirt','complimentappearance','pickupline','confessattraction')):return 'flirt'
    if 'holdhands' in key or 'serenade' in key:return 'flirt'
    if 'social' in key and 'poke' in key:return 'fight'
    if any(tag in key for tag in ('keepsecret','confrontsecret','memoryerase','interrogationtable')):return None
    if 'social' in key and any(tag in key for tag in ('spreadmeanrumor','spreadrumors','sharesecret')):return 'talk'
    if 'social' in key or 'sim_' in name:
        for kind,words in (
          ('apology',('apolog','askforforgiveness','makespeace')),
          ('jealous',('accuseofcheating','confrontaboutcheating','jealousreaction')),
          ('comfort',('talkitout','cheerup','consolesim','encourage')),
          ('greet',('introduction','introduceself','greeting')),
          ('invite',('inviteover','invitetohangout','asktojoin','callover','inviteinside')),
          ('irritate',('insult','yellat','argue','mock','taunt','belittle','ridicule')),
          ('appreciate',('thank','compliment','admire','praise')),
          ('memory',('reminisce','shareamemory','sharememory','recallmemory')),
          ('entertain',('joke','funnystory','makefunnyface','tellfunny')),
          ('talk',('gossip','smalltalk','chat','discuss','gettoknow','deepconversation','askabout','brightenday','debate','tellstory','shareideas','complainabout','enthuseabout','supersocial'))):
            if any(w in key for w in words):return kind
        if 'jealoustrait' in key:return 'talk'
    if 'computer' in key and 'browse' in key:return 'game'
    if 'videoconsole' in key:return 'game'
    if 'getleftovers' in key or 'quickmeal' in key:return 'eat'
    if 'washhands' in key:return 'hygiene'
    if any(x in key for x in ('washdishes','washsingledish','clearplates','makebed','cleanupdishes')):return 'clean'
    if 'sit' in name.lower().split('_') and 'situp' not in key:return 'sit'
    if 'snooze' in key:return 'nap'
    if 'daydream' in key:return 'daydream'
    if 'stargaze' in key:return 'stargaze'
    if any(x in key for x in ('viewart','viewpainting','viewappreciate','viewviewlooping')):return 'art'
    if 'checkemail' in key:return 'mailcheck'
    if 'writeindiary' in key or 'writeinjournal' in key:return 'write'
    if 'playsoccer' in key or 'iceskate' in key:return 'exercise'
    if 'studyforexam' in key or 'universitystudy' in key:return 'study'
    if 'cuddle' in key and not any(x in key for x in ('baby','infant','toddler','pet','dog','cat')):return 'hug'
    if 'takebath' in key:return 'bath'
    if 'eat' in name.lower().split('_') and 'feed' not in key: return 'eat'
    if 'nap' in name.lower().split('_'): return 'nap'
    kind=classify(name)
    if not kind and 'mixersocial' in key:
        if '_friendly_' in name:return 'talk'
        if '_funny_' in name:return 'entertain'
    return kind

def label(obj):
    return getattr(obj,'__name__',type(obj).__name__).lower()

def clock():
    global zone,story_lookup_time
    current = services.current_zone()
    if current is not zone:
        history.clear()
        snapshots.clear()
        candidate_log.clear()
        chem_cache.clear()
        story_catalog.clear()
        adoption_catalog.clear()
        story_lookup_time=None
        story_blocks.clear()
        zone = current
        bind_memory(int(services.time_service().sim_now.absolute_minutes()))
        guard_effect(bind_accident)
        if getattr(current,'is_zone_running',False):
            try:schedule()
            except Exception as exc:error(exc)
    return int(services.time_service().sim_now.absolute_minutes())

def snapshot(sim,now):
    info=sim.sim_info
    sid=info.sim_id
    hit=snapshots.get(sid)
    if hit and hit[0]==now: return hit[1]
    names,traits=read_traits(info)
    component=getattr(sim,'autonomy_component',None)
    roles=getattr(component,'active_roles',())
    if callable(roles): roles=roles()
    jobs=' '.join(label(r) for r in roles or ())
    buffs=[label(b) for b in getattr(sim,'buff_component',()) or ()]
    jobs+=' '+' '.join(n for n in buffs if 'role' in n)
    jealous=any(any(tag in b for tag in ('jealousy_caughtcheating','jealousy_cheatingdiscovered','jealousy_flirtyspouse','jealousy_trueenemy')) for b in buffs)
    values=read_motives(info,buffs)
    state=(traits,values,jobs,jealous,{},profile(info,names),decision_state(info,traits,values))
    if len(snapshots)>512:snapshots.clear()
    snapshots[sid]=(now,state)
    return state

def remember(interaction):
    sim=interaction.sim
    if sim is None:return
    name=label(interaction.affordance)
    k=action_kind(name)
    if k=='idle':return
    target=getattr(interaction.target,'sim_info',None)
    if not sim.sim_info.is_npc and not getattr(target,'is_npc',False):return
    now=clock()
    sid=sim.sim_info.sim_id
    snapshots.pop(sid,None)
    if target:snapshots.pop(target.sim_id,None)
    result=getattr(interaction,'global_outcome_result',None)
    outcome=str(getattr(result,'name','')).lower()
    if 'cancel' in outcome or 'cancel' in name:return
    rejected=any(t in name or t in outcome for t in ('reject','decline'))
    if not rejected and (result is False or 'fail' in outcome or 'failed' in name):return
    if rejected:
        if 'reject' not in name and 'decline' not in name:name+='_rejected'
    else:
        guard_effect(uni_done,sim.sim_info,name,now)
        guard_effect(school_done,sim.sim_info,name,now)
        guard_effect(parenting_done,sim.sim_info,interaction.target,name,now)
        guard_effect(observe_interaction,sim.sim_info,target,name,now,interaction)
        if target and target is not sim.sim_info:
            guard_effect(witness_romance,sim.sim_info,target,k,name,now)
    guard_effect(social_result,sim.sim_info,target,k,name,now)
    try:lived_event(sim.sim_info,target,k,name,now)
    except Exception as exc:error(exc)
    if not k or any(tag in name for tag in ('reject','decline','failed','cancel')):return
    record_pair(sim.sim_info,target,k,now)
    if not sim.sim_info.is_npc:return
    if len(history)>512:history.clear()
    events=history.setdefault(sid,[])
    events.append((now,k,getattr(target,'sim_id',None)))
    del events[:-12]
    stats['memories']+=1

def factor(sim,k,target,now,name=''):
    info=sim.sim_info
    human=info.is_human
    if not human and not info.is_pet:return 1
    traits,values,jobs,jealous,bonds,profiles,decision=snapshot(sim,now)
    for job,tasks in TUNING['roles'].items():
        if k in tasks and job in jobs:
            stats['jobs']+=1
            return tasks[k]
    if k=='fire':return 1
    if not human:
        strength=TUNING['animal'].get(k)
        if strength is None:return 1
        stats['pets']+=1
        return 1+strength/400
    weight=decision_weight(k,values,decision)
    weight*=routine_multiplier(info.sim_id,k,now,decision[0])
    if any(need in values for need in OFFERS.get(k,())):stats['needs']+=1
    for trait in traits:weight*=DIRECT.get(trait,{}).get(k,1.0)
    if k in ESSENTIAL:
        if k in ('nap','bath'):weight*=personal_factor(info,k,now,100)
        return bound_decision(k,weight,values,decision)
    age_bias,goal_bias=(row.get(k,0) for row in profiles)
    if age_bias or goal_bias:
        trace['profiles']+=1
        weight*=1+0.10*age_bias+0.15*goal_bias
    other=getattr(target,'sim_info',None)
    partner=getattr(other,'sim_id',None)
    if k in ('baby','toddler','petcare','comfort','hug','play') and guardian_care(info,other):weight*=1.3
    if k in SOCIAL and other and other.is_human and partner!=info.sim_id:
        if partner not in bonds:
            tracker=info.relationship_tracker
            short,long=scales(info,partner,now)
            value=0.65*short+0.35*long
            bits=sentiment(info,partner)
            bonds[partner]=(100+max(-100,min(100,round(value))),bits,round(short),round(long))
        idx,bits,short,long=bonds[partner]
        weight*=social_factor(info,partner,now,k,traits,values,bits,idx)
        if k in FRIENDLY and visiting_pair(info.sim_id,partner,now):weight*=1.35
        if k in CURVES:weight*=range_factor(k,short,long)
        if k in ('talk','greet','invite','comfort','apology'):
            weight*=1+0.001*long+0.0015*short
        if bits:
            stats['sentiments']+=1
            if any(x in bits for x in ('furiousat','bitterat','hurtby')):
                if k in FRIENDLY or k in ('kiss','flirt'):weight*=0.78
                if k=='apology':weight*=1.15
            elif any(x in bits for x in ('closeto','adoringto')) and k in FRIENDLY:
                weight*=1.12
    if jealous and (k=='jealous' or (k in SOCIAL and partner in bonds and betrayed(bonds[partner][1]))):
        scale=TUNING['jealousy_scale']*(1.2 if 'jealous' in traits else 1)
        if k in ('jealous','irritate'):weight*=1+scale*0.4
        if k in ('kiss','flirt'):weight*=1-scale*0.45
    prefs=TUNING['traits'].get(k,{})
    affinity=sum(v for t,v in prefs.items() if t in traits)/max(1,sum(prefs.values()))
    weight*=1+0.18*affinity
    recent=history.get(info.sim_id,())
    if recent:
        stamp,last,person=recent[-1]
        edges=TUNING['next_actions'].get(last,{})
        if 0<=now-stamp<180 and k in edges and (not person or person==partner):
            weight*=1+0.22*edges[k]/max(edges.values())
        for stamp,prev,person in reversed(recent):
            if not 0<=now-stamp<360:continue
            if person!=partner:continue
            if prev==k and now-stamp<45:
                weight*=0.78
                break
            if partner and prev in HOSTILE and k in FRIENDLY:
                weight*=0.82
                break
            if partner and prev in FRIENDLY and k in FRIENDLY:
                weight*=1.09
                break
    weight*=personal_factor(info,k,now,bonds.get(partner,(100,''))[0],partner)
    if other and partner!=info.sim_id:
        modifier=romance_weight(info,other,now,romance_category(name,k))
        weight*=modifier
        if modifier<=0.5:weight=min(weight,0.5)
    return bound_decision(k,weight,values,decision)

def autonomous_score(sim,action,score,target,now):
    k=eligible(score,action)
    if type(score) not in (int,float) or score<=0:return None,1
    name=label(action)
    if not k and action_kind(name)=='idle':return None,1
    bonus=1
    if target is not None and parenting_enabled and duty_kind(name):
        try:bonus=duty_weight(sim,target,name,now)
        except Exception as exc:error(exc)
    if school_enabled and sim.sim_info.is_human and age_name(sim.sim_info) in ('child','teen'):
        try:
            school_bonus=school_weight(sim,target,name,k,now)
            if not k and school_bonus!=1:return 'school',school_bonus
            bonus*=school_bonus
        except Exception as exc:error(exc)
    if uni_enabled and sim.sim_info.is_human and (k in ('talk','greet','study','homework') or uni_kind(name)):
        try:
            if uni_ready() and age_name(sim.sim_info) in ADULTS:
                adjustment=uni_bonus(sim,target,name,k,now)
                if not k and adjustment!=1:return 'university',adjustment
                bonus*=adjustment
        except Exception as exc:error(exc)
    if not k:return ('parenting' if bonus!=1 else None),bonus
    return k,factor(sim,k,target,now,name)*bonus

def install():
    mix=_MixerAutonomy._create_and_score_mixers
    full=FullAutonomy._calculate_interaction_score
    complete=Interaction._trigger_interaction_complete_test_event
    if getattr(mix,'ts2_social',False):return
    def mixers(self,*args,**kwargs):
        scores=mix(self,*args,**kwargs)
        trace['mixerCalls']+=1
        if not scores:trace['empty']+=1
        if enabled and scores:
            try:
                sim=self._sim
                if not sim.sim_info.is_npc:
                    trace['household']+=1
                    return scores
                stats['mixer']+=1
                now=clock()
                for action,(score,aop) in scores.items():
                    k,mult=autonomous_score(sim,action,score,aop.target,now)
                    if k:
                        record_candidate(sim,k,score,mult,now)
                        if mult!=1:
                            scores[action]=(score*mult,aop)
                            changed(k,mult)
            except Exception as e:error(e)
        return scores
    def primary(self,interaction,*args,**kwargs):
        result=full(self,interaction,*args,**kwargs)
        trace['primaryCalls']+=1
        if enabled:
            try:
                score,part=result
                sim=self._sim
                if not sim.sim_info.is_npc:
                    trace['household']+=1
                    return result
                stats['full']+=1
                now=clock()
                k,mult=autonomous_score(sim,interaction.affordance,score,interaction.target,now)
                if k:
                    record_candidate(sim,k,score,mult,now)
                    if mult!=1:
                        changed(k,mult)
                        return score*mult,part
            except Exception as e:error(e)
        return result
    def finished(self,*args,**kwargs):
        result=complete(self,*args,**kwargs)
        trace['completed']+=1
        if enabled:
            try:remember(self)
            except Exception as e:error(e)
        return result
    mixers.ts2_social=True
    _MixerAutonomy._create_and_score_mixers=mixers
    FullAutonomy._calculate_interaction_score=primary
    Interaction._trigger_interaction_complete_test_event=finished

    @commands.Command('ts2social.status',command_type=commands.CommandType.Live)
    def status(_connection=None):
        out=commands.CheatOutput(_connection)
        out('TS2 Social 0.58 '+('ON' if enabled else 'OFF'))
        report_family(out,False)
        report_changes(out)
        out('Lives={} | scheduled={} | '.format(len(book.lives),alarm_handle is not None)+' '.join('{}={}'.format(k,v) for k,v in LIFE_STATS.items()))
        out('Journal={} pairs={} loaded={} saves={}'.format(book.status,len(book.rows),book.loaded,book.writes))
        try:
            population=list(services.sim_info_manager().instanced_sims_gen())
            npcs=sum(1 for s in population if s.sim_info.is_npc)
            out('NPCs={} | active household here={} | hooks={}/3'.format(npcs,len(population)-npcs,
                sum((FullAutonomy._calculate_interaction_score is primary,
                     _MixerAutonomy._create_and_score_mixers is mixers,
                     Interaction._trigger_interaction_complete_test_event is finished))))
        except Exception as e:out('Population unavailable: '+str(e)[:80])
        out(' '.join('{}={}'.format(k,v) for k,v in stats.items()))
        out(' '.join('{}={}'.format(k,v) for k,v in trace.items()))
        if examples:out(' | '.join('{}={}'.format(k,v) for k,v in examples.items()))
        if last_error:out(last_error)

    @commands.Command('ts2social.tree',command_type=commands.CommandType.Live)
    def show_tree(suffix:str='',_connection=None):
        out=commands.CheatOutput(_connection)
        if not enabled:return out('TS2 Social OFF')
        now=clock()
        for sim in services.sim_info_manager().instanced_sims_gen():
            if eligible_life(sim.sim_info) and str(sim.sim_info.sim_id).endswith(suffix):
                return report_tree(out,sim.sim_info,now)
        out('Нет подходящего NPC на участке')

    @commands.Command('ts2social.life',command_type=commands.CommandType.Live)
    def show_life(_connection=None):
        out=commands.CheatOutput(_connection)
        if not enabled:
            out('TS2 Social is off')
            return
        try:
            now=clock()
            sims=[s.sim_info for s in services.sim_info_manager().instanced_sims_gen() if eligible_life(s.sim_info)]
            if not sims:out('No eligible NPC here.')
            for info in sims[:3]:
                s=personal(info,now)
                check_life(info,s,now)
                describe_life(out,info,s)
        except Exception as exc:out(str(exc)[:100])

    @commands.Command('ts2social.away',command_type=commands.CommandType.Live)
    def show_away(_connection=None):
        out=commands.CheatOutput(_connection)
        out('Scheduled={} | '.format(alarm_handle is not None)+' '.join('{}={}'.format(k,v) for k,v in LIFE_STATS.items()))
        recent=sorted(((s['period'],key,s) for key,s in book.lives.items() if s['activity']),reverse=True)
        for period,key,s in recent[:6]:
            info=services.sim_info_manager().get(int(key))
            out('{} | {} | {} | contact={}'.format(display_name(info) if info else '..'+key[-4:],
                localized_term(s['goal']),localized_term(s['activity']),s['met']%10000 or '-'))
        if last_error:out(last_error)

    @commands.Command('ts2social.progress',command_type=commands.CommandType.Live)
    def progress(_connection=None):
        report_changes(commands.CheatOutput(_connection))

    @commands.Command('ts2social.support',command_type=commands.CommandType.Live)
    def show_support(_connection=None):
        report_support(commands.CheatOutput(_connection))

    @commands.Command('ts2social.housing',command_type=commands.CommandType.Live)
    def show_housing(_connection=None):
        report_homes(commands.CheatOutput(_connection))

    @commands.Command('ts2social.family',command_type=commands.CommandType.Live)
    def show_family(_connection=None):
        report_family(commands.CheatOutput(_connection),True)

    @commands.Command('ts2social.familytoggle',command_type=commands.CommandType.Live)
    def family_switch(_connection=None):
        global family_enabled
        family_enabled=not family_enabled
        report_family(commands.CheatOutput(_connection),False)

    @commands.Command('ts2social.goal',command_type=commands.CommandType.Live)
    def set_goal(suffix:str='',goal:str='',_connection=None):
        out=commands.CheatOutput(_connection)
        if not enabled or not suffix.isdigit() or goal.lower() not in TARGETS:
            out('ts2social.goal <last 4 digits> <goal> | '+' '.join(sorted(TARGETS)))
            return
        try:
            matches=[s.sim_info for s in services.sim_info_manager().instanced_sims_gen()
                     if eligible_life(s.sim_info) and s.sim_info.sim_id%10000==int(suffix)]
            if len(matches)!=1:
                out('Select one unique visible NPC from ts2social.life')
                return
            info=matches[0]
            now=clock()
            state=personal(info,now)
            key=goal.lower()
            if state['done'] or (key in ('partners','anniversary','romance','firstdates','dreamdates') and age_name(info) not in ADULTS):
                out('Goal completed or unavailable for this age')
                return
            state.update(goal=key,checked=-360,progress=0,target=TARGETS[key])
            check_life(info,state,now)
            describe_life(out,info,state)
        except Exception as exc:out(str(exc)[:100])

    @commands.Command('ts2social.effects',command_type=commands.CommandType.Live)
    def effects(_connection=None):
        global changes_enabled
        changes_enabled=not changes_enabled
        report_changes(commands.CheatOutput(_connection))

    @commands.Command('ts2social.inheritance',command_type=commands.CommandType.Live)
    def show_estates(_connection=None):
        report_estates(commands.CheatOutput(_connection),False)

    @commands.Command('ts2social.resale',command_type=commands.CommandType.Live)
    def show_resale(mode:str='',_connection=None):
        report_resale(commands.CheatOutput(_connection),mode.lower())

    @commands.Command('ts2social.auctions',command_type=commands.CommandType.Live)
    def show_auctions(mode:str='',_connection=None):
        report_auctions(commands.CheatOutput(_connection),mode.lower())

    @commands.Command('ts2social.shares',command_type=commands.CommandType.Live)
    def show_shares(mode:str='',_connection=None):
        report_shares(commands.CheatOutput(_connection),mode.lower())

    @commands.Command('ts2social.portfolio',command_type=commands.CommandType.Live)
    def show_portfolio(mode:str='',_connection=None):
        report_portfolio(commands.CheatOutput(_connection),mode.lower())

    @commands.Command('ts2social.mortgage',command_type=commands.CommandType.Live)
    def show_mortgage(mode:str='',_connection=None):
        report_mortgage(commands.CheatOutput(_connection),mode.lower())

    @commands.Command('ts2social.homebuy',command_type=commands.CommandType.Live)
    def show_homebuy(mode:str='',_connection=None):
        report_homebuy(commands.CheatOutput(_connection),mode.lower())

    @commands.Command('ts2social.dorms',command_type=commands.CommandType.Live)
    def show_dorms(mode:str='',_connection=None):
        report_dorms(commands.CheatOutput(_connection),mode.lower())

    @commands.Command('ts2social.university',command_type=commands.CommandType.Live)
    def show_university(mode:str='',_connection=None):
        report_university(commands.CheatOutput(_connection),mode.lower())

    @commands.Command('ts2social.school',command_type=commands.CommandType.Live)
    def show_school(mode:str='',_connection=None):
        report_school(commands.CheatOutput(_connection),mode.lower())

    @commands.Command('ts2social.parenting',command_type=commands.CommandType.Live)
    def show_parenting(mode:str='',_connection=None):
        report_parenting(commands.CheatOutput(_connection),mode.lower())

    @commands.Command('ts2social.shared',command_type=commands.CommandType.Live)
    def show_shared(mode:str='',_connection=None):
        report_shared(commands.CheatOutput(_connection),mode.lower())

    @commands.Command('ts2social.landlord',command_type=commands.CommandType.Live)
    def show_landlord(mode:str='',_connection=None):
        report_landlords(commands.CheatOutput(_connection),mode.lower())

    @commands.Command('ts2social.units',command_type=commands.CommandType.Live)
    def show_units(_connection=None):
        report_units(commands.CheatOutput(_connection))

    @commands.Command('ts2social.rentals',command_type=commands.CommandType.Live)
    def show_rentals(mode:str='',_connection=None):
        report_rentals(commands.CheatOutput(_connection),mode.lower())

    @commands.Command('ts2social.properties',command_type=commands.CommandType.Live)
    def show_properties(_connection=None):
        report_properties(commands.CheatOutput(_connection))

    @commands.Command('ts2social.assets',command_type=commands.CommandType.Live)
    def show_assets(_connection=None):
        report_estates(commands.CheatOutput(_connection),'assets')

    @commands.Command('ts2social.guardians',command_type=commands.CommandType.Live)
    def show_guardians(_connection=None):
        report_estates(commands.CheatOutput(_connection),True)

    @commands.Command('ts2social.accidents',command_type=commands.CommandType.Live)
    def show_accidents(_connection=None):
        report_accidents(commands.CheatOutput(_connection))

    @commands.Command('ts2social.accidenttoggle',command_type=commands.CommandType.Live)
    def toggle_accidents(_connection=None):
        now=clock()
        book.family['accidentOff']=not book.family.get('accidentOff',False)
        book.family['stamp']=now
        report_accidents(commands.CheatOutput(_connection))

    @commands.Command('ts2social.adoptions',command_type=commands.CommandType.Live)
    def show_adoptions(suffix:str='',_connection=None):
        report_adoptions(commands.CheatOutput(_connection),suffix)

    @commands.Command('ts2social.careers',command_type=commands.CommandType.Live)
    def show_careers(suffix:str='',_connection=None):
        report_careers(commands.CheatOutput(_connection),suffix)

    @commands.Command('ts2social.stories',command_type=commands.CommandType.Live)
    def show_stories(suffix:str='',_connection=None):
        report_stories(commands.CheatOutput(_connection),suffix)

    @commands.Command('ts2social.chemistry',command_type=commands.CommandType.Live)
    def show_chemistry(first:str='',second:str='',_connection=None):
        report_chemistry(commands.CheatOutput(_connection),first,second)

    @commands.Command('ts2social.triangles',command_type=commands.CommandType.Live)
    def show_triangles(_connection=None):
        report_triangles(commands.CheatOutput(_connection))

    @commands.Command('ts2social.relations',command_type=commands.CommandType.Live)
    def show_relations(suffix:str='',_connection=None):
        report_social(commands.CheatOutput(_connection),suffix,False)

    @commands.Command('ts2social.album',command_type=commands.CommandType.Live)
    def show_album(suffix:str='',_connection=None):
        report_social(commands.CheatOutput(_connection),suffix,True)

    @commands.Command('ts2social.memory',command_type=commands.CommandType.Live)
    def journal(_connection=None):
        out=commands.CheatOutput(_connection)
        try:
            now=clock()
            rows=book.rows
            out('Journal={} | records={} | pairs={} | loaded={} | saves={}'.format(
                book.status,sum(map(len,rows.values())),len(rows),book.loaded,book.writes))
            recent=sorted(rows,key=lambda pair:rows[pair][-1][0],reverse=True)
            for a,b in recent[:5]:
                anger,warmth,jealousy,last=book.feelings(a,b,now)
                out('..{} -> ..{} | {} | grudge={:.0%} warmth={:.0%} jealousy={:.0%}'.format(
                    a%10000,b%10000,rows[a,b][-1][1],anger,warmth,jealousy))
            if last_error:out(last_error)
        except Exception as e:out('Journal: '+str(e)[:100])

    @commands.Command('ts2social.toggle',command_type=commands.CommandType.Live)
    def toggle(_connection=None):
        global enabled
        enabled=not enabled
        history.clear()
        snapshots.clear()
        candidate_log.clear()
        chem_cache.clear()
        status(_connection)

    @commands.Command('ts2social.decisions',command_type=commands.CommandType.Live)
    def decisions(suffix:str='',_connection=None):
        out=commands.CheatOutput(_connection)
        now=clock()
        sims=[s for s in services.sim_info_manager().instanced_sims_gen()
              if s.sim_info.is_npc and s.sim_info.is_human and str(s.sim_info.sim_id).endswith(suffix)]
        if not sims:out('Нет подходящего NPC на участке')
        for sim in sims[:2]:decision_report(sim,now,out)

    @commands.Command('ts2social.probe',command_type=commands.CommandType.Live)
    def probe(_connection=None):
        global previewing
        out=commands.CheatOutput(_connection)
        old_stats,old_trace=stats.copy(),trace.copy()
        previewing=True
        try:
            sims=list(services.sim_info_manager().instanced_sims_gen())
            sim=next((s for s in sims if s.sim_info.is_npc and s.sim_info.is_human),None)
            if sim is None:
                out('No human NPCs here. Visit a busy lot.')
                return
            other=next((s for s in sims if s is not sim and s.sim_info.is_human),None)
            now=clock()
            traits,values,jobs,jealous,bonds,rows,decision=snapshot(sim,now)
            names,axes=read_traits(sim.sim_info)
            out('Traits: {} -> {}'.format(', '.join(names[:8]) or 'none',', '.join(sorted(axes)) or 'unmapped'))
            out('Preview only | traits={} motives={} ageProfile={} aspirationProfile={}'.format(
                len(traits),len(values),bool(rows[0]),bool(rows[1])))
            tests=['eat','sleep','shower','clean','play','chess']
            if other is not None:tests+=['talk','entertain']
            for k in tests:
                try:
                    weight=factor(sim,k,other if k in SOCIAL else None,now)
                    out('{} x{:.3f}'.format(k,weight))
                except Exception as e:out('{}: {} {}'.format(k,type(e).__name__,str(e)[:72]))
        except Exception as e:out('Preview failed: {} {}'.format(type(e).__name__,str(e)[:72]))
        finally:
            previewing=False
            stats.update(old_stats)
            trace.update(old_trace)
install()
try:install_background()
except Exception as exc:error(exc)
try:install_events()
except Exception as exc:error(exc)


try:install_accident_guard()
except Exception as exc:error(exc)

try:install_rehousing()
except Exception as exc:error(exc)

try:install_estates()
except Exception as exc:error(exc)

try:install_shared_rent()
except Exception as exc:error(exc)

try:install_share_rent()
except Exception as exc:error(exc)

try:
    from sims.bills import Bills
    install_detached_bills(Bills)
except Exception as exc:error(exc)
