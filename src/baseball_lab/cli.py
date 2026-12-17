"""Evidence-first CLI. Production paths never fall back to synthetic models."""
import argparse
import csv
import os
from datetime import datetime
from pathlib import Path

from baseball_lab.data.lineage import RawSource, utc_now, content_hash
from baseball_lab.experiments.registry import REPOSITORY_ROOT


def main(*, report_only=False):
    for name in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS'):
        os.environ.setdefault(name,'1')
    if os.name=='posix':os.umask(0o077)
    parser=argparse.ArgumentParser(description='야구 AI 연구실 · 실제 데이터와 실행 근거로 관찰하는 E01')
    parser.add_argument('--mode',choices=('prepare','audit','fit','inspect','train','replay','baseline','web','run','scoring','inning','whole_game','pitch_game','simulate'),default='web')
    parser.add_argument('--port',type=int,default=8765,help='웹 연구실 포트')
    parser.add_argument('--authorization-reference',help='자동 수집에 별도로 허용받은 근거 (기본은 수동 내보내기)')
    parser.add_argument('--data-dir',type=Path,default=REPOSITORY_ROOT/'data/local/statcast')
    parser.add_argument('--model',type=Path,help='실제 데이터로 보정·독립 검증한 model.json')
    parser.add_argument('--start');parser.add_argument('--end')
    parser.add_argument('--collected-window',action='store_true',help='확보한 여러 시즌의 실제 플레이로 학습')
    parser.add_argument('--legacy-corpus',action='store_true',help='이전 다리그 원천 연구 재현 경로')
    parser.add_argument('--pitch-corpus',action='store_true',help='정규화한 다중 리그·연도 투구 자료로 학습')
    parser.add_argument('--corpus-leagues',nargs='+',choices=('MLB','KBO','NPB'))
    parser.add_argument('--corpus-seasons',nargs='+',type=int)
    parser.add_argument('--league-mixture',help='이닝 학습의 리그 환경 비중 JSON. 예: {"MLB":1,"KBO":1,"NPB":1}')
    parser.add_argument('--train-before',default='2024-05-04');parser.add_argument('--test-from',default='2024-05-05')
    parser.add_argument('--usage-note',default='Local exploratory research; terms not independently verified by software; no redistribution grant')
    parser.add_argument('--csv',type=Path,action='append',help='사용자가 공식 사이트에서 내보낸 원본 CSV')
    parser.add_argument('--source-url',help='수동 내보내기의 공식 원천 HTTPS URL')
    parser.add_argument('--acquired-at',help='원본 획득 시각 ISO-8601')
    parser.add_argument('--episodes',type=int,default=600,help='학습 타석 수; 경기 수가 아님')
    parser.add_argument('--seed',type=int,default=20261104)
    parser.add_argument('--seeds',help='득점 상황 연구의 여러 재현 번호. 예: 41,42,43')
    parser.add_argument('--evaluate-every',type=int)
    parser.add_argument('--evaluation-n',type=int,default=100,help='상대별 평가 타석 수')
    parser.add_argument('--min-support',type=int,default=10)
    parser.add_argument('--checkpoint',type=Path)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--open',action='store_true',help='한국어 관찰실을 브라우저로 열기')
    parser.add_argument('--list',action='store_true')
    parser.add_argument('--observation-source',choices=('model','observed'),default='model')
    parser.add_argument('--outs',type=int,default=0)
    parser.add_argument('--bases',type=int,default=1)
    parser.add_argument('--policy-style',choices=('basic','random'),default='basic')
    args=parser.parse_args()
    args.start=args.start or ('2024-03-20' if args.mode in ('scoring','inning','whole_game','pitch_game','simulate') else '2024-05-01')
    args.end=args.end or ('2024-09-30' if args.mode in ('scoring','inning','whole_game','pitch_game','simulate') else '2024-05-06')
    args.evaluate_every=args.evaluate_every or (max(1,args.episodes//4) if args.pitch_corpus else max(200,args.episodes//3) if args.mode in ('scoring','inning','whole_game','pitch_game') else 200)
    if args.list:
        print('E01 · 실제 경기 기록으로 득점·실점 방어를 배우는 상황 실험. 웹에서 AI 학습 시작을 누르세요. 전체 경기 승리 학습과 별도 한 이닝 연구를 선택할 수 있습니다.')
        return
    if args.mode=='web':
        if not 0<=args.port<=65535:parser.error('포트는 0~65535 사이의 정수로 입력하세요.')
        from baseball_lab.web.server import serve
        try: serve(REPOSITORY_ROOT,args.port,args.open)
        except OSError as exc: parser.exit(2,f'연구실을 열지 못했어요: {exc}. --port 8766 등 다른 번호를 사용하세요.\n')
        return
    output=args.output or REPOSITORY_ROOT/'outputs/E01'/('research_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    model_path=args.model or args.data_dir/'model.json'
    try:
        mixture=None
        if args.league_mixture:
            import json
            from baseball_lab.experiments.match.team_win.mixed import validate
            if args.mode!='inning':raise ValueError('리그 혼합은 이닝 총득점 학습에서 선택하세요.')
            try:mixture=validate(REPOSITORY_ROOT,json.loads(args.league_mixture))
            except json.JSONDecodeError:raise ValueError('리그 비중 JSON을 확인하세요.') from None
            args.collected_window=True
        if args.pitch_corpus and args.mode!='pitch_game':raise ValueError('공통 투구 자료는 매 공의 행동 학습에서 사용합니다.')
        if args.mode in ('scoring','inning','whole_game','pitch_game','simulate') and not args.pitch_corpus:
            from baseball_lab.data.retrosheet_releases import validate_period
            minimum=1 if args.mode=='simulate' and args.observation_source=='observed' else 3
            if args.collected_window:
                from baseball_lab.data.training_window import validate_window
                args.start,args.end=validate_window(REPOSITORY_ROOT,args.start,args.end)
            else:args.start,args.end=validate_period(args.start,args.end,min_days=minimum)
        from baseball_lab.data.statcast import acquire,audit,manual_source,load_dataset
        from baseball_lab.outcome.empirical import fit,load_model
        from baseball_lab.tracking.evidence_report import write_report
        if args.mode=='simulate':
            from baseball_lab.data.catalog import DatasetCatalog
            from baseball_lab.simulation.scoring import observe
            if args.collected_window:
                from baseball_lab.data.training_window import acquire as acquire_window
                dataset=acquire_window(REPOSITORY_ROOT,args.start,args.end)
            else:dataset=DatasetCatalog(REPOSITORY_ROOT).ensure('match',datetime.fromisoformat(args.start).year)
            observe(dataset,args.start,args.end,output,seed=args.seed,outs=args.outs,bases=args.bases,source=args.observation_source,style=args.policy_style)
            print('관찰 완료 · 정책 학습 없이 실제 기록 또는 모델 전이를 재생합니다.',flush=True)
        elif args.mode=='pitch_game':
            from baseball_lab.data.training_window import sources,validate_window
            from baseball_lab.data.memory_source import acquire as acquire_pitches
            from baseball_lab.experiments.match.pitch_game.research import train
            from baseball_lab.experiments.match.team_win.training import Config
            world=None
            if args.pitch_corpus:
                if args.legacy_corpus:
                    from baseball_lab.experiments.match.pitch_game.corpus_world import CorpusWorld,ASSET_SHA256
                else:
                    from baseball_lab.experiments.match.pitch_game.modern_world import ModernWorld as CorpusWorld,ASSET_SHA256
                print('단계 1 · 선택한 리그·연도의 투구와 진루 기록으로 경기 환경을 만듭니다.',flush=True)
                world=CorpusWorld(args.corpus_leagues,args.corpus_seasons)
                dataset={'manifest':{'schema':'multileague-pitch-contact-counts-v3','source_status':'REAL_OBSERVED','asset_sha256':ASSET_SHA256,
                    'contact_asset_sha256':world.evidence['contact_asset_sha256'],
                    'dataset_id':content_hash({'asset_sha256':ASSET_SHA256,'contact_asset_sha256':world.evidence['contact_asset_sha256'],'selected_cohorts':sorted(world.cohorts)}),
                    'selected_cohorts':list(world.cohorts),'source_sha256':[s['signature'] for s in world.evidence['sources']],
                    'credit':[s['credit'] for s in world.evidence['sources']]}}
            else:
                validate_window(REPOSITORY_ROOT,args.start,args.end)
                dataset=acquire_pitches(REPOSITORY_ROOT,args.start,args.end,sources(REPOSITORY_ROOT),pitch_actions=True)
            print('단계 2 · 실제 기록으로 검사한 경기 환경에서 '+('통합 AI가 양쪽 역할의 경험을 함께 학습합니다.' if getattr(world,'shared_learning',False) else '두 팀이 승리를 목표로 학습합니다.'),flush=True)
            seeds=tuple(int(s) for s in args.seeds.split(',')) if args.seeds else (args.seed,args.seed+1,args.seed+2)
            train(dataset,args.start,args.end,output,Config(args.episodes,seeds,args.evaluate_every,args.evaluation_n),world=world,report_only=report_only)
        elif args.mode=='whole_game':
            from baseball_lab.data.training_window import sources,validate_window
            from baseball_lab.data.memory_source import acquire as acquire_game
            from baseball_lab.experiments.match.full_game.research import train
            from baseball_lab.experiments.match.team_win.training import Config
            validate_window(REPOSITORY_ROOT,args.start,args.end)
            dataset=acquire_game(REPOSITORY_ROOT,args.start,args.end,sources(REPOSITORY_ROOT),game_actions=True)
            print('단계 2 · 경기 전체의 승패를 목표로 학습합니다.',flush=True)
            seeds=tuple(int(s) for s in args.seeds.split(',')) if args.seeds else (args.seed,args.seed+1,args.seed+2)
            train(dataset,args.start,args.end,output,Config(args.episodes,seeds,args.evaluate_every,args.evaluation_n))
        elif args.mode in ('scoring','inning'):
            from baseball_lab.data.catalog import DatasetCatalog
            from baseball_lab.r1.training import train,Config
            seeds=tuple(int(s.strip()) for s in args.seeds.split(',')) if args.seeds else (args.seed,args.seed+1,args.seed+2)
            config=Config(args.episodes,seeds,args.evaluate_every,args.evaluation_n)
            config.validate()
            if args.collected_window:
                from baseball_lab.data.training_window import acquire as acquire_window
                dataset=acquire_window(REPOSITORY_ROOT,args.start,args.end)
            else:dataset=DatasetCatalog(REPOSITORY_ROOT).ensure('match',datetime.fromisoformat(args.start).year)
            print('단계 2 · 학습용 기록과 평가용 기록을 나누고, 사용할 야구 상황을 확인합니다.',flush=True)
            if args.mode=='inning':
                from baseball_lab.experiments.match.team_win.half_inning import train,completion_aligned
                from baseball_lab.matchup.outcome_details import index
                if args.collected_window:
                    evidence={'source_sha256':dataset['manifest']['source_sha256'],
                        'reason':'수집한 실제 경기의 완결된 1~8회 주자·아웃 전이를 사용합니다. 구종·구속·위치·피치아웃 빈도는 이 연결에서 추정하지 않습니다.',
                        'selected_seasons':dataset['manifest']['selected_seasons'],'mixture_policy':dataset['manifest']['mixture_policy']}
                else:
                    details=index(REPOSITORY_ROOT,datetime.fromisoformat(args.start).year)
                    dataset=completion_aligned(dataset,details['game_completion_dates'])
                    codes=details['pitch_codes'];evidence={'source_sha256':details['source_sha256'],
                        'completed_pa_n':details['pa_n'],'pitchout':codes.get('P',0),
                        'swing_on_pitchout':sum(codes.get(k,0) for k in 'QRY')}
                    evidence['reason']=f"실제 {details['pa_n']:,}타석에서 피치아웃 P {evidence['pitchout']}개, 이에 대한 스윙·접촉 Q/R/Y {evidence['swing_on_pitchout']}개입니다. 현재 원천에는 구종·구속·위치가 없고, 피치아웃에 스윙했을 때의 결과 표본도 부족합니다. 던지지 않은 공의 결과를 만들어내지 않고, 실제로 확인 가능한 아웃·주자 전이와 번트·고의볼넷 선택으로 총득점을 학습합니다."
                print('단계 3 · 공격 AI는 더 많이 득점하고, 수비 AI는 실점을 줄이도록 연습합니다.',flush=True)
                if mixture:
                    from baseball_lab.experiments.match.team_win.mixed import train as train_mixed
                    train_mixed(REPOSITORY_ROOT,dataset,args.start,args.end,output,config,mixture)
                else:train(dataset,args.start,args.end,output,config,evidence=evidence)
            else:
                print('단계 3 · 공격 AI는 한 점을 내고, 수비 AI는 득점을 막도록 연습합니다.',flush=True)
                train(dataset,args.start,args.end,output,config)
        elif args.mode=='run':
            from baseball_lab.research.pipeline import Plan,run
            run(Plan(args.start,args.end),args.data_dir,output,episodes=args.episodes,seed=args.seed,authorization_reference=args.authorization_reference)
        elif args.mode=='prepare':
            acquisition=acquire(args.start,args.end,args.data_dir/'raw',usage_note=args.usage_note,authorization_reference=args.authorization_reference)
            sources=[RawSource(**s) for s in acquisition['sources']]
            dataset=audit(sources,args.data_dir)
            model=fit(args.data_dir/'dataset.json',args.data_dir,train_before=args.train_before,test_from=args.test_from,min_support=args.min_support)
            write_report(output,dataset=dataset,model=model)
            print(f"자료 {dataset['manifest']['used_rows']}구 / 연구 적격: {model['validation']['research_ready']}")
            print(f'모델: {args.data_dir/"model.json"}')
            if not model['validation']['research_ready']:
                print('연구 실행 보류: '+str(model['validation']['eligibility_issues']))
        elif args.mode=='audit':
            if not args.csv or not args.source_url or not args.acquired_at:
                parser.error('--csv, --source-url, --acquired-at를 지정하세요.')
            sources=[manual_source(p,args.source_url,args.usage_note,args.acquired_at) for p in args.csv]
            dataset=audit(sources,args.data_dir)
            write_report(output,dataset=dataset)
            print(f"실제 내보내기 자료 감사 완료: 사용 {dataset['manifest']['used_rows']}구. fit 단계가 필요합니다.")
        elif args.mode=='fit':
            model=fit(args.data_dir/'dataset.json',args.data_dir,train_before=args.train_before,test_from=args.test_from,min_support=args.min_support)
            dataset=load_dataset(args.data_dir/'dataset.json')
            write_report(output,dataset=dataset,model=model)
            print(f"보정·독립 검증 완료. 연구 적격: {model['validation']['research_ready']}")
        elif args.mode in ('inspect','baseline'):
            model,dataset=load_model(model_path)
            write_report(output,dataset=dataset,model=model.artifact)
            print('실제 자료·보정 검증 화면입니다. AI 학습은 실행하지 않았습니다.')
        elif args.mode=='replay':
            if not args.checkpoint: parser.error('--mode replay에는 --checkpoint가 필요합니다.')
            from baseball_lab.research.replay import replay
            replay(args.checkpoint,model_path,output,seed=args.seed)
        else:
            if args.checkpoint: parser.error('저장 모델 재평가는 --mode replay를 사용하세요.')
            if not model_path.exists():
                raise FileNotFoundError('실데이터·보정 모델이 없습니다. 먼저 python scripts/quickstart.py --mode prepare --open 을 실행하세요. 공식 CSV 수동 내보내기도 audit로 가져올 수 있습니다.')
            from baseball_lab.research.training import ResearchConfig,train
            config=ResearchConfig(args.episodes,args.seed,args.evaluate_every,args.evaluation_n)
            train(config,model_path,output)
        print(f'관찰실: {(output/"report.html").resolve()}')
        if args.open:
            import webbrowser
            webbrowser.open((output/'report.html').resolve().as_uri())
    except (OSError,ValueError,KeyError,TypeError,RuntimeError,ImportError,csv.Error) as exc:
        message=str(exc)
        if 'Isolated observed intentional walks' in message:
            message='일부 고의볼넷 장면의 주자 이동이 규칙 검사와 맞지 않아 중단했습니다. 실행 로그에서 해당 시즌을 확인하세요.'
        failure={'status':'DATA_OR_VALIDATION_REQUIRED','observed_at':utc_now(),'error':message,
                 'research_executed':False,'synthetic_fallback':False}
        # Keep previous successful runs intact if the chosen directory already has evidence.
        if not output.exists() or not any(output.iterdir()):
            from baseball_lab.tracking.evidence_report import write_report
            write_report(output,failure=failure)
            print('학습을 마치지 못했습니다. 연결·검사 기록을 남겼습니다. 웹 화면에서 같은 설정으로 재시도할 수 있습니다.')
            if args.open:
                import webbrowser
                webbrowser.open((output/'report.html').resolve().as_uri())
        parser.exit(2,f'실행을 마치지 못했습니다: {message}\n')
