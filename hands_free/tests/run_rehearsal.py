"""Exercise a temporary copy of the customer's job, using isolated test inputs only."""
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from enroll import launch_agent
from install import BUILD


def run():
    kit = BUILD / 'bundle'
    if not (kit / 'hands_free/start.py').is_file():
        raise RuntimeError('Prepare the offline bundle first.')
    domain = f'gui/{os.getuid()}'
    job = launch_agent(kit, 'local.ziggy.rehearsal.' + uuid.uuid4().hex)
    with tempfile.TemporaryDirectory(prefix='ziggy-rehearsal-') as temp:
        d = Path(temp)
        for file in ['rehearse.py', 'room.js']:
            shutil.copyfile(HERE / file, d / file)
        (d / 'testdata').mkdir()
        # Exit once before importing any application code. The installed job's
        # KeepAlive/ThrottleInterval must bring this standalone fixture back.
        (d / 'probe.py').write_text("""from pathlib import Path
import os,runpy
here = Path(__file__).parent
first = here / 'attempted'
if not first.exists():
    first.touch()
    os._exit(71)
print('PASS  macOS relaunched the software-only job',flush=True)
runpy.run_path(str(here/'rehearse.py'),run_name='__main__')
""")
        job['ProgramArguments'][-1:] = ['-u', str(d / 'probe.py'), str(d)]
        job.update(StandardOutPath=str(d / 'log'), StandardErrorPath=str(d / 'errors'))
        (d / 'fixture.plist').write_bytes(plistlib.dumps(job))
        subprocess.run(['launchctl','bootstrap',domain,str(d / 'fixture.plist')],check=True)
        try:
            previous = ''
            for _ in range(280):
                time.sleep(1)
                if not (d / 'log').exists():
                    continue
                log = (d / 'log').read_text()
                if log != previous:
                    print(log[len(previous):],end='',flush=True)
                    previous = log
                if 'PASS  clean shutdown' in log:
                    if 'PASS  macOS relaunched' not in log:
                        raise RuntimeError('No launchd restart')
                    return
                if (d / 'errors').exists() and 'Traceback' in (d / 'errors').read_text():
                    raise RuntimeError((d / 'errors').read_text()[-1200:])
            raise RuntimeError('Rehearsal timed out')
        finally:
            subprocess.run(['launchctl','bootout',domain+'/'+job['Label']],check=True)


if __name__ == '__main__':
    run()
