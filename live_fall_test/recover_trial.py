"""Recover only a positively identified, stalled replay, never an ordinary app."""
import os,signal,subprocess,time
from pathlib import Path
D=Path(__file__).resolve().parent
def owners():
    r=subprocess.run(['/usr/sbin/lsof','-t',str(D/'background-state/trial.lock')],capture_output=True,text=True)
    return {int(x) for x in r.stdout.split() if x.isdigit()}
def candidate(pid):
    r=subprocess.run(['/usr/sbin/lsof','-a','-p',str(pid),'-Fn'],text=True,capture_output=True)
    paths={x[1:] for x in r.stdout.splitlines() if x.startswith('n')}
    if str(D/'background-state/trial.lock') not in paths:return None
    for log in (D/'results').glob('*/server.log'):
        trace=log.parent/'evidence/reviews.jsonl'
        if str(log) not in paths or str(log.parent/'chrome.log') not in paths or not trace.is_file():continue
        if (log.parent/'report.json').exists():continue
        if time.time()-max(trace.stat().st_mtime,log.stat().st_mtime)>600:return log.parent
    return None
def main():
    pids=owners()
    if len(pids)!=1:return
    pid=pids.pop();run=candidate(pid)
    if run is None:return
    if owners()!={pid} or candidate(pid)!=run:return
    print(f'Stopping stalled replay {run.name} (PID {pid}); preserving its logs.',flush=True)
    os.kill(pid,signal.SIGINT)
    if owners()=={pid} and candidate(pid)==run:
        os.kill(pid,signal.SIGCONT)  # a suspended Python runner must resume to unwind
    for _ in range(50):
        if pid not in owners():return
        time.sleep(.25)
    raise SystemExit('The old replay did not release its slot. In its Terminal, foreground the job and press Control-C.')
if __name__=='__main__':main()
