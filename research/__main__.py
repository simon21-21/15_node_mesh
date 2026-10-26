from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description='Independent, file-only sensing research')
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('audit'); sub.add_parser('build-dataset'); sub.add_parser('verify')
    train = sub.add_parser('train')
    train.add_argument('--name', required=True); train.add_argument('--kind', choices=['active', 'gru'], default='active')
    train.add_argument('--seed', type=int, default=11); train.add_argument('--epochs', type=int, default=35)
    train.add_argument('--batch', type=int, default=64); train.add_argument('--device', default='auto')
    train.add_argument('--no-graph', action='store_true'); train.add_argument('--no-quality', action='store_true')
    train.add_argument('--no-quantize', action='store_true'); train.add_argument('--drop', type=float, default=.15)
    train.add_argument('--width', type=int, default=64)
    for command in ['evaluate', 'replay', 'faults']:
        p = sub.add_parser(command); p.add_argument('--device', default='auto')
    sub.add_parser('granulate'); sub.add_parser('discover'); sub.add_parser('report')
    prediction = sub.add_parser('predict')
    prediction.add_argument('--model', default='ensemble')
    prediction.add_argument('--end-frame', type=int)
    sub.add_parser('decode-latents')
    suite = sub.add_parser('run-suite')
    suite.add_argument('--workers', type=int, default=3); suite.add_argument('--epochs', type=int, default=35)
    suite.add_argument('--device', default='auto')
    args = parser.parse_args()
    from .common import ART, verify_protected
    if args.command == 'audit':
        from .dataset import audit
        print(json.dumps(audit(), ensure_ascii=False, indent=2))
    elif args.command == 'build-dataset':
        from .dataset import build
        info = build(); print(info['partition_counts'])
    elif args.command == 'verify':
        print(verify_protected())
    elif args.command == 'train':
        from .train import train
        train(args.name, args.kind, args.seed, args.epochs, args.batch, args.device,
              graph=not args.no_graph, quality=not args.no_quality, quantize=not args.no_quantize,
              drop=args.drop, width=args.width)
    elif args.command == 'evaluate':
        from .evaluate import evaluate
        evaluate(args.device)
    elif args.command == 'replay':
        from .replay import replay
        replay(args.device)
    elif args.command == 'faults':
        from .processing import fault_evaluation
        fault_evaluation(args.device)
        from .quality import fit_and_evaluate
        fit_and_evaluate()
    elif args.command == 'granulate':
        from .processing import codec_evaluation, latent_codec_evaluation
        codec_evaluation()
        if (ART / 'models' / 'active_seed11' / 'best.pt').exists():
            latent_codec_evaluation()
    elif args.command == 'discover':
        from .knowledge import discover
        discover()
    elif args.command == 'report':
        from .report import report
        report()
    elif args.command == 'predict':
        from .inference import predict
        payload = predict(args.model, args.end_frame)
        print('Wrote', ART / 'prediction.json', 'parameters=', len(payload['predictions']))
    elif args.command == 'decode-latents':
        from .inference import decode_latents
        print(decode_latents())
    elif args.command == 'run-suite':
        from concurrent.futures import ThreadPoolExecutor
        tasks = [('active_seed11', 'active', 11, []), ('active_seed23', 'active', 23, []),
                 ('active_seed37', 'active', 37, []), ('gru_seed11', 'gru', 11, []),
                 ('ablation_no_graph', 'active', 11, ['--no-graph']),
                 ('ablation_no_quality', 'active', 11, ['--no-quality']),
                 ('ablation_no_quantize', 'active', 11, ['--no-quantize'])]
        logdir = ART / 'logs'; logdir.mkdir(exist_ok=True)
        def run(task):
            name, kind, seed, extra = task
            cmd = [sys.executable, '-m', 'research', 'train', '--name', name,
                   '--kind', kind, '--seed', str(seed), '--epochs', str(args.epochs), '--device', args.device] + extra
            env = dict(os.environ, PYTHONUNBUFFERED='1', OMP_NUM_THREADS='2', MKL_NUM_THREADS='2')
            with (logdir / f'{name}.log').open('w', encoding='utf-8') as log:
                result = subprocess.run(cmd, cwd=Path(__file__).resolve().parent.parent,
                                        stdout=log, stderr=subprocess.STDOUT, env=env)
            print(name, 'exit=', result.returncode, flush=True)
            if result.returncode:
                raise RuntimeError(f'{name} failed: {logdir / (name + ".log")}')
        workers = max(1, min(args.workers, 4))
        with ThreadPoolExecutor(workers) as executor:
            list(executor.map(run, tasks))


if __name__ == '__main__':
    main()
