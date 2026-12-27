# Convert the two independent ranges to weighted bins. Identical rows retain
# their original frequency. Social result tuples use A/B STR and A/B LTR.
groups={g:name[9:].strip().lower() for g,i,name,b in records(0x4f424a44) if name.startswith('Social - ')}
actions={
 'hug':'hug - friendly','romantichug':'hug - romantic','squeeze':'hug - squeeze',
 'kiss':'kiss - romantic','peck':'kiss - peck','firstkiss':'kiss - first kiss',
 'familykiss':'kiss - family','flirt':'flirt - sweet talk','holdhands':'flirt - hold hands',
 'charm':'flirt - charm','serenade':'flirt - serenade','irritate':'irritate - insult',
 'annoy':'irritate - annoy','fight':'fight - slap','shove':'fight - shove',
 'poke':'fight - poke','appreciate':'appreciate - admire','apology':'appreciate - apologize',
 'entertain':'entertain - joke','talk':'talk - tell a story','complain':'talk - complain',
 'nag':'talk - nag','secret':'talk - tell secret','gossip':'talk - gossip','defend':'nice - anti-gossip'}
lookup={v:k for k,v in actions.items()}
outcomes={'accept':{},'reject':{}}
decisions={}
for g,i,name,b in records(0x42434f4e):
    action=lookup.get(groups.get(g))
    if not action:continue
    if name in ('Tuning - Accept Soc. & Rel.','Tuning - Reject Soc. & Rel.') and b[0]>=6:
        v=struct.unpack_from('<6h',b,2)
        outcomes['accept' if 'Accept' in name else 'reject'][action]=(v[1],v[3],v[4],v[5])
    if name=='Tuning - Decision' and action in ('gossip','defend'):
        decisions[action]=struct.unpack_from('<h',b,2)[0]
assert len(ranges)==9 and set(decisions)=={'gossip','defend'}
assert all(k in outcomes['accept'] for k in ('irritate','gossip','hug','apology','fight'))
autonomy['relations']=dict(bins=ranges,decisions=decisions,**outcomes)
counts['paired_ranges']=sum(sum(v[-1] for v in row) for row in ranges.values())
counts['social_outcomes']=sum(map(len,outcomes.values()))
