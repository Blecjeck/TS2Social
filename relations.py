# Two directional relationship scales and a bounded, per-observer memory album.
REL=TUNING['relations']
STORY_NAMES=dict(weddings='свадьба',divorces='развод',romance='симпатия',steady='начало отношений',
    dates='свидание',breakups='расставание',pregnancies='беременность',births='рождение ребёнка',
    firstkiss='первый поцелуй',fight='драка',irritate='оскорбление',apology='извинение',
    betrayal='измена',promotion='повышение',lostjob='увольнение',skillmax='освоение навыка',
    familydeath='семейная утрата',petdeath='смерть питомца',firefear='пожар',engaged='помолвка',
    friend='дружба',bestfriend='лучшая дружба',lostfriend='утрата дружбы',enemy='вражда',
    greet='знакомство',kiss='поцелуй',gift='подарок',comfort='поддержка',rejected='отказ',
    dreamdate='идеальное свидание',bad_date='неудачное свидание',visit='встреча с ребёнком',
    growing='взросление',job='новая работа',graduation='выпуск',party='вечеринка')
MAJOR=set('weddings divorces births pregnancies familydeath petdeath firstkiss skillmax lostjob promotion engaged growing'.split())
NEGATIVE=set('betrayal fight irritate'.split())
POSITIVE=set('gift comfort apology promotion skillmax'.split())
NO_SHARE=set('greet rejected visit familydeath petdeath pregnancies growing'.split())
EXTRA_RESULTS={'greet':(2,2,1,1),'gift':(4,7,1,2),'comfort':(3,7,1,2),
    'invite':(3,3,0,0),'memory':(3,4,1,1),'prank':(1,-4,0,-1),'betrayal':(-28,-28,-9,-9),
    'awaycontact':(2,2,0,0),'weddings':(8,8,4,4),'dates':(4,4,1,1),
    'divorces':(-15,-15,-6,-6),'breakups':(-10,-10,-3,-3),'births':(5,5,2,2),
    'steady':(5,5,2,2),'visit':(3,4,1,2)}
SUBTYPES={'kiss':('firstkiss','familykiss','peck'),'hug':('romantichug','squeeze'),
          'flirt':('holdhands','serenade','charm'),'fight':('shove','poke'),
          'irritate':('annoy','nag'),'talk':('complain','secret')}

def social_book(sid):
    return book.social.setdefault(str(sid),dict(pairs={},album=[],shared=[]))

def load_social(data,now):
    result={}
    if not isinstance(data,dict):return result
    for sid,row in data.items():
        if not sid.isdigit() or not isinstance(row,dict):continue
        pairs={key:v for key,v in row.get('pairs',{}).items() if key.isdigit() and len(v)==5
               and isinstance(v[4],str) and all(type(x) in (int,float) for x in v[:4])
               and 0<=v[0]<=now and all(-100<=x<=100 for x in v[1:4])}
        album=[x for x in row.get('album',[]) if len(x)==9 and x[1] in STORY_NAMES
               and all(type(i)==int for i in x[:1]+x[2:]) and 0<=x[0]<=x[8]<=now and 0<=x[6]<=3]
        shared=[x for x in row.get('shared',[]) if len(x)==5 and 0<=x[0]<=now]
        result[sid]=dict(pairs=pairs,album=album[-96:],shared=shared[-24:])
    return result

def import_history(journal,now):
    # Old directed logs identify the victim of betrayal and insults, but
    # do not reliably identify the aggressor in a fight. Never infer one.
    entries=[]
    for (owner,peer),events in journal.rows.items():
        for stamp,k,power in events:
            if k in ('betrayal','irritate','apology'):
                entries.append((stamp,k,peer,owner,owner,power))
    for stamp,k,a,b in journal.family.get('news',()):
        k={'externalWeddings':'weddings','externalDivorces':'divorces'}.get(k,k)
        if k not in STORY_NAMES or stamp>now:continue
        for owner in (a,b):entries.append((stamp,k,a,b,owner,100 if k in MAJOR else 50))
    for stamp,k,a,b,owner,power in sorted(entries):
        state=journal.social.setdefault(str(owner),dict(pairs={},album=[],shared=[]))
        keep_story(state['album'],[stamp,k,a,b,owner,owner,0,power,stamp])

def clip_rel(x):
    return max(-100,min(100,x))

