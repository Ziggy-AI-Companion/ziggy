"""Use remaining time to verify the fast, structured observer on the historical failures."""
import fcntl
import os
import time
import campaign as c


def main():
    protocol=c.read(c.OUT/'protocol.json')
    deadline=protocol['deadline']
    sentinel=c.OUT/'stress-status.json'
    while not sentinel.exists() and time.time()<deadline-400:
        time.sleep(10)
    if not sentinel.exists() or time.time()>deadline-400:
        return
    with (c.ROOT/'experiments/november13-continuous/results/gpu.lock').open('a+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        os.environ.update(HF_HUB_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',VLM_REPLAY_HEADLESS='1')
        c.run.ARCHIVE=c.OUT/'format-trial/schema-trial.tar.gz'
        c.run.continuous.GAP=c.continuous_rgb.GAP=60
        c.run.continuous.make_feed=c.continuous_rgb.make_feed
        c.run.continuous.WATCH=c.continuous_rgb.WATCH
        c.run.continuous.summarize=c.continuous_rgb.summarize
        c.run.watch=lambda *a,**kw:None
        rows=c.read(c.OUT/'historical-protocol.json')['clips']
        stage='format-historical'
        protocol=dict(protocol,groups=dict(protocol['groups'],historical=rows,**{stage:rows}))
        # Prioritize a run of the small observer confirmed on the mixed safety screen.
        c.run.ARCHIVE=c.OUT/'test-app.tar.gz'
        c.run_arm('historical',('gemma12','balanced'),protocol)
        c.run.ARCHIVE=c.OUT/'format-trial/schema-trial.tar.gz'
        c.run_arm(stage,('gemma26','balanced'),protocol)
        c.save(c.OUT/'status.json',dict(stage='finished',when=time.time(),deadline=deadline))
        print('Finished historical confirmation.',flush=True)

if __name__=='__main__':main()
