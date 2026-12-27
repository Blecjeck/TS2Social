import struct, collections, pathlib
import os
path=pathlib.Path(os.environ['TS2_OBJECTS'])
data=path.read_bytes()
count,pos,size=struct.unpack_from('<3I',data,36)
assert size==count*24
index=list(struct.iter_unpack('<6I',data[pos:pos+size]))
def unpack(b):
 if b[4:6]!=b'\x10\xfb': return b
 a=bytearray()
 p=9
 while p<len(b):
  c=b[p]; p+=1
  n=0
  if c<128:
   l=c&3; n=3+((c>>2)&7); d=1+((c&96)<<3)+b[p]; p+=1
  elif c<192:
   l=b[p]>>6; n=4+(c&63); d=1+((b[p]&63)<<8)+b[p+1]; p+=2
  elif c<224:
   l=c&3; n=5+((c&12)<<6)+b[p+2]; d=1+((c&16)<<12)+(b[p]<<8)+b[p+1]; p+=3
  else: l=(c&3) if c>=252 else 4*((c&31)+1)
  a.extend(b[p:p+l]); p+=l
  for _ in range(n): a.append(a[-d])
  if c>=252: break
 assert len(a)==int.from_bytes(b[6:9],'big')
 return a
def records(tid):
 for t,g,i,h,o,s in index:
  if t==tid:
   b=unpack(data[o:o+s])
   yield g,i,b[:64].split(b'\0')[0].decode('latin1'),b[64:]

# Convert each family to a curve, without packaging game resources.
curves={}
ranges={}
for g,i,name,b in records(0x42434f4e):
 if g!=0x7f01ec29 or i not in (0x2007,0x2008,0x2009,0x200a,0x200b,0x200c,0x200d,0x200f,0x202a): continue
 family=name.split(' - ')[1].lower()
 assert 'Req. Rels.' in name and b[0]%4==0
 rows=list(struct.iter_unpack('<hhhh',b[2:]))
 assert all(-100<=a<=c<=100 and -100<=d<=e<=100 for a,c,d,e in rows)
 ranges[family]=[(*key,n) for key,n in sorted(collections.Counter(rows).items())]
 curves[family]=[round(0.65+0.7*sum(a<=x<=c and d<=x<=e for a,c,d,e in rows)/len(rows),4) for x in range(-100,101)]
 print(family,len(rows),curves[family][::50])
assert len(curves)==9
pathlib.Path('curves.txt').write_text(repr(curves))
from mapping import classify,normalize
import statistics,json
exec(pathlib.Path('tables.py').read_text())
ads=collections.defaultdict(list)
offers=collections.defaultdict(collections.Counter)
extra_offers={'sit':'sit','snooze':'nap','makebed':'clean','washhands':'hygiene',
              'putawayallbooks':'clean','takebath':'bath','servesnack':'cook',
              'readtoyoungster':'toddler','jumponbed':'play','cuddle':'hug',
              'takebubblebath':'bath','haveasolosnack':'eat','orderfood':'eat',
              'watchmovie':'tv','workout':'exercise','putaway':'clean',
              'daydream':'daydream','view':'art','bereadto':'read','writeindiary':'write',
              'collegeresearch':'study','dispose':'clean','stuffface':'eat','skate':'exercise',
              'playsoccer':'exercise','asktojoin':'invite','jugglebottles':'play',
              'fishusing':'fish','feedfish':'petcare','stargaze':'stargaze','checkemail':'mailcheck'}
