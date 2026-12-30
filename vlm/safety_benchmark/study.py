"""One Terminal entry point; preparation then resumable GPU evaluation."""
import fcntl,json,subprocess,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parent

def main():
    lock=(ROOT/'manifests/study.lock').open('w');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    # Earlier chat-started downloads may still own these partial files. Never
    # race them or overwrite their in-progress output. Bound the wait.
    for name in ['gmdcsa24.zip','dfire.zip','bus-violence.zip','omnifall-synthetic_av1.tar']:
        p=ROOT/'data'/name;part=p.with_suffix(p.suffix+'.part');deadline=time.monotonic()+7200
        while part.exists() and not p.exists():
            print('Waiting for current download:',name,round(part.stat().st_size/1024**2),'MiB',flush=True)
            if time.monotonic()>deadline:raise RuntimeError('Download wait expired. Preserve partial files and check download logs.')
            time.sleep(30)
    if not (ROOT/'manifests/expanded_candidates.json').exists():
        subprocess.run([sys.executable,str(ROOT/'prepare_expanded.py')],check=True,cwd=ROOT)
    subprocess.run([sys.executable,str(ROOT/'run_expanded.py')],check=True,cwd=ROOT)
    subprocess.run([sys.executable,str(ROOT/'cleanup_inventory.py')],check=True,cwd=ROOT)
    print('Exploratory run finished. Technical report and Medium draft are in results_expanded. ChatGPT evidence review and continuous replay remain pending.',flush=True)

if __name__=='__main__':main()
