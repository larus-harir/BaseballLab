"""Prepare immutable per-season inputs once, outside the web server's heap."""
import json
import os
import sys
from pathlib import Path


def players(folder):
    from baseball_lab.data.compact import iter_players,index,INDEX_SHA256
    from baseball_lab.data.lineage import content_hash
    from baseball_lab.matchup.shared import build_catalog,usable
    from tempfile import TemporaryDirectory
    manifest={'dataset_id':content_hash({'compact':INDEX_SHA256,'source':index()['source_dataset_id']})}
    lookup={}
    baselines={}
    sizes={}
    sources={'batter':[],'pitcher':[]}
    with TemporaryDirectory() as tmp:
        for row in iter_players():
            with (Path(tmp)/f"{row['league']}-{row['season']}.rows").open('a') as stream:
                stream.write(json.dumps(row)+'\n')
        for source in Path(tmp).glob('*.rows'):
            data=build_catalog([json.loads(line) for line in source.read_text().splitlines()],manifest)
            name=source.stem+'.players'
            valid=[p for p in data['profiles'].values() if usable(p)]
            if valid:
                league=valid[0]['league']
                year=valid[0]['season']
                sizes.setdefault(league,{})[year]=len(valid)
                for role in {p['role'] for p in valid}:
                    sources[role].append(f'{league}:{year}')
            baselines.update(data['baselines'])
            lookup.update(dict.fromkeys(data['profiles'],name))
            (folder/name).write_text(json.dumps(data['profiles']))
    (folder/'index.json').write_text(json.dumps(lookup))
    (folder/'catalog.json').write_text(json.dumps({**manifest,'baselines':baselines,'sizes':sizes,'sources':{k:sorted(v) for k,v in sources.items()}}))


def prepare(folder):
    from baseball_lab.experiments.match.pitch_game.modern_world import data, inventory
    full=data()
    (folder/'inventory.json').write_text(json.dumps(inventory()),encoding='utf-8')
    for key,c in full['cohorts'].items():
        # Preserve earlier movement evidence for the existing backoff rule.
        cohorts={k:(v if k==key else {f:v[f] for f in ('league','season','split','movements')})
                 for k,v in full['cohorts'].items() if v['league']==c['league'] and v['season']<=c['season']}
        subset={**full,'cohorts':cohorts,'contacts':{key:full['contacts'][key]}}
        with (folder/f"{c['league']}-{c['season']}.json").open('w') as out:
            json.dump(subset,out,separators=(',',':'))


if __name__=='__main__':
    os.environ['OPENBLAS_NUM_THREADS']='1'
    folder=Path(sys.argv.pop(1))
    if sys.argv[1:]==['players']:
        players(folder)
    elif len(sys.argv)==1:
        prepare(folder)
    else:
        if sys.platform == 'linux':
            # Fail this optional job before an allocation can take down the web process.
            import resource
            soft, hard = resource.getrlimit(resource.RLIMIT_AS)
            limit = 384 * 1024 * 1024
            if soft == resource.RLIM_INFINITY or soft > limit:
                resource.setrlimit(resource.RLIMIT_AS, (limit, hard))
        from baseball_lab.experiments.match.pitch_game import modern_world
        from baseball_lab.cli import main
        def values(flag):
            for value in sys.argv[sys.argv.index(flag)+1:]:
                if value.startswith('--'):
                    break
                yield value

        leagues=set(values('--corpus-leagues'))
        years=set(map(int,values('--corpus-seasons')))
        inventory=json.loads((folder/'inventory.json').read_text())
        selected=[row for row in inventory['cohorts']
                  if row['league'] in leagues and row['season'] in years]
        if not 1<=len(selected)<=6:
            raise ValueError('학습 자료 범위를 확인하세요.')
        merged=None
        for row in selected:
            part=json.loads((folder/f"{row['league']}-{row['season']}.json").read_text())
            if merged is None:
                merged=part
            else:
                merged['contacts'].update(part['contacts'])
                for key,cohort in part['cohorts'].items():
                    if key in part['contacts'] or key not in merged['cohorts']:
                        merged['cohorts'][key]=cohort
        merged['_inventory']=inventory
        modern_world.public_subset=merged
        try:
            main(report_only=True)
        except MemoryError:
            print("학습 메모리 한도에 도달했습니다. 시즌을 줄여 다시 시도하세요.")
            sys.exit(75)