pets=collections.defaultdict(list)
counts=collections.Counter()
for v,label,(human,animal) in tables():
 counts['labels']+=1
 if label.startswith(('!','*','?')) or 'debug' in label.lower():continue
 original=classify(label)
 kind=extra_offers.get(normalize(label),original)
 if not kind:continue
 for row in human:
  for slot,triplet in enumerate(row):
   trait,base,delta=triplet if v>=84 else (triplet[2],triplet[0],triplet[1])
   if label=='Use' and slot!=9:continue
   if slot not in (5,6,7,8,9,13,14,15) or not 0<=trait<=12:continue
   if 0<base+delta<=150 and abs(delta)<=100:
    offers[kind,slot][trait,base,delta]+=1
    ads[kind,slot].append((base,delta,trait))
    counts['human_ad_rows']+=1
 if not original:continue
 for row in animal:
  for x in row:
   if max(x)>0 and min(x)>=-100 and max(x)<=100:
    pets[original].append(max(x))
    counts['pet_ad_rows']+=1
def avg(a):return round(statistics.mean(a),3)
motives={}
for (kind,slot),values in ads.items():
 if kind not in motives or len(values)>motives[kind][0]:
  base,delta,trait=zip(*values)
  motives[kind]=(len(values),slot,avg(base),avg(delta),collections.Counter(trait).most_common(1)[0][0])
pet={k:avg(v) for k,v in pets.items()}
roles={}
exec(pathlib.Path('npc_roles.py').read_text())
jealous=next(struct.unpack_from('<10h',b,2) for g,i,n,b in records(0x42434f4e) if g==0x7f12d58a and i==0x1015 and n=='Tuning - Jealousy')
source={(g,i):struct.unpack_from('<%dh'%b[0],b,2)
        for g,i,n,b in records(0x42434f4e)
        if (g,i) in {(0x7f575ebf,0x2006),(0x7f575ebf,0x2003),(0x7fd46cd0,0x148),
                     (0x7f17187c,0x1004),(0x7f01ec29,0x2019),(0x7f4437f2,0x2014),
                     (0x7fbcec2e,0x1000),(0x7fbcec2e,0x1002),
                     (0x7fd46cd0,0x115),(0x7f362a09,0x100d)}}
social_rules=dict(strengths=source[0x7f575ebf,0x2006],
                  attraction=source[0x7fd46cd0,0x115][1:4],
                  date_levels=source[0x7f362a09,0x100d][:7],
                  contact_levels=source[0x7fbcec2e,0x1000][:2],
                  contact_hours=source[0x7fbcec2e,0x1002][3],
                  cooldown=source[0x7f575ebf,0x2003][1],
                  anger_hours=source[0x7fd46cd0,0x148][13],
                  anger_threshold=source[0x7f17187c,0x1004][1],
                  talk=source[0x7f01ec29,0x2019][:2],
                  jealousy=avg(source[0x7f4437f2,0x2014][::2])/100)
assert social_rules['strengths']==(100,75,50) and social_rules['anger_hours']>0
autonomy={}
for g,i,n,b in records(0x42434f4e):
 if g==0x7f01ec29 and i==0x202b and n=='Motives - Fail/Distress - Values':
  levels=struct.unpack_from('<32h',b,2)
  assert levels==levels[:4]*8 and all(a>b for a,b in zip(levels[:4],levels[1:4]))
  autonomy['distress']=levels[:4]
 if g==0x7f01ec29 and n.startswith('Social - ') and n.endswith(' - Advertising'):
  key=n.split(' - ')[1].lower()
  if key in curves or key=='prank':
   autonomy.setdefault('social_ads',{})[key]=tuple(map(avg,zip(*struct.iter_unpack('<hh',b[2:2+b[0]*2]))))
