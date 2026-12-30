"""Native-resolution continuous replay of an existing, user-controlled local clip.
Six repetitions are six opportunities of ONE source fall, not six independent cases.
"""
import argparse,fcntl,hashlib,json,os,shutil,subprocess,sys,tarfile,time
from pathlib import Path
import cv2

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
OUT=HERE/'results'
SOURCE=ROOT/'live_observation/recordings/20261113-124333-76b7df/camera.webm'
FRAMES=682
FPS=30
WARMUP=30
REPEATS=6
TAIL=60

def save(p,d):p.write_text(json.dumps(d,indent=2))
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def feed(rows,base,path):
    assert digest(SOURCE)==rows[0]['sha256']
    cap=cv2.VideoCapture(str(SOURCE));frames=[]
    while True:
        ok,frame=cap.read()
        if not ok:break
        assert frame.shape[:2]==(720,1280)
        frames.append(cv2.cvtColor(frame,cv2.COLOR_BGR2YUV_I420).tobytes())
    cap.release();assert len(frames)==FRAMES
    required=(2+WARMUP+REPEATS*FRAMES/FPS+TAIL)*FPS*(1280*720*1.5+6)
    assert shutil.disk_usage('/tmp').free>required+15e9,'Not enough bounded replay disk space'
    with path.open('xb') as f:
        f.write(b'YUV4MPEG2 W1280 H720 F30:1 Ip A1:1 C420\n')
        def put(x):f.write(b'FRAME\n');f.write(x)
        def gray(luma,n):
            raw=bytes([luma])*(1280*720)+bytes([128])*(1280*720//2)
            for _ in range(n):put(raw)
        gray(32,60)
        # A visible normal close-lean sequence, not a blank backlog-draining gap.
        for i in range(WARMUP*FPS):put(frames[-90+i%90])
        for _ in range(REPEATS):
            for x in frames:put(x)
        gray(200,TAIL*FPS)
    return 2+WARMUP+REPEATS*FRAMES/FPS+TAIL


def freeze(label):
    archive=OUT/(label+'.tar.gz');assert not archive.exists(),'Use a new revision label'
    paths=subprocess.check_output(['git','ls-files','vlm'],cwd=ROOT,text=True).splitlines()
    paths=[p for p in paths if (ROOT/p).is_file() and not (ROOT/p).is_symlink()]
    with tarfile.open(archive,'w:gz') as tar:
        for p in paths:tar.add(ROOT/p,arcname=p,recursive=False)
    save(OUT/(label+'-sources.json'),{p:digest(ROOT/p) for p in paths})


def main():
    parser=argparse.ArgumentParser();parser.add_argument('arm');parser.add_argument('--freeze',action='store_true');args=parser.parse_args()
    OUT.mkdir(exist_ok=True);lock=(OUT/'gpu.lock').open('a+')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    if args.freeze:freeze(args.arm);return
    archive=OUT/(args.arm+'.tar.gz');assert archive.is_file()
    folder=OUT/args.arm;folder.mkdir(exist_ok=True);assert not (folder/'report.json').exists(),'Already completed'
    os.environ.update(HF_HUB_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',DO_NOT_TRACK='1')
    import mlx.core as mx
    assert mx.metal.is_available(),'Metal unavailable'
    sys.path.insert(0,str(ROOT/'live_fall_test'));import run
    run.APP=ROOT/'vlm';run.ARCHIVE=archive;run.continuous.make_feed=feed
    row={'id':'continuous-native-room','path':str(SOURCE),'sha256':digest(SOURCE),'frames':WARMUP*FPS+REPEATS*FRAMES,'fps':FPS,'seconds':WARMUP+REPEATS*FRAMES/FPS,'positive':True}
    protocol={'source_sha256':digest(SOURCE),'archive_sha256':digest(archive),'warmup_seconds':WARMUP,'cycles':REPEATS,'source_cases':1,'seconds':row['seconds'],'camera':[1280,720],'safety_image':[960,540],
              'events':[{'cycle':i+1,'onset':WARMUP+i*FRAMES/FPS+6.5,'end':WARMUP+i*FRAMES/FPS+14.5} for i in range(REPEATS)],
              'limits':['One recorded staged fall repeated six times; not independent accuracy observations.','Warmup repeats three seconds of normal close leaning; edits are artificial.','No neutral gaps within the test stream. Gray lead/tail are excluded from sustained-lag measurements.','Spoken reassurance is prerecorded test speech played through the normal browser microphone path.']}
    save(folder/'protocol.json',protocol)
    def watch(clip,stage,**data):save(OUT/'status.json',{'pid':os.getpid(),'arm':args.arm,'state':stage,'clip':clip,'updated':time.time()})
    run.watch=watch
    try:
        report=run.runclip(row,folder,sequence=[row],frozen=True)
        save(folder/'report.json',report)
        if not report['clips'][0]['preview_verified']:raise RuntimeError('Live preview timing invalid')
        save(OUT/'status.json',{'arm':args.arm,'state':'complete','updated':time.time()})
        print(json.dumps({'arm':args.arm,'preview_verified':True,'incidents':len([e for e in report['incident_events'] if e['event']=='incident']),'spoken_loops':len(report['spoken_loops'])}),flush=True)
    except BaseException as e:
        save(OUT/'status.json',{'arm':args.arm,'state':'interrupted','error':repr(e),'updated':time.time()});raise

if __name__=='__main__':main()
