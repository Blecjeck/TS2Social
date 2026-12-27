# Use local calls reachable from Function - Main, not unreferenced scripts.
tasks={
 'maid':{'clean up house':'clean'},
 'nanny':{'interact - feed':'baby','interact - change':'baby','potty train':'toddler','put in crib':'toddler','nanny - clean':'clean'},
 'gardener':{'garden - loop':'garden'},
 'butler':{'clean up house':'clean','butler - garden':'garden','fix and maintain':'repair'},
 'firefighter':{'fight fire':'fire'},
 'food stand chef':{'serve food':'cook','clean up':'clean'},
 'handyman':{'fix and maintain':'repair'},
 'landlord':{'fix and maintain':'repair','clean up':'clean'},
 'server':{'server - order':'serve','server - serve':'serve'},
 'mail carrier':{'deliver mail - process':'mail'},
 'housekeeper':{'clean hotel':'clean'},
 'bartender':{'get my bar':'bar','need more drinks':'bar'},
 'barista':{'place at stand':'barista'},
 'dj':{'get my booth':'dj'},
 'coach':{'start coaching':'coach'},
 'masseuse':{'main masseuse':'massage'},
 'register clerk':{'main clerk':'checkout'}}
rolekeys={'food stand chef':'chef','mail carrier':'mailman','handyman':'repair','server':'waiter','register clerk':'retailemployee'}
jobs={g:n for g,i,n,b in records(0x4f424a44) if n.startswith('NPC - Template -')}
procs={(g,i):(n,b) for g,i,n,b in records(0x42484156) if g in jobs}
graph={}
for (g,i),(n,b) in procs.items():
 v,c=struct.unpack_from('<HH',b)
 head=len(b)-23*c
 if head not in (12,13):continue
 calls=[struct.unpack_from('<H',b,p)[0] for p in range(head,len(b),23)]
 graph[g,i]=[j for j in calls if (g,j) in procs]
for (g,i),(n,b) in procs.items():
 if n!='Function - Main':continue
 job=jobs[g].lower().split(' - ')[-1]
 depths={i:0}
 todo=[i]
 for j in todo:
  for sub in graph.get((g,j),()):
   if sub not in depths:
    todo.append(sub)
    depths[sub]=depths[j]+1

 if job not in tasks:continue
 for j in todo:
  name=procs[g,j][0].lower()
  for fragment,task in tasks[job].items():
   if fragment not in name or 'test' in name:continue
   work=roles.setdefault(rolekeys.get(job,job),{})
   # Call depth only approximates importance, it is not a TS2 priority.
   work[task]=max(work.get(task,0),round(1+0.42/(1+depths[j]*0.1),3))
counts['role_tasks']=sum(len(v) for v in roles.values())


