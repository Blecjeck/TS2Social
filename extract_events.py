# Derive event rules from locally installed tuning. No XML, names or resource IDs shipped.
aliases={
 'greet':'meet','talk':'talk to|family talk|chat with sim on phone',
 'friend':'be friends|make a friend for work','bestfriend':'be best friends with',
 'invite':'invite over','date':'go on date','askdate':'ask sim on date',
 'dreamdate':'havedreamdate','love':'fall in love with','engaged':'get engaged to',
 'wedding':'marry|get joined','birth':'have a child','kiss':'kiss|make out with',
 'flirt':'flirt with','hug':'hug','play':'play with|have pillow fight|play kicky bag|family play or game|play on a couch|play catch',
 'tickle':'tickle','massage':'give sim a backrub','gift':'give sim a gift',
 'entertain':'entertain sim|joke','prank':'pull prank on sim','party':'throw party generic',
 'dance':'dance with sim|slow dance|smustledance','homework':'do homework|do my assignment',
 'study':'study with sim','stargaze':'stargaze','chess':'play chess',
 'food':'eat $object','cook':'serve some food','coffee':'make espresso','bar':'make drinks',
 'photo':'take photo with sim|take photo in photo booth','bath':'take a bubblebath',
 'game':'play on computer|play a videogame|play handheld with someone',
 'tv':'watch tv','swim':'go swimming','guitar':'play a guitar','piano':'play the piano',
 'baby':'hold baby|cuddle baby|play with baby','toddler':'read to sim',
 'skillup':'gain a point of $skill skill|gain a point of $skill for work',
 'promotion':'promotion','job':'enter the $career track','income':'earn any amount',
 'childstage':'become child','teenstage':'become teen','adultstage':'become adult',
 'elderstage':'become elder','born':'is born','petjoins':'pet joins family',
 'flirtreject':'be rejected for a flirt','kissreject':'be rejected for kiss by|be rejected for make out by',
 'jokereject':'be rejected for entertain|tell bad joke','badchat':'have a bad conversation',
 'dancereject':'be rejected for a dance|slow dance reject|be rejected for classic dance',
 'playreject':'be rejected for play with|be rejected for pillow fight|play catch reject',
 'ticklereject':'be rejected for a tickle','massagereject':'be rejected for a backrub',
 'praisereject':'be rejected for appreciate','datereject':'ask sim on date reject',
 'engagereject':'be rejected for an engagement by','bad_date':'have bad date|have horrible date',
 'divorcefear':'break up with spouse (fear)','splitfear':'break up with steady (fear)',
 'birthfear':'have child (fear)','broke':'go broke','skilldown':'lose a point of $skill',
 'lostlove':'fall out of love','lostjob':'fired','sick':'be sick','firefear':'fire'}
aliases['eat']=aliases.pop('food')+'|eat good food exclusive'
aliases.update(sleep='sleep min amount',homeworkreturn='come home from school',
               workreturn='come home from work',skillup=aliases['skillup']+'|reach $skill level $int',
               promotion='promotion|reach $career level $int',job='get a job|enter the $career track',
               skillmax='max the $skill skill',worktop='reach the top of the $career track',
               steady='go steady',steadyfear='go steady (fear)',partyfear='have a party (fear)',
               familydeath='family death',deathfear='death of',petdeath='death of pet',
               petcare='give love|wash pet|play with pet|stroke pet|rub belly',petreject='play with pet reject|stroke pet reject|rub belly reject|play fetch reject',
               exercise='go jogging|work out exercise machine|shoot hoops|toss a football|go ice skating|go rollerblading',
               play=aliases['play']+'|have a snowball fight|play on monkey bars|play on a playground|play peek-a-boo',
               game=aliases['game']+'|play darts|play cards|play cards with sim|play pinball|play mahjong',
               dance=aliases['dance']+'|classic dance|perform breakdance',talk=aliases['talk']+'|talk about a hobby',
               fetch='play fetch',sing='sing karaoke|singduet',singreject='sing duet reject',
               childparty='throw birthday party',dj='be the dj',drink='drink some juice',
               party=aliases['party']+'|throw sports party|throw wedding party|throw anniversary party',
               goodparty='have great party',badparty='have a lousy party',
               spousebreak='break up with spouse (want)',steadybreak='break up with steady (want)')
