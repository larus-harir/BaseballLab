"""Prepare immutable per-season inputs once, outside the web server's heap."""
import json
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
    folder=Path(sys.argv.pop(1))
    if sys.argv[1:]==['players']:
        players(folder)
    elif len(sys.argv)==1:
        prepare(folder)
    else:
        from baseball_lab.experiments.match.pitch_game import modern_world
        from baseball_lab.cli import main
        league=sys.argv[sys.argv.index('--corpus-leagues')+1]
        year=int(sys.argv[sys.argv.index('--corpus-seasons')+1])
        if league not in ('MLB','KBO','NPB'):
            raise ValueError('리그를 확인하세요.')
        modern_world.public_subset=json.loads((folder/f'{league}-{year}.json').read_text())
        modern_world.public_subset['_inventory']=json.loads((folder/'inventory.json').read_text())
        main()