def native_rel(info,peer):
    tracker=getattr(info,'relationship_tracker',None)
    if tracker is None:return 0
    return clip_rel(tracker.get_relationship_score(peer) or 0)

def scales(info,peer,now,base=None):
    native=native_rel(info,peer) if base is None else clip_rel(base)
    row=book.social.get(str(info.sim_id),{}).get('pairs',{}).get(str(peer))
    if not row or now<row[0]:return native,native
    stamp,short,long,anchor,_=row
    days=(now-stamp)/1440
    # A fraction of repeated impressions endures. Both scales remain responsive
    # to native friendship changes. Reads never advance or mutate the record.
    shift=(short-long)*(1-0.64**days)
    change=native-anchor
    return clip_rel(short-0.82*shift+change),clip_rel(long+0.18*shift+0.65*change)

def bond_score(info,peer,now):
    short,long=scales(info,peer,now)
    return round(0.35*short+0.65*long)

@lru_cache(maxsize=4096)
def range_factor(kind,short,long):
    rows=REL['bins'][kind]
    return 0.65+0.70*sum(n for a,b,c,d,n in rows if a<=short<=b and c<=long<=d)/sum(row[4] for row in rows)

def alter_relation(info,peer,now,kind,ds,dl):
    if not getattr(info,'is_npc',False) or info.sim_id==peer:return False
    pairs=social_book(info.sim_id)['pairs']
    key=str(peer)
    old=pairs.get(key)
    if old and old[4]==kind and now-old[0]<5:return False
    base=native_rel(info,peer)
    short,long=scales(info,peer,now,base)
    # Avoid applying the same native delta twice.
    if old and (base-old[3])*ds>0:
        ds-=min(abs(base-old[3]),abs(ds))*(1 if ds>0 else -1)
    if len(pairs)>=256 and key not in pairs:
        del pairs[min(pairs,key=lambda p:pairs[p][0])]
    pairs[key]=[now,round(clip_rel(short+ds),3),round(clip_rel(long+dl),3),base,kind]
    snapshots.pop(info.sim_id,None)
    return True

def remember_story(sid,kind,subject,other,now):
    if kind not in STORY_NAMES:return
    album=social_book(sid)['album']
    if any(x[1:4]==[kind,subject,other] and not x[6] and now-x[0]<120 for x in album[-12:]):return
    strength=RULES['strengths'][0 if kind in MAJOR or kind in NEGATIVE else 1 if kind in POSITIVE else 2]
    keep_story(album,[now,kind,subject,other,sid,sid,0,strength,now])

def keep_story(album,story):
    album.append(story)
    if len(album)>96:
        # Prefer eyewitness milestones over routine contacts and hearsay.
        index=min(range(len(album)),key=lambda i:(not album[i][6],album[i][1] in MAJOR,album[i][8]))
        del album[index]

def story_pair(a,b,kind,now):
    for person in (a,b):
        if person.is_npc:remember_story(person.sim_id,kind,a.sim_id,b.sim_id,now)

def pair_result(a,b,kind,now,rejected=False):
    if not a or not b or not a.is_human or not b.is_human or a.sim_id==b.sim_id:return
    row=REL['reject' if rejected else 'accept'].get(kind)
    if row is None:row=(-4,-1,0,0) if rejected else EXTRA_RESULTS.get(kind)
    if row is None:return
    tag=('reject-' if rejected else '')+kind
    alter_relation(a,b.sim_id,now,tag,row[0],row[2])
    alter_relation(b,a.sim_id,now,tag,row[1],row[3])
    event='rejected' if rejected else {'annoy':'irritate','nag':'irritate','poke':'fight','shove':'fight'}.get(kind,kind)
    story_pair(a,b,event,now)

def family_story(k,a,b,now):
    k={'externalWeddings':'weddings','externalDivorces':'divorces'}.get(k,k)
    if k in EXTRA_RESULTS:pair_result(a,b,k,now)
    else:story_pair(a,b,k,now)

