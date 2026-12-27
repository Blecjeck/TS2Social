# Inserted into the same module as the scoring adapter.
import os
import json

RULES=TUNING['social_rules']
# (minute, event, magnitude) indexed by the observer and the other Sim.
EVENTS={'fight','irritate','apology','hug','gift','comfort','appreciate','greet','awaycontact',
        'talk','entertain','kiss','flirt','betrayal','jealous','memory','invite'}

class Notebook:
    def __init__(self,root=None):
        self.root=root
        self.session=None
        self.service=None
        self.slot=None
        self.rows={}
        self.lives={}
        self.family={}
        self.social={}
        self.status='waiting'
        self.loaded=0
        self.writes=0
        self.callback=None
        self.blocked=set()

    def path(self,slot):
        if self.root is None:
            origin=os.path.abspath(globals().get('__file__',''))
            end=origin.lower().find('.ts4script')
            if end<0: raise ValueError('archive path unavailable')
            self.root=os.path.join(os.path.dirname(origin[:end+10]),'TS2SocialMemory')
        return os.path.join(self.root,'slot_{:08x}_{:x}.json'.format(*slot))

    def key(self):
        slot=int(self.service.get_save_slot_proto_buff().slot_id)
        guid=int(self.service.get_save_slot_proto_guid() or 0)
        if slot<2 or guid<=0:return None
        return slot,guid

    def bind(self,service,session,now):
        if self.service is service and self.session is session:return
        if self.callback is not None:
            try:self.service.remove_manual_save_complete_callback(self.callback)
            except Exception:pass
        self.callback=None
        self.session=session
        self.service=service
        self.rows={}
        self.lives={}
        self.family={}
        self.social={}
        self.loaded=0
        self.slot=None
        self.status='session only'
        def finished(*args,**kwargs):
            if self.session is not session:return
            try:self.save()
            except Exception as exc:
                self.status='write failed'
                error(exc)
        service.add_manual_save_complete_callback(finished)
        self.callback=finished
        self.slot=self.key()
        if not self.slot:return
        try:
            file=self.path(self.slot)
            if not os.path.isfile(file):
                self.status='new'
                return
            with open(file,'r',encoding='utf-8') as stream:
                data=json.load(stream)
            if data['version']!=1 or tuple(data['slot'])!=self.slot:
                raise ValueError('memory format mismatch')
            loaded={}
            for a,b,log in data['pairs']:
                if type(a)!=int or type(b)!=int or a==b:raise ValueError('invalid pair')
                valid=[]
                for t,k,v in log[-32:]:
                    if type(t)!=int or k not in EVENTS or type(v)!=int or not 0<=v<=100:
                        raise ValueError('invalid memory')
                    if 0<=t<=now:valid.append((t,k,v))
                if valid:loaded[a,b]=valid
            self.lives=restore_lives(data.get('lives',{}),now)
            saved=data.get('family',{})
            if isinstance(saved,dict) and saved.get('stamp',0)<=now:self.family=saved
            self.rows=loaded
            self.social=load_social(data.get('social',{}),now)
            if 'social' not in data:import_history(self,now)
            self.loaded=sum(map(len,loaded.values()))
            self.status='loaded'
        except Exception as exc:
            self.blocked.add(self.slot)
            self.status='read failed'
            error(exc)

    def save(self):
        slot=self.key()
        if not slot or slot in self.blocked:return
        file=self.path(slot)
        os.makedirs(self.root,exist_ok=True)
        temp=file+'.tmp'
        data=dict(version=1,slot=slot,lives=self.lives,family=self.family,social=self.social,
                  pairs=[[a,b,log] for (a,b),log in self.rows.items()])
        with open(temp,'w',encoding='utf-8') as stream:
            json.dump(data,stream,separators=(',',':'))
        os.replace(temp,file)
        self.slot=slot
        self.writes+=1
        self.status='saved'

    def add(self,a,b,t,k,v):
        if not a or not b or a==b or k not in EVENTS:return
        log=self.rows.setdefault((a,b),[])
        if any(e==k and 0<=t-stamp<5 for stamp,e,_ in log[-4:]):return
        log.append((t,k,v))
        if len(log)>32:
            # Preserve major events when routine chatter fills the journal.
            del log[next((j for j,e in enumerate(log) if e[1] in ('talk','greet','entertain')),0)]

    def feelings(self,a,b,now):
        anger=warmth=jealousy=0.0
        last=None
        duration=RULES['anger_hours']*60
        for stamp,k,v in self.rows.get((a,b),()):
            age=now-stamp
            if age<0:continue
            last=age
            strength=v*max(0,1-age/duration)
            if k in ('fight','irritate','betrayal','rival'):
                anger+=strength
                if k in ('betrayal','rival'):jealousy+=strength
            elif k=='apology':
                anger*=0.35
                jealousy*=0.60
            elif k=='awaycontact':
                warmth+=v*max(0,1-age/(RULES['contact_hours']*60))
            elif k in ('hug','comfort','gift','appreciate','kiss'):
                warmth+=v*max(0,1-age/(duration*4))
                anger*=0.9
        if anger<RULES['anger_threshold']:anger=0
        return min(1,anger/100),min(1,warmth/200),min(1,jealousy/100),last

