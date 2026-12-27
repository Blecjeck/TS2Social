import re
labels={}
for g,i,n,b in records(0x54544173):
 if b[:2]!=b'\xfd\xff':continue
 labels[g,i]=[s[1:].decode('latin1') for s in b[4:].split(b'\0')[::2] if s[:1]==b'\1']

def rows(b):
 p=14
 def num():
  nonlocal p
  p+=4
  return struct.unpack_from('<I',b,p-4)[0]
 for _ in range(struct.unpack_from('<H',b,12)[0]):
  act=struct.unpack_from('<H',b,p)[0]
  label=struct.unpack_from('<I',b,p+8)[0]
  if b[4]<84:
   label=struct.unpack_from('<I',b,p+36)[0]
   counts=struct.unpack_from('<7I',b,p+4)
   p+=74
   groups=[]
   for c in counts:
    groups.append(list(struct.iter_unpack('<hhh',b[p:p+c*6])))
    p+=c*6
   yield label,[groups,[]]
   continue
  p+=46
  groups=[]
  for k in range(2):
   ads=[]
   for j in range(num()):
    if k:
     for u in range(num()):
      length=num()*6
      if length: ads.append(list(struct.iter_unpack("<hhh",b[p:p+length])))
      p+=length
     continue
    length=num()*6
    ads.append(list(struct.iter_unpack('<hhh',b[p:p+length])))
    p+=length
   groups.append(ads)
  yield label,groups
 assert num()+p==len(b)
def tables():
 for g,i,n,b in records(0x54544142):
  if len(b)<14 or b[4] not in (76,78,79,80,84,85):continue
  try: items=list(rows(b))
  except (AssertionError,struct.error):continue
  for act,groups in items:
   if act<len(labels.get((g,i),[])): yield b[4],labels[g,i][act],groups