for key,title in fear_titles.items():aliases.setdefault(key,title.lower())
by_name={title:k for k,titles in aliases.items() for title in titles.split('|')}
negative=set(fear_titles)|set('flirtreject jokereject badchat dancereject playreject ticklereject massagereject praisereject datereject engagereject bad_date divorcefear splitfear birthfear broke skilldown lostlove lostjob sick firefear steadyfear partyfear familydeath deathfear petdeath petreject singreject badparty'.split())
ordinary=set('read chess garden exercise game write paint guitar piano violin cook dance clean tv play talk entertain appreciate hug gift swim fish photo bath nap repair petcare homework flirt kiss'.split())
def event_key(n):
    v=wants.get(int(fields(n[0])['wantId'],0),{})
    if not v or v.get('deprecated')=='True':return
    title=(v.get('nodeText') or '').lower().strip()
    k=by_name.get(title)
    if k:return k
    if int(v['score'])>0 and not re.search(r'\$int|\d|reject|fail|bad|death|lose|wins?|sell|first |fear|sim is |fight|marry|best friend|earn|hire',title):
        k=family(n)
        if k in ordinary:return k

def preferences(n):
    result=[]
    for dim in ('age','aspiration','personality','relationship','aspirationScore','mood'):
        ad=n.find("ads[@key='%s']"%dim)
        if ad is None:continue
        weight=int(ad.get('weight','0'))
        strict=ad.get('superZero')=='True'
        if not weight and not strict:continue
        if dim in ('relationship','aspirationScore','mood'):
            if not len(ad) or 'min' not in ad[0].attrib:continue
            values=(int(ad[0].get('min')),int(ad[0].get('max')))
        else:
            values=tuple(x.get('key').lower() for x in ad if x.get('value')=='True')
            if not values:continue
        result.append((dim,weight,strict,values))
    return tuple(result)

rules=collections.defaultdict(collections.Counter)
catalog=collections.defaultdict(collections.Counter)
mapped=set()
eligible_ids=set()
tree_count=0
for d in docs:
    parents={c:n for n in d.iter('wantNode') for c in n.findall('children/wantNode')}
    used=False
    for n in d.iter('wantNode'):
        f=fields(n[0])
        ident=int(f['wantId'],0)
        v=wants.get(ident)
        if not v or f.get('visible')!='True' or v.get('deprecated')=='True' or not int(v['score']):continue
        eligible_ids.add(ident)
        k=event_key(n)
        score=int(v['score'])
        if not k or (score<0)!=(k in negative):continue
        mapped.add(ident)
        counts['event_nodes']+=1
        hours=int(f.get('lifetime') or 0) or 24
        catalog[k][score,hours]+=1
        parent=parents.get(n)
        if parent is None:continue
        delay=0
        parent_fields=fields(parent[0])
        trigger=wants.get(int(parent_fields['wantId'],0),{}).get('nodeText')
        if trigger in ('$int Hours','Six Hours elapse') and parent in parents:
            delay=6 if trigger=='Six Hours elapse' else int(parent_fields['integerField'])
            parent=parents[parent]
        src=event_key(parent)
        if not src or src==k:continue
        prev=event_key(parents[parent]) if parent in parents else None
        same=v.get('objectType')=='Sim' and f.get('inheritSubject')=='True'
        rules[src][k,score,hours,same,prev,preferences(n),delay]+=1
        if delay:counts['delayed_links']+=1
        counts['direct_links']+=1
        used=True
    tree_count+=used
report['event_defaults']={k:freq.most_common(1)[0][0] for k,freq in catalog.items()}
# TS2 has sale outcomes but no standalone painting node. Use a creative activity proxy.
report['goals'].setdefault('paint',report['goals']['write'])
report['event_rules']={k:[(*row,freq) for row,freq in variants.items()] for k,variants in rules.items()}
for k,(score,hours) in report['event_defaults'].items():
    if score<0:report['fear_costs'].setdefault(k,score)
    else:report['goals'].setdefault(k,(score,0))
counts.update(event_ids=len(mapped),eligible_ids=len(eligible_ids),linked_trees=tree_count,
              variants=sum(len(v) for v in rules.values()))
assert counts['direct_links']>100 and 'greet' in rules and 'wedding' in rules
