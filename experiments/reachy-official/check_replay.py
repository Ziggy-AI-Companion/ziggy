"""Play labeled local URFD RGB exports through Native Ziggy without a robot or audio.
Run with the project's vlm/.venv/bin/python. Each replay uses its own private test directory.
"""
import argparse
import json
from pathlib import Path
import queue
import statistics
import sys
import tempfile
import threading
import time

from services import observer, write

sys.path.append(str(Path(__file__).resolve().parents[1]/'reachy-bringup'))
from evaluate_falls import samples


def bedroom_samples(path):
    """GMDCSA-24 is a regular single RGB stream. Keep the whole view."""
    import base64
    import cv2
    video=cv2.VideoCapture(str(path))
    try:
        fps=video.get(cv2.CAP_PROP_FPS)
        if fps<=0:
            raise ValueError(path)
        i=0
        while True:
            ok,image=video.read()
            if not ok: break
            if i%max(1,round(fps/2))==0:
                if image.shape[1]>1280:
                    image=cv2.resize(image,(1280,round(image.shape[0]*1280/image.shape[1])))
                ok,jpeg=cv2.imencode('.jpg',image,[cv2.IMWRITE_JPEG_QUALITY,86])
                if not ok: raise ValueError(path)
                yield i/fps,'data:image/jpeg;base64,'+base64.b64encode(jpeg).decode()
            i+=1
    finally:
        video.release()


def replay(folder, numbers, hold, report, repeat_fall=False, bedroom=False):
    rows = []
    with tempfile.TemporaryDirectory(prefix='ziggy-silent-') as tmp, observer(tmp) as (link, stream):
        events = queue.SimpleQueue()
        def listen():
            for line in stream:
                events.put(json.loads(line))
            events.put(dict(kind='disconnect'))
        threading.Thread(target=listen, daemon=True).start()
        scenarios = {1:[1,2,3,4],2:[3,12,16],3:[3,8,9],4:[8,10,15,16]}
        for n in (scenarios if bedroom else numbers):
            for kind in (scenarios[n] if bedroom else ('fall',) if repeat_fall else ('fall','adl')):
                if bedroom:
                    name=f'Subject {n}/ADL/{kind:02d}.mp4'
                    data=list(bedroom_samples(folder/name))
                else:
                    name=f'{kind}-{n:02d}-cam0.mp4'
                    data=list(samples(folder/name))
                row=dict(file=name, times=[], windows=[], answers=0)
                details = {}
                def process(evt):
                    if evt['kind'] in ('review_error','disconnect'):
                        raise RuntimeError(evt['kind'])
                    if evt['kind']=='incident' and evt['state']=='resolved':
                        row['answers']+=1
                    if evt['kind']=='prompt' and not evt.get('reminder'):
                        row['times'].append(round(time.monotonic()-start,2))
                        write(link, kind='delivered',id=evt['id'],incident=evt['incident'],reminder=False)
                        write(link, kind='spoken',text="Yes, I'm fine.", start=time.time(),end=time.time(),incident=evt['incident'])
                    if evt['kind']=='reviewed':
                        details.update(disposition=evt['disposition'],frames=evt['frame_times'])
                        write(link,kind='control', key='review',action='status',body={},expires=time.monotonic()+4)
                    if evt['kind']=='control' and evt['key']=='review':
                        review=evt['data']['last_assessment'] or {}
                        row['windows'].append(dict(at=round(time.monotonic()-start,2),observation=review.get('observation'),
                                                   through=review.get('observed_through',0),verdict=review.get('verdict'),**details))
                def drain(seconds):
                    until=time.monotonic()+seconds
                    while time.monotonic()<until:
                        try: process(events.get(timeout=max(0,until-time.monotonic())))
                        except queue.Empty: break
                def monitor(enabled):
                    write(link,kind='control',key='monitor',action='monitor',body={'enabled':enabled},expires=time.monotonic()+5)
                    while True:
                        event=events.get(timeout=5)
                        if event.get('key')=='monitor':
                            if not event.get('ok'): raise RuntimeError('could not isolate clips')
                            return
                        process(event)
                monitor(False)
                monitor(True)
                start=time.monotonic()
                # Extend the last frame to test a continued posture after a reply.
                # Never count the hold as a new clip.
                data += [(data[-1][0]+i*.5,data[-1][1]) for i in range(1,2*hold+1)]
                if repeat_fall:
                    # Continuous session with two descents, separated by an
                    # explicit cut back to the opening upright view.
                    offset=data[-1][0]+.5
                    data += [(offset+i*.5,data[0][1]) for i in range(12)] + [
                        (offset+6+t,img) for t,img in data]
                    row['second_start']=offset+6
                while (len(data)-1)%3 or len(data)<4:
                    data.append((data[-1][0]+.5,data[-1][1]))
                for at, img in data:
                    drain(start+at-time.monotonic())
                    stamp=time.time()
                    write(link,kind='frame',sample=dict(captured_at=stamp,frame=img))
                # Flush a partial final batch while the previous visual review is in flight.
                end=time.monotonic()+15
                extra=0
                while not row['windows'] or row['windows'][-1]['through'] < stamp:
                    drain(.15)
                    if time.monotonic()>end: raise TimeoutError(name)
                    if extra<3 and time.monotonic()>end-14.5+extra*.5:
                        extra+=1
                        write(link,kind='frame',sample=dict(captured_at=time.time(),frame=data[-1][1]))
                drain(.35)
                monitor(False)
                rows.append(row)
                print(name, len(row['windows']), row['times'], 'resolved',row['answers'],flush=True)
                report.write_text(json.dumps(rows,indent=2))
        times=[r['times'][0] for r in rows if r['file'].startswith('fall') and r['times']]
        if bedroom:
            print('Bedroom clips',len(rows),'with checks',sum(bool(r['times']) for r in rows),
                  'with repeats',sum(len(r['times'])>1 for r in rows))
        else:
            print('Falls',len(times),'of',len(numbers),'median (clip to prompt)',statistics.median(times) if times else None,
                  'ordinary with checks',sum(bool(r['times']) for r in rows if r['file'].startswith('adl')))
        if repeat_fall and not all(len(r['times'])==2 and r['times'][0]<r['second_start']<r['times'][1] for r in rows):
            raise AssertionError('Expected one check for each descent')
        if any(len(r['times'])!=r['answers'] for r in rows):
            raise RuntimeError('A check-in did not resolve')
        link.shutdown(1)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('folder',type=Path)
    parser.add_argument('report',type=Path)
    parser.add_argument('--numbers',nargs='+',type=int,default=[1,2,3,4,5,20])
    parser.add_argument('--hold',type=int,default=8)
    parser.add_argument('--repeat-fall',action='store_true')
    parser.add_argument('--bedroom',action='store_true')
    args=parser.parse_args()
    if args.bedroom and args.repeat_fall:
        parser.error('Use --repeat-fall with URFD only')
    replay(args.folder,args.numbers,args.hold,args.report,args.repeat_fall,args.bedroom)
