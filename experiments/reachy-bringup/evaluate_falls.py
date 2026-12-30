"""Small real-video regression replay using the local safety API and its incident controller."""
import argparse
import base64
import json
import statistics
import time
from pathlib import Path

import cv2
from evaluate_companion import api, require_test_session


def samples(path):
    video = cv2.VideoCapture(str(path))
    try:
        fps = video.get(cv2.CAP_PROP_FPS)
        count = int(video.get(cv2.CAP_PROP_FRAME_COUNT))
        if fps <= 0 or count < 2:
            raise ValueError(f'Cannot read {path}')
        for index in range(0, count, max(1, round(fps/2))):
            video.set(cv2.CAP_PROP_POS_FRAMES, index)
            ok, frame = video.read()
            if not ok:
                raise ValueError(f'Missing frame {index} from {path}')
            # This local export puts depth and RGB side-by-side. Use only the RGB camera.
            ok, jpg = cv2.imencode('.jpg', frame[:,frame.shape[1]//2:], [cv2.IMWRITE_JPEG_QUALITY,86])
            if not ok:
                raise ValueError('Failed to encode camera frame')
            yield index/fps, 'data:image/jpeg;base64,'+base64.b64encode(jpg).decode()
    finally:
        video.release()


def run(folder, output):
    require_test_session()
    before = api('safety')
    if before['enabled'] or (before.get('incident') or {}).get('state') not in (None,'resolved'):
        raise RuntimeError('This test needs an idle, isolated Ziggy instance.')
    cases = [f'{kind}-{n:02d}-cam0.mp4' for n in (1,2,3,4,5,20) for kind in ('fall','adl')]
    if not all((folder/name).is_file() for name in cases):
        raise ValueError('Missing one or more of the 12 labeled URFD clips')
    rows = []
    for name in cases:
        data = list(samples(folder/name))
        prior = (api('safety').get('incident') or {}).get('id')
        api('safety/enabled', {'enabled':True})
        start = time.time()
        row = {'file':name, 'fall':name.startswith('fall'), 'windows':[], 'check_in':False}
        rows.append(row)
        try:
            for first in range(0,len(data)-1,6):
                batch = data[first:first+8]
                time.sleep(max(0,start+batch[-1][0]-time.time()))
                job = api('safety/review', {'frames':[{'frame':img,'captured_at':start+t} for t,img in batch]})['job']
                deadline = time.monotonic()+30
                while time.monotonic()<deadline:
                    status = api('status')
                    if status['job']==job and status['phase'] in ('ready','error'):
                        break
                    time.sleep(.08)
                else:
                    raise RuntimeError('Safety review timed out')
                trace = (status.get('result') or {}).get('safety_trace',{})
                if trace.get('status')!='ok':
                    raise RuntimeError(f'Unscored safety review on {name}')
                row['windows'].append({'action':trace['final_action'],'ms':trace['total_ms'], 'range':[batch[0][0],batch[-1][0]]})
                incident = api('safety').get('incident') or {}
                if incident.get('id') and incident['id']!=prior and incident['state']!='resolved':
                    if not row['check_in']:
                        row['first_check_s']=round(time.time()-start,2)
                    row['check_in']=True
                if first+8>=len(data):
                    break
            print(name, 'check-in' if row['check_in'] else 'quiet', row.get('first_check_s',''),flush=True)
        finally:
            incident = api('safety').get('incident') or {}
            if incident.get('id') and incident['id']!=prior and incident['state']!='resolved':
                api('safety/action',{'action':'acknowledge','incident_id':incident['id']})
            api('safety/enabled',{'enabled':False})
            output.write_text(json.dumps(rows,indent=2))
    times=[r['first_check_s'] for r in rows if r['fall'] and r['check_in']]
    print('Fall checks',len(times),'median from start (s)',statistics.median(times) if times else None,flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--urfd',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--isolated-test-data',action='store_true',required=True)
    args=p.parse_args();run(args.urfd,args.output)
