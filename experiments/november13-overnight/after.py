"""Finish independent speech checks and the gap-free stress replay with time remaining."""
import json, os, subprocess, sys, time, fcntl
from pathlib import Path
import campaign as c
from evidence import audit
ROOT,OUT,HERE=c.ROOT,c.OUT,c.HERE
def main():
    deadline=c.read(OUT/'protocol.json')['deadline']
    while time.time()<deadline and c.read(OUT/'status.json').get('stage')!='finished':
        time.sleep(15)
    lock=(ROOT/'experiments/november13-continuous/results/gpu.lock').open('a+')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    scores={}
    for stage in ['screen','validation','extended']:
        scores[stage]=[audit(stage,c.read(p)['pair']) for p in sorted((OUT/stage).glob('*/summary.json'))]
    c.save(OUT/'audited-results.json',scores)
    for k in ['gptoss','gemma12','muse','balanced']:
        if time.time()>deadline-150 or not c.available(k):continue
        dest=OUT/'dialogue'/k
        dest.mkdir(parents=True,exist_ok=True)
        if (dest/'report.json').exists():continue
        with (dest/'output.log').open('w') as log:
            try:
                process=subprocess.run([sys.executable,'-Bu',str(HERE/'dialogue.py'),k],stdout=log,stderr=log,timeout=min(420,int(deadline-time.time())))
                if process.returncode:c.save(dest/'failure.json',dict(code=process.returncode))
            except subprocess.TimeoutExpired:c.save(dest/'failure.json',dict(timeout=True))
    c.save(OUT/'followup-status.json',dict(stage='dialogue-done',when=time.time()))
if __name__=='__main__':main()
