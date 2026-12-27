# Build a separate catalogue for individual wants, feared outcomes and life goals.
by_title={v['nodeText'].strip().lower():int(v['score']) for v in wants.values() if v.get('nodeText')}
life_titles={
 'anniversary':'Reach Golden Annversary','partyguest':'Become Celebrity Party Guest',
 'graduates':'Graduate $int Children from College','partners':'WooHoo with $int Different Sims',
 'cheese':'Eat $int Grilled Cheese Sandwiches','dreamdates':'Have $int of Dream Dates',
 'firstdates':'Have $int 1st Dates','businesses':'Own X number of top level businesses',
 'raisedpets':'Raise X Puppies or Kittens','petcareers':'Have X Pets Reach the Top of their Careers',
 'friends':'Have $int Simultaneous Best Friends','skills':'Max $int Skills',
 'family':'Have $int Grandchildren','wealth':'Earn $int Simolens',
 'marriages':'Marry Off $int Children','petfriends':'Have X Simultaneous Pet Best Friends',
 'romance':'Have $int Simultaneous Lovers','criminal':'Become a Supervillian',
 'police':'Become a Superhero','planning':'Become a City Planner',
 'ocean':'Become the Hand of Poseidon','comedy':'Become a Prestidigitator',
 'science':'Become Mad Scientist','culinary':'Become a Celebrity Chef',
 'athlete':'Become a Hall of Famer','music':'Become a Rock God',
 'games':'Become a Game Designer','politics':'Become Mayor',
 'business':'Become Tycoon','education':'Become the Education Minister',
 'law':'Become The Law','medicine':'Become Hospital COS',
 'military':'Become a General','media':'Become a Media Magnate',
 'dancecareer':'Become a World Class Ballet Dancer',
 'space':'Become a Space Pirate','spy':'Become the Head of SCIA'}
fear_titles={'insult':'Be Irritated','prank':'Be Pranked','attack':'Be Slapped',
             'shouting':'Be Yelled At by Sim','betrayal':'Catch Sim Cheating',
             'enemy':'Make an Enemy','lostfriend':'Lose best friend',
             'rejection':'Have Invitation Rejected','kissreject':'Be Rejected for Kiss by',
             'hugreject':'Be Rejected for a Hug','giftreject':'Give Sim a Gift Reject'}
def lookup(mapping):
 return {key:by_title[v.lower()] for key,v in mapping.items()}
data=(path.parent.parent/'Wants'/'WantTuning.package').read_bytes()
count,pos,size=struct.unpack_from('<3I',data,36)
entries=struct.iter_unpack('<%dI'%(size//count//4),data[pos:pos+size])
o,s=next(row[-2:] for row in entries if row[0]==0)
simulator=ET.fromstring(unpack(data[o:o+s]))
levels={row.get('name').lower():{x.get('name'):int(x.get('score')) for x in row}
        for row in simulator.find('levels')}
ltw={}
for item in simulator.find('lifetimeWants'):
 v=wants[int(item.get('guid'),0)]
 ltw[v['nodeText'].strip().lower()]=(int(item.get('number'))*int(v['integerMultiplier']),int(v['score']))
life_awards={k:ltw[title.lower()][1] for k,title in life_titles.items()}
report['life_targets']={k:ltw[title.lower()][0] for k,title in life_titles.items()}
report['levels']=levels
assert len(ltw)==len(life_titles)==37 and set(ltw)=={v.lower() for v in life_titles.values()}
fear_costs=lookup(fear_titles)
assert min(life_awards.values())>=25000 and max(fear_costs.values())<0
durations=collections.defaultdict(list)
for d in docs:
 for x in d.iter('wantNode'):
  f=fields(x[0])
  if f.get('visible')!='True':continue
  hours=int(f.get('lifetime',0))
  if hours<=0:continue
  key=family(x)
  if key:durations[key].append(hours)
report['hours']={k:int(statistics.median(a)) for k,a in durations.items()}
report['life_awards']=life_awards
report['fear_costs']=fear_costs