assert 'distress' in autonomy and 'talk' in autonomy['social_ads']
exec(pathlib.Path('extract_relations.py').read_text())
exec(pathlib.Path('extract_chemistry.py').read_text())
for fn in ['Wants','WantTrees']:
 data=(path.parent.parent/'Wants'/(fn+'.package')).read_bytes()
 count,pos,size=struct.unpack_from('<3I',data,36)
 index=list(struct.iter_unpack('<%dI'%(size//count//4),data[pos:pos+size]))
 import re,xml.etree.ElementTree as ET
 docs=[]
 for t,*_,o,s in index:
  if t==0xe86b1eef: continue
  try: docs.append(ET.fromstring(unpack(data[o:o+s])))
  except ET.ParseError: pass
 def fields(e): return {x.get('key'):x.text for x in e}
 if fn=='Wants': wants={int(fields(d)['id'],0):fields(d) for d in docs}

assert len(wants)==1192 and len(docs)==332
def family(node):
 v=wants.get(int(fields(node[0])['wantId'],0),{})
 if not v or v.get('deprecated')=='True':return
 name=(v.get('nodeText') or '').strip()
 if re.search('influence|scholarship|contest|buy |never |pet career|date has|relative|grandparent|bigfoot|party|sell |pillow|snowball|balloon|scared|first kiss|purchase|hammock|prestidi|swimsuit|sunbathe|reach|become|blog about|master |learn |unlock|hire |join |date fights|make outs|zen garden|electrodance|teach bird|teach to talk|talk to belly|bathe sim|be chased|is chased',name,re.I):return
 if name.lower().startswith('talk about'):return 'talk'
 if name.lower().startswith('eat '):return 'eat'
 if name.lower().startswith('read sim to'):return 'toddler'
 return classify(name)
goals=collections.defaultdict(dict)
links=collections.defaultdict(collections.Counter)
preferences=collections.defaultdict(collections.Counter)
profiles=collections.defaultdict(collections.Counter)
for doc in docs:
 for node in doc.iter('wantNode'):
  k=family(node)
  if not k:continue
  ident=int(fields(node[0])['wantId'],0)
  score=int(wants[ident]['score'])
  if score and fields(node[0]).get('visible')=='True':
   goals[k][ident]=score
   counts['goal_nodes']+=1
   for dim in ('age','aspiration'):
    for item in node.findall("ads[@key='%s']"%dim):
     for x in item:
      weight=int(item.get('weight'))
      if x.get('value')=='True' and weight>0:
       tag=dim+'_'+x.get('key').lower()
       profiles[tag][k]+=weight*(1 if score>0 else -1)
       counts[dim+'_matches']+=1
   for item in node.findall("ads[@key='personality']"):
    for x in item:
     if x.get('value')=='True':preferences[k][x.get('key').lower()]+=int(item.get('weight'))
  for child in node.findall('children/wantNode'):
   dest=family(child)
   if dest and k!=dest and int(wants[int(fields(child[0])['wantId'],0)]['score'])>0:
    links[k][dest]+=1
    counts['edges']+=1
goals={k:(max([0]+list(v.values())),abs(min([0]+list(v.values())))) for k,v in goals.items()}
pref={k:dict(v.most_common(3)) for k,v in preferences.items() if max(v.values(),default=0)>0}
edges={k:dict(v.most_common(5)) for k,v in links.items()}
report=dict(counts=counts,roles=roles,ads=motives,animal=pet,goals=goals,traits=pref,next_actions=edges,jealousy_scale=avg(jealous[::2])/100)
report.update(autonomy)

report['social_rules']=social_rules
# Keep the distribution of base values and trait-dependent ranges per motive.
channels=collections.defaultdict(dict)
for (kind,slot),variants in offers.items():
 channels[kind][slot]=[(*k,n) for k,n in sorted(variants.items())]
report['channels']=dict(channels)
report['profiles']={tag:{k:round(v/max(map(abs,row.values())),4) for k,v in row.items() if v}
                    for tag,row in profiles.items() if any(row.values())}
exec(pathlib.Path('extract_life.py').read_text())
exec(pathlib.Path('extract_events.py').read_text())
print(counts,roles,len(motives),len(pet),len(goals),len(edges))
pathlib.Path('coverage.json').write_text(json.dumps(report,indent=2,sort_keys=True))
pathlib.Path('tuning.txt').write_text(repr(dict(report,counts=dict(counts))))

