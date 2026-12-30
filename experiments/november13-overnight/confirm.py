"""Test the recorded regression misses, a smaller observer, and any preferred-pair recovery."""
import time
import campaign as c
from evidence import audit


def main(protocol, ranked):
    original = c.OUT / 'test-app.tar.gz'
    c.run.ARCHIVE = original
    c.run.continuous.make_feed = c.continuous_rgb.make_feed
    previous = c.read(c.OUT / 'historical-protocol.json')['clips']
    groups = dict(protocol['groups'], historical=previous)
    protocol = dict(protocol, groups=groups)
    for row in previous:
        if c.sha(c.BENCH / row['path']) != row['sha256']:
            raise ValueError('Historical source changed: ' + row['id'])
    from stress import run_sustained

    def continuous(pair):
        run_sustained(protocol,[pair])
        c.run.continuous.make_feed=c.continuous_rgb.make_feed

    # Include the fastest contender to detect all six repeated room falls.
    tests=[('omni','gemma12'),('gemma31','gemma12'),('cosmos','balanced')]
    for pair in tests:
        c.run_arm('historical', pair, protocol)

    candidate = ('gemma26', 'gptoss')
    trial = c.OUT / 'format-trial'
    if (trial / '-'.join(candidate) / 'report.json').exists():
        stats = audit('format-trial', candidate, 'screen')
        if stats['aligned_falls'] == stats['falls'] and stats['falls'] and not stats['missing']:
            c.run.ARCHIVE = trial / 'schema-trial.tar.gz'
            stage = 'format-validation'
            constrained = dict(protocol, groups=dict(groups, **{stage: groups['validation']}))
            c.run_arm(stage, candidate, constrained)
            # Test the recovered observer with a conversation model that handled help and reassurance.
            alt=('gemma26','balanced')
            if time.time() < protocol['deadline']-1500:
                c.run_arm(stage,alt,constrained)
                run_sustained(protocol,[alt],stage='format-stress',archive=trial/'schema-trial.tar.gz')
                c.run.continuous.make_feed=c.continuous_rgb.make_feed
    c.run.ARCHIVE=original
    # Test a smaller multimodal observer with a conversation model that passed the spoken cases.
    small=('gemma12','balanced')
    if time.time()<protocol['deadline']-930 and c.run_arm('screen',small,protocol):
        screening=audit('screen',small)
        if screening['aligned_falls']==screening['falls']:
            continuous(small)
            if time.time()<protocol['deadline']-1100:
                c.run_arm('validation',small,protocol)

    continuous(('gemma31','gemma12'))
    if time.time()<protocol['deadline']-1400:
        c.run_arm('extended',('gemma31','gemma12'),protocol)
    other=('gemma31','balanced')
    if time.time()<protocol['deadline']-1100 and c.run_arm('screen',other,protocol):
        if time.time()<protocol['deadline']-1100:
            if c.run_arm('validation',other,protocol):
                from stress import run_sustained
                run_sustained(protocol,[other])
    c.save(c.OUT / 'status.json', dict(stage='finished', when=time.time(), deadline=protocol['deadline']))
