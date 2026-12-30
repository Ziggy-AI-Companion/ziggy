"""Resume interrupted campaign batches, then verify the finalists in uninterrupted footage."""
import fcntl,subprocess,sys,time,os
import campaign as c

def main():
    p=c.read(c.OUT/'protocol.json');deadline=p['deadline']
    lock=(c.OUT/'supervisor.lock').open('a+');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    retries=0
    while time.time()<deadline-270:
        state=c.read(c.OUT/'status.json')
        if state.get('stage')=='finished':break
        try:
            os.kill(state['pid'],0)
        except (OSError,KeyError):
            if retries>=2:break
            retries+=1
            with (c.OUT/'campaign.log').open('a') as f:
                subprocess.run([sys.executable,'-Bu',str(c.HERE/'campaign.py')],stdout=f,stderr=f)
        time.sleep(30)
    while time.time()<deadline-300 and not (c.OUT/'followup-status.json').exists():
        if (c.OUT/'followup.log').is_file() and 'Traceback' in (c.OUT/'followup.log').read_text():break
        time.sleep(20)
    if time.time()<deadline-300:
        gpu=(c.ROOT/'experiments/november13-continuous/results/gpu.lock').open('a+')
        try:
            fcntl.flock(gpu,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with (c.OUT/'stress.log').open('a') as f:
                subprocess.run([sys.executable,'-Bu',str(c.HERE/'stress.py')],stdout=f,stderr=f,
                               timeout=max(1,int(deadline-time.time())))
        except (BlockingIOError,subprocess.TimeoutExpired):pass
    c.save(c.OUT/'stress-status.json',dict(stage='finished',at=time.time()))
if __name__=='__main__':main()