book=Notebook()

def bind_memory(now):
    getter=getattr(services,'get_persistence_service',None)
    if not getter:return
    service=getter()
    manager=services.sim_info_manager()
    if service and manager is not None:
        try:book.bind(service,manager,now)
        except Exception as exc:error(exc)

def sentiment(info,other_id):
    bits=info.relationship_tracker.get_all_bits(other_id) or ()
    return ' '.join(label(b) for b in bits if 'sentimentbit_actor' in label(b))

def betrayed(bits):
    return 'cheating' in bits and any(w in bits for w in ('bitterat','furiousat','hurtby'))

def record_pair(actor,other,k,now):
    if not other or not actor.is_human or not other.is_human or k not in EVENTS:return
    a,b=actor.sim_id,other.sim_id
    if a==b:return
    high,medium,low=RULES['strengths']
    for owner,peer,receiver in ((actor,b,False),(other,a,True)):
        if not owner.is_npc:continue
        sid=owner.sim_id
        snapshots.pop(sid,None)
        if hasattr(owner,'relationship_tracker') and betrayed(sentiment(owner,peer)):
            old=book.rows.get((sid,peer),())
            if not any(e=='betrayal' and now-t<RULES['anger_hours']*60 for t,e,_ in old):
                book.add(sid,peer,now,'betrayal',high)
                alter_relation(owner,peer,now,'betrayal',-28,-9)
                remember_story(sid,'betrayal',peer,sid,now)
                fright(owner,'betrayal',now,peer)
        if k in ('irritate','apology') and not receiver:continue
        v=high if k=='fight' else medium if k in ('irritate','kiss','hug') else low
        book.add(sid,peer,now,k,v)

def social_factor(info,partner,now,k,traits,values,bits,score_index):
    anger,warmth,jealousy,last=book.feelings(info.sim_id,partner,now)
    if betrayed(bits):jealousy=1
    scale=RULES['jealousy']
    result=album_influence(info,partner,now,k)
    if anger or jealousy:
        trace['grudges']+=int(bool(anger))
        trace['jealousy']+=int(bool(jealousy))
        if k in FRIENDLY or k in ('flirt','kiss','greet','invite'):
            result*=1-0.40*anger
            if k in ('flirt','kiss'):result*=1-0.6*scale*jealousy
        if k in ('irritate','jealous'):result*=1+0.18*anger+0.22*scale*jealousy
    if k in FRIENDLY:result*=1+0.14*warmth
    if k=='apology':
        hurt=book.feelings(partner,info.sim_id,now)[0]
        if hurt:result*=1+hurt*(0.45 if 'nice' in traits else 0.28)
    if k in ('talk','greet','invite','memory','comfort'):
        base,delta=RULES['talk']
        drive=0.5+0.35*('outgoing' in traits)-0.35*('shy' in traits)
        social=values.get('social',30)
        drive+=max(0,min(1,(30-social)/100))*0.45
        if last is not None and last<RULES['cooldown']:
            result*=0.89
        elif not anger and score_index>=80:
            result*=1+(base+delta*drive)/200
            trace['initiatives']+=1
    return result
