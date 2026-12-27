# Extract directional zodiac affinities from the sign constants used by the
# two local predicates. The package contains only the derived numeric table.
signs=[[0]*12 for _ in range(12)]
for g,i,name,body in records(0x42484156):
 if g!=0x7fd46cd0 or i not in (0x10b,0x12c):continue
 size=struct.unpack_from('<H',body,2)[0]
 stride=(len(body)-12)//size
 assert size==47 and stride in (21,23) and len(body)==12+stride*size
 keys=[]
 for j in range(10,46):
  arg,ref=struct.unpack_from('<HH',body,12+(j+1)*stride-16)
  assert arg==int((j-10)%3!=0) and 0x4b80<=ref<0x4b8c
  keys.append(ref-0x4b80)
 for a,b,c in zip(keys[::3],keys[1::3],keys[2::3]):
  signs[a][b]=signs[a][c]=1 if i==0x10b else -1
assert all(r.count(1)==r.count(-1)==2 for r in signs)
params=source[0x7fd46cd0,0x115]
autonomy['chemistry']=dict(signs=signs,thresholds=(params[3],params[11],params[12],params[13]),
                          affinity=params[14:17],mismatch=params[17:19],
                          jealousy=list(zip(jealous[::2],jealous[1::2])),
                          social_jealousy=list(zip(source[0x7f4437f2,0x2014][::2],source[0x7f4437f2,0x2014][1::2])))
counts['zodiac_pairs']=sum(bool(v) for row in signs for v in row)
