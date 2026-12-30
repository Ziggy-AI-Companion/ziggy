"""Paired, local black-box observer comparison using the November 13 app."""
import fcntl
import json
import os
import random
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / 'results'
sys.path[:0] = [str(ROOT / 'live_fall_test'), str(ROOT / 'experiments/november13-cosmos')]
import run
import continuous_rgb
from evaluate import read, save, sha


def freeze():
    playlist = ROOT / 'experiments/november13-cosmos/results/frozen/playlist.json'
    previous = ROOT / 'experiments/november13-cosmos/results/cosmos-only-v4/frozen/quick-playlist.json'
    exclude = {r['id'] for r in read(previous)} | {'urfd-fall-14', 'ofsyn-sit_down-sit_down_el_169'}
    rows = [r for r in read(playlist) if r['id'] not in exclude]
    rng = random.Random(20261113)
    groups = [[], []]
    for source in ['URFD', 'GMDCSA24', 'OmniFall Synthetic']:
        for positive in (True, False):
            pool = sorted((r for r in rows if r['source'] == source and r['positive'] == positive),
                          key=lambda r: r['id'])
            for group, row in zip(groups, rng.sample(pool, 2)):
                group.append(row)
    for group in groups:
        rng.shuffle(group)
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    subprocess.run(['git', 'diff', '--quiet', 'HEAD', '--', 'vlm'], cwd=ROOT, check=True)
    archive = OUT / 'app.tar.gz'
    protocol = OUT / 'protocol.json'
    if not protocol.exists():
        subprocess.run(['git', 'archive', '--format=tar.gz', '-o', str(archive), commit, 'vlm'],
                       check=True, cwd=ROOT)
        save(protocol, dict(commit=commit, archive_sha256=sha(archive), groups=groups, seed=20261113,
                            gap_seconds=60, conversation='balanced', order=[['balanced','cosmos'], ['cosmos','balanced']]))
    frozen = read(protocol)
    if frozen['commit'] != commit or sha(archive) != frozen['archive_sha256']:
        raise ValueError('Frozen source mismatch')
    return frozen


def main():
    import mlx.core as mx
    assert mx.metal.is_available()
    OUT.mkdir(parents=True, exist_ok=True)
    lock = (ROOT / 'experiments/november13-continuous/results/gpu.lock').open('a+')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    protocol = freeze()
    os.environ.update(HF_HUB_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1', DO_NOT_TRACK='1')
    run.ARCHIVE = OUT / 'app.tar.gz'
    run.continuous.GAP = continuous_rgb.GAP = protocol['gap_seconds']
    run.continuous.make_feed = continuous_rgb.make_feed
    run.continuous.WATCH = continuous_rgb.WATCH
    run.continuous.summarize = continuous_rgb.summarize
    run.watch = lambda *args, **kwargs: None
    for i, group in enumerate(protocol['groups']):
        for observer in protocol['order'][i]:
            dest = OUT / observer / f'batch-{i}'
            dest.mkdir(parents=True, exist_ok=True)
            if (dest / 'report.json').exists():
                continue
            print(f'Observer {observer}, batch {i+1}, {len(group)} files', flush=True)
            report = run.runclip(group[0], dest, sequence=group, frozen=True, vision_profile=observer)
            if [c['id'] for c in report['clips']] != [r['id'] for r in group]:
                raise ValueError('Unexpected clip sequence')
            save(dest / 'report.json', report)
            print([(c['id'], c['outcome'], c['safety_errors']) for c in report['clips']], flush=True)


if __name__ == '__main__':
    main()
