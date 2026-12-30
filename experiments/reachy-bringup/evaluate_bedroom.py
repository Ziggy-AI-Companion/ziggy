"""Replay labeled, local, camera-recorded scenes without activating the robot.

Uses the same Gemma model, resolution limit, JPEG setting and safety parser as
Ziggy. Fixed 3-second batches make runs comparable. Times measure model work,
not the time until the speaker asks a question. No room videos or transcripts.
"""
import argparse
import io
import json
import os
from pathlib import Path
import statistics
import sys
import tempfile
import time

import cv2
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'vlm'))
os.environ.update(HF_HUB_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1')
from cosmos_safety import messages, parse
from model_runtime import ModelProfile, load_profile, stream_tokens
from safety import SafetyController

# Public benchmark clips only. Preserve labels, never send them to the model.
CASES = {
    'bed': [f'gmd-Subject_1-ADL-{k:02d}' for k in (1,2,3,4)] +
           [f'urfd-adl-{k:02d}' for k in (10,11,36,37)],
    'seated': ['gmd-Subject_1-ADL-05'],
    'fall': [f'urfd-fall-{k:02d}' for k in (14,20,10,7,12)] +
            ['gmd-Subject_1-Fall-08','gmd-Subject_1-Fall-12','gmd-Subject_1-Fall-15',
             'gmd-Subject_3-Fall-19','gmd-Subject_2-Fall-04'],
}

# Other actors, camera positions and rooms reserved for a second comparison.
ADDITIONAL = {
    'bed': [f'gmd-Subject_{s}-ADL-{k:02d}' for s,k in ((2,16),(3,3),(4,10),(4,15))],
    'seated': [f'gmd-Subject_{s}-ADL-{k:02d}' for s,k in (
        (2,1),(2,14),(2,15),(2,23),(3,14),(3,15),(3,16),(3,17),(4,1),(4,3),(4,4),(4,9))],
    'fall': [f'gmd-Subject_{s}-Fall-{k:02d}' for s in (2,3,4) for k in (1,5,9,13,17)],
}


def frames(row, folder):
    path=folder/'vlm/safety_benchmark'/row['path']
    assert path.is_file(),path
    cap=cv2.VideoCapture(str(path))
    try:
        images=[]
        while True:
            frame=round(.5*len(images)*row['fps'])
            if frame>=row['frames']:break
            cap.set(cv2.CAP_PROP_POS_FRAMES,frame)
            ok,im=cap.read()
            if not ok:break
            if row['source']=='URFD':im=im[:,im.shape[1]//2:]
            picture=Image.fromarray(cv2.cvtColor(im,cv2.COLOR_BGR2RGB))
            picture.thumbnail((960,960))
            buffer=io.BytesIO()
            picture.save(buffer,'JPEG',quality=72)
            images.append(Image.open(io.BytesIO(buffer.getvalue())).convert('RGB'))
        assert len(images)>=2
        return images
    finally:
        cap.release()


def run(model, row, folder, group, tmp, trim=False):
    images=frames(row,folder)
    now=[100.0]
    c=SafetyController(tmp/(row['id']+'.json'),lambda:now[0])
    c.enable(True)
    details=[]
    for first in range(0,len(images),6):
        a=max(0,first-1)
        batch=images[a:first+6]
        times=[100+i/2 for i in range(a,a+len(batch))]
        now[0]=times[-1]
        # The fixed-window stress test retains the overlap. For a production
        # replay drop frames through the reply as in app.safety_worker.
        if trim and c.cleared_through is not None and times[0]<=c.cleared_through<times[-1]:
            batch=[im for im,t in zip(batch,times) if t>c.cleared_through]
            times=[t for t in times if t>c.cleared_through]
        context=c.acknowledged_context(times[0],times[-1],times)
        incident=c.snapshot()['incident']
        reply=next((e for e in reversed(c.events) if e['event']=='response' and
                    e['id']==(incident or {}).get('id')),None)
        inputs=messages(times,incident,reply)
        t=time.perf_counter()
        raw=''.join(part.text for part in stream_tokens(model,inputs,batch,256))
        elapsed=round(time.perf_counter()-t,3)
        try:
            result=parse(raw)
        except ValueError as exc:
            print('Invalid output on public fixture',row['id'],str(exc)[:300],flush=True)
            details.append(dict(at=times[-1]-100,seconds=elapsed,invalid=True))
            continue
        active=c.assess(result.assessment(),times[0],times[-1],
                        reviewed_incident=(context or {}).get('id'),relation=result.relation)['incident']
        opened=c.last_disposition=='incident_created'
        details.append(dict(at=times[-1]-100,seconds=elapsed,decision=result.model_dump(),
                            disposition=c.last_disposition,check=opened))
        if opened:
            # Model an immediate explicit answer, independent of real microphones.
            c.spoken_verdict(active['id'],'okay','I am okay.',ended_at=now[0])
    return dict(id=row['id'],group=group,checks=sum(d.get('check',False) for d in details),windows=details)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('archive',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--additional',action='store_true')
    parser.add_argument('--trim-replies',action='store_true')
    parser.add_argument('--bed-only',action='store_true')
    args=parser.parse_args()
    if args.bed_only:CASES={'bed':CASES['bed']+ADDITIONAL['bed']}
    elif args.additional:CASES=ADDITIONAL
    manifest=args.archive/'experiments/ac-v1-nonsynthetic/results/active-playlist.json'
    rows={row['id']:row for row in json.loads(manifest.read_text())}
    for group,ids in CASES.items():
        for key in ids:assert rows[key]['positive']==(group=='fall') and not rows[key].get('synthetic')
    model=load_profile(ModelProfile())['roles']['vision']
    elapsed=[]
    with tempfile.TemporaryDirectory() as d, args.output.open('x') as log:
        for group,ids in CASES.items():
            for key in ids:
                r=run(model,rows[key],args.archive,group,Path(d),args.trim_replies)
                print(json.dumps(r),file=log,flush=True)
                elapsed.extend(w['seconds'] for w in r['windows'])
                print(key,group,r['checks'],'checks',sum(bool(w.get('invalid')) for w in r['windows']),'invalid',flush=True)
    print('median review seconds',statistics.median(elapsed))
