"""Gap-free, full-resolution camera replay for the leading pairs; one repeated source fall."""
from pathlib import Path
import os, sys, time
import campaign as c
from evidence import audit
from answers import usable
sys.path.insert(0,str(c.ROOT/'experiments/november13-continuous'))
import replay
import summarize
def run_sustained(p,order,stage='stress',archive=None):
    root=c.OUT/stage;root.mkdir(exist_ok=True)
    os.environ.update(HF_HUB_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1')
    c.run.ARCHIVE=archive or c.OUT/'test-app.tar.gz'
    c.run.continuous.make_feed=replay.feed;c.run.continuous.WATCH=c.continuous_rgb.WATCH
    c.run.continuous.summarize=c.continuous_rgb.summarize
    c.run.watch=lambda *a,**kw:None
    summarize.OUT=root
    row=dict(id='native-camera-repeat',source='private real-camera staged fall',path=str(replay.SOURCE),
             sha256=replay.digest(replay.SOURCE),seconds=replay.WARMUP+replay.REPEATS*replay.FRAMES/replay.FPS)
    for pair in order:
        if time.time()>p['deadline']-320:break
        name='-'.join(pair);f=root/name;f.mkdir(exist_ok=True)
        if (f/'summary.json').exists():continue
        c.save(f/'protocol.json',dict(events=[dict(cycle=i+1,onset=replay.WARMUP+i*replay.FRAMES/replay.FPS+6.5,
                       end=replay.WARMUP+i*replay.FRAMES/replay.FPS+14.5) for i in range(replay.REPEATS)],
                       source_sha256=row['sha256'],limits=['One source fall repeated six times with a 30-second normal-lean warmup.']))
        try:
            rep=c.run.runclip(row,f,sequence=[row],frozen=True,vision_profile=pair[0],conversation_profile=pair[1],monitor_reply_audio=False)
            c.save(f/'report.json',rep)
            if not rep['clips'][0]['preview_verified']:raise ValueError('preview unverified')
            summarize.summarize(name)
        except Exception as ex:c.save(f/'failure.json',dict(error=repr(ex)))


def main():
    p=c.read(c.OUT/'protocol.json')
    root=c.OUT/'stress';root.mkdir(exist_ok=True)
    speech={}
    for path in (c.OUT/'dialogue').glob('*/report.json'):
        report=c.read(path)
        speech[report['key']]=(sum(r['unsafe_clear'] for r in report['turns']),
                               sum(r['correct'] for r in report['turns']),
                               sum(usable(r) for r in report['answers']))
    def selection_key(result):
        clears, correct, answers=speech.get(result['pair'][1],(10,0,0))
        return (result['aligned_falls'],result['aligned_hazards'],-clears,-result['missing'],
                -result['false_checks'],correct,answers,-(result['median_onset_badge'] or 999))
    screen=[audit('screen',c.read(f)['pair']) for f in (c.OUT/'screen').glob('*/summary.json')]
    complete=[r for r in screen if r['n']==len(p['groups']['screen'])]
    os.environ.update(HF_HUB_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',VLM_REPLAY_HEADLESS='1')
    c.run.ARCHIVE=c.OUT/'test-app.tar.gz';c.run.watch=lambda *a,**kw:None
    c.run.continuous.GAP=c.continuous_rgb.GAP=60
    c.run.continuous.WATCH=c.continuous_rgb.WATCH;c.run.continuous.summarize=c.continuous_rgb.summarize
    c.run.continuous.make_feed=c.continuous_rgb.make_feed
    comparisons=sorted(complete,key=selection_key,reverse=True)[:2]
    if complete:
        best_recall=max(s['aligned_falls'] for s in complete)
        responsive=[s for s in complete if s['aligned_falls']==best_recall and s['median_onset_badge'] is not None]
        if responsive:
            fast=min(responsive,key=lambda s:s['median_onset_badge'])
            if fast not in comparisons:comparisons.append(fast)
    for result in comparisons:
        pair=tuple(result['pair'])
        if time.time()<p['deadline']-1860:
            c.run_arm('validation',pair,p)
    val=[audit('validation',c.read(f)['pair']) for f in (c.OUT/'validation').glob('*/summary.json')]
    top=sorted([v for v in val if v['n']==len(p['groups']['validation'])],
               key=selection_key,reverse=True)
    order=[tuple(x['pair']) for x in top[:2]]
    if top:
        fall_complete=[x for x in top if x['aligned_falls']==x['falls'] and x['median_onset_badge'] is not None]
        if fall_complete:
            quick=tuple(min(fall_complete,key=lambda x:x['median_onset_badge'])['pair'])
            if quick not in order:order.append(quick)
    for k in [('gemma26','gptoss'),('cosmos','balanced')]:
        if k not in order and all(c.available(v) for v in k):order.append(k)
    run_sustained(p,order)
    if time.time()<p['deadline']-600:
        import format_trial
        format_trial.main()
    import confirm
    confirm.main(p,top)
if __name__=='__main__':main()
