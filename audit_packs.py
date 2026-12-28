"""Read-only local SimData label audit. Never writes game resources or a label dump."""
import re
import struct
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).parent
LABEL = re.compile(rb'[a-zA-Z_0-9 -]{4,120}(?=\x00)')


def audit(root):
    targets = set()
    for source in ('test_dlc.txt', 'chemistry.py', 'life.py'):
        data = (HERE / source).read_text(encoding='utf8').lower()
        targets.update(re.findall(r"'((?:mixer_social|socials_pets|trait_|buff_|career_|careers_)[a-z0-9_]*[a-z0-9])'", data))
    # The detective double uses a synthetic short name.
    targets.difference_update(('career_active_detective','career_tracker','career_law'))
    targets.update(('careers_adult_law','careers_adult_activist'))
    for kind in ('blinddate', 'gettoknow', 'recovery', 'romantic'):
        targets.add('situation_cad_' + kind + '_date_adult')
    targets.update(('romanticcombo_lovers','romanticcombo_sweethearts','romantic-broken_up','romantic-divorced'))
    for category in ('emotional','physical','woohoo'):
        for value in ('yes','no'):
            targets.add('trait_relexpectations_' + category + 'exclusivity_' + value)
    targets.update('storyprogressionruledisplayinfo_'+name for name in
                   ('friendshipupdate','romanceupdate','havechild','joincareer','movein','moveout','quitcareer','retire','adoptchild','adoptpet','adopthorse','accidentaldeath'))
    targets.update('simstoryarc_childrenstories_adopta'+name for name in
                   ('baby','toddler','child','cat','dog_big','dog_small','horse_adult','horse_child','horse_elder'))
    targets.add('simstoryarc_accidentaldeath')
    missing = set(targets)
    paths = sorted(set(root.glob('[EGS]P*/Simulation*.package')) |
                   set(root.glob('Delta/[EGS]P*/Simulation*.package')) |
                   set(root.glob('Data/Simulation/Simulation*.package')))
    if not paths:
        raise ValueError('No simulation packages')
    records = skipped = indexed = 0
    for file in paths:
        data = file.read_bytes()
        count = struct.unpack_from('<I',data,36)[0]
        offset = struct.unpack_from('<I',data,64)[0]
        if not count:
            continue
        mask=struct.unpack_from('<I',data,offset)[0]
        if not offset or mask & ~7:
            skipped+=1
            continue
        shared=bin(mask).count('1')
        header=struct.unpack_from('<'+'I'*shared,data,offset+4)
        start=offset+4+4*shared
        row=struct.Struct('<'+'I'*(8-shared))
        end=start+count*row.size
        if len(data)<end:
            skipped+=1
            continue
        indexed+=1
        for values in row.iter_unpack(data[start:end]):
            kind=header[0] if mask&1 else values[0]
            pos,size,length,flags=values[-4:]
            if kind!=0x62e94d38:
                continue
            body=data[pos:pos+(size&0x7fffffff)]
            if flags&65535==0x5a42:
                body=zlib.decompress(body)
            if len(body)!=length:
                skipped+=1
                continue
            records+=1
            for match in LABEL.finditer(body):
                missing.discard(match.group().decode('ascii').lower())
    packs=sum(p.is_dir() for p in root.glob('[EGS]P[0-9][0-9]'))
    print('Packs',packs,'packages',len(paths),'indexed',indexed,'SimData',records,'skipped',skipped)
    print('Exact label matches',len(targets)-len(missing),'of',len(targets))
    if missing and packs:
        print('Check manually:',', '.join(sorted(missing)))


if __name__=='__main__':
    for path in sys.argv[1:]:
        audit(Path(path))