def relay_story(speaker,listener,now,explicit=False,mean=False,topic=''):
    if not (eligible_life(speaker) and eligible_life(listener)) or speaker.sim_id==listener.sim_id:return
    sid,lid=speaker.sim_id,listener.sim_id
    source=book.social.get(str(sid))
    if not source or any(x[1]==lid and now-x[0]<RULES['cooldown'] for x in source['shared']):return
    trust=bond_score(listener,sid,now)
    if trust<0:return
    if not explicit:
        if not story_allow('friends',speaker,listener):return
        traits=read_traits(speaker)[1]
        chance=REL['decisions']['gossip']+12*('outgoing' in traits)+18*('mean' in traits)-15*('shy' in traits)
        if rank_seed(sid+17*lid,now//360,'rumour')*100>=chance:return
    dest=social_book(lid)
    known={(x[0],x[1],x[2],x[3]) for x in dest['album']}
    best=None
    for x in reversed(source['album']):
        stamp,k,who,other,origin,via,hops,power,learned=x
        if k in NO_SHARE or lid in (who,other,origin,via) or hops>=3:continue
        if not power or not 0<=now-stamp<14*DAY or (hops and now-learned<RULES['cooldown']):continue
        if (stamp,k,who,other) in known or (mean and k not in NEGATIVE):continue
        if k in NEGATIVE and who==sid:continue
        weight=power*(1-(now-stamp)/(14*DAY))*(1.4 if k in NEGATIVE else 1)
        if topic=='date' and k in ('romance','dates','firstkiss','dreamdate','bad_date','steady'):weight*=3
        if topic=='work' and k in ('job','promotion','lostjob','skillmax'):weight*=3
        if best is None or weight>best[0]:best=(weight,x)
    if not best:return
    stamp,k,who,other,origin,via,hops,power,learned=best[1]
    if not explicit and who!=sid and (k in NEGATIVE or k in POSITIVE):
        subject=services.sim_info_manager().get(who)
        if not subject or not story_allow('friends',subject):return
    strength=round(power*0.65)
    if strength<RULES['strengths'][2]/4:return
    defended=False
    if k in NEGATIVE:
        loyalty=bond_score(listener,who,now)
        nice='nice' in read_traits(listener)[1]
        defended=loyalty>=50 and (loyalty>trust or nice or
            rank_seed(lid,now//DAY,'defend')*100<REL['decisions']['defend'])
    if defended:
        strength=0
        alter_relation(listener,sid,now,'defend',-2,0)
    elif who!=sid and (k in NEGATIVE or k in POSITIVE):
        impact=max(1,round(strength*(0.03+max(0,trust)/4000)))
        alter_relation(listener,who,now,'rumour',-impact if k in NEGATIVE else impact,0)
    keep_story(dest['album'],[stamp,k,who,other,origin,sid,hops+1,strength,now])
    source['shared'].append([now,lid,k,who,defended])
    del source['shared'][:-24]
    return 'defended' if defended else 'shared'

def social_result(a,b,k,name,now):
    if not b or not a.is_human or not b.is_human:return
    key=normalize(name)
    if any(x in key for x in ('fail','cancel','keepsecret','confrontsecret','memoryerase',
             'gossipaboutvideogamepros','gossipsakuratea','batuu','interrogationtable')):return
    rejected='reject' in key or 'decline' in key
    gossip=any(x in key for x in ('gossip','spreadrumor','spreadmeanrumor','sharesecret'))
    kind='gossip' if gossip else next((v for v in SUBTYPES.get(k,()) if v in key),k)
    if kind not in REL['accept'] and kind not in EXTRA_RESULTS:return
    pair_result(a,b,kind,now,rejected)
    if not rejected and gossip:
        topic='date' if 'date' in key or 'romance' in key else 'work' if 'coworker' in key else ''
        relay_story(a,b,now,True,'spreadmean' in key,topic)

def album_influence(info,peer,now,kind):
    # Only firsthand memories influence recollection. Hearsay is already
    # reflected in the short scale and must not be charged a second time.
    if kind not in FRIENDLY and kind not in ('memory','apology','invite','flirt','kiss','irritate'):return 1
    state=book.social.get(str(info.sim_id))
    if not state:return 1
    total=0
    for stamp,event,who,other,origin,via,hops,power,learned in reversed(state['album']):
        if hops or peer not in (who,other):continue
        days=(now-stamp)/DAY
        if days<0 or days>28:continue
        value=power/100*(1-days/28)
        if event in ('births','weddings','engaged','firstkiss','friend','bestfriend','dreamdate','visit'):
            total+=value
        elif event in ('breakups','divorces','enemy','lostfriend','bad_date'):total-=value
        elif event in NEGATIVE and who==peer:total-=value
        elif event in POSITIVE and who==peer:total+=value
    total=max(-2,min(2,total))
    if kind=='memory':return 1+abs(total)*0.10
    if kind=='apology':return 1+max(0,-total)*0.09
    return 1+total*(-0.07 if kind=='irritate' else 0.07)

def report_social(out,suffix,album):
    now=clock()
    mgr=services.sim_info_manager()
    if suffix and not suffix.isdigit():return out('Укажите последние цифры ID')
    matches=[(sid,row) for sid,row in book.social.items() if sid.endswith(suffix) and
             (row['album'] if album else row['pairs']) and mgr.get(int(sid))]
    if not matches:return out('Записей пока нет')
    if suffix and len(matches)>1:return out('Несколько совпадений. Укажите больше цифр ID')
    def title(sid):
        p=mgr.get(int(sid))
        return display_name(p) if p else '..'+str(int(sid)%10000)
    def newest(item):
        row=item[1]
        return row['album'][-1][8] if album else max(v[0] for v in row['pairs'].values())
    sid,state=max(matches,key=newest)
    owner=mgr.get(int(sid))
    if album:
        out('{} | воспоминаний {} | пересказов {}'.format(title(sid),len(state['album']),len(state['shared'])))
        for stamp,k,who,other,origin,via,hops,power,learned in reversed(state['album'][-7:]):
            source='лично' if not hops else '{} от {} · цепочка {}'.format('слух' if power else 'защита',title(via),hops)
            if hops>1:source+=' · источник '+title(origin)
            out('День {} | {} | {}{} | {}'.format(stamp//DAY+1,STORY_NAMES[k],title(who),
                ' и '+title(other) if other else '',source))
        if state['shared']:
            t,target,k,who,defended=state['shared'][-1]
            out('Последний пересказ → {} | {}{}'.format(title(target),STORY_NAMES[k],' | защита' if defended else ''))
    else:
        out('{} | STR сейчас · LTR надолго · TS4 дружба'.format(title(sid)))
        for peer,row in sorted(state['pairs'].items(),key=lambda x:x[1][0],reverse=True)[:7]:
            other=mgr.get(int(peer))
            if not other:continue
            short,long=scales(owner,int(peer),now)
            reverse=''
            if sid in book.social.get(peer,{}).get('pairs',{}):
                reverse=' | обратно {:+.0f}/{:+.0f}'.format(*scales(other,int(sid),now))
            stages=book.lives.get(sid,{}).get('stages',{})
            stage=friendship_stage(short,long,stages.get(peer,0))
            text={-1:'вражда',0:'знакомство',1:'дружба',2:'лучшая дружба'}[stage]
            out('{} | {} | STR {:+.0f} LTR {:+.0f} TS4 {:+.0f}{}'.format(
                title(peer),text,short,long,native_rel(owner,int(peer)),reverse))

def friendship_stage(short,long,previous=0):
    # Hysteresis prevents oscillation at a threshold.
    if short<=(-40 if previous==-1 else -50):return -1
    if short>=(40 if previous>0 else 50):
        return 2 if long>=(40 if previous==2 else 50) else 1
    return 0

def watch_contacts(info,state,now):
    prev=state.get('stages',{})
    new={}
    lovers=[]
    for peer in contacts(info):
        sid=str(peer.sim_id)
        old=prev.get(sid)
        short,long=scales(info,peer.sim_id,now)
        stage=friendship_stage(short,long,old or 0)
        if old is not None and stage!=old:
            if old==2 and stage<2:fright(info,'lostfriend',now,peer.sim_id)
            if stage==-1:fright(info,'enemy',now,peer.sim_id)
            if old<=0 and stage>0:fulfill(info,'friend',now,peer.sim_id)
            if stage==2:fulfill(info,'bestfriend',now,peer.sim_id)
        if any(label(bit) in ('romanticcombo_lovers','romanticcombo_sweethearts')
               for bit in info.relationship_tracker.get_all_bits(peer.sim_id) or ()):
            lovers.append(sid)
            if 'lovers' in state and sid not in state['lovers']:
                remember_story(info.sim_id,'romance',info.sim_id,peer.sim_id,now)
                fulfill(info,'love',now,peer.sim_id)
        elif sid in state.get('lovers',()):fright(info,'lostlove',now,peer.sim_id)
        new[sid]=stage
    state.pop('relations',None)
    state.update(stages=new,lovers=lovers)
