"""Replay one recorded fall in the Ziggy tab and exercise three outcomes with Reachy's actual audio."""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from evaluate_companion import api, require_test_session
from evaluate_falls import samples
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'vlm'))
from reachy_device import mac_speaker_id


def wait(predicate, timeout=35):
    deadline = time.monotonic()+timeout
    while time.monotonic()<deadline:
        result=predicate()
        if result:return result
        time.sleep(.15)
    raise TimeoutError('The expected transition did not arrive in time.')


def run(args):
    require_test_session()
    fixture = list(samples(args.clip))[:8]
    if len(fixture)!=8:
        raise ValueError('Eight chronological samples from the labeled fall are required.')
    speaker=mac_speaker_id()
    with sync_playwright() as driver:
        browser=driver.chromium.connect_over_cdp(args.browser)
        tabs=[p for c in browser.contexts for p in c.pages if p.url=='http://127.0.0.1:8767/record-room']
        if len(tabs)!=1:raise RuntimeError('Open exactly one Ziggy recording-room tab.')
        page=tabs[0];ev=page.evaluate
        current=lambda:api('safety').get('incident') or {}
        if ev('()=>monitor.enabled||conversationEnabled||!!stream') or current().get('state') not in (None,'resolved'):
            raise RuntimeError('A live monitoring, recording or safety session is already active.')
        prefs=api('companion/preferences')
        if prefs['speaker']!='reachy':raise RuntimeError('Select the Reachy speaker for this two-device test.')
        original=ev("()=>({safety:$('safetyEnabled').checked,include:$('includeCamera').checked})")
        rows=[];owned=None;floor_requests=[]
        def track_view(req):
            if req.url.endswith('/api/companion/inspect') and req.method=='POST':
                data=req.post_data_json
                if data.get('task')=='floor':floor_requests.append(time.time())
        page.on('request',track_view)
        try:
            ev("""()=>{const q=monitor.reviewQueue;window.queuePush=q.push;q.push=()=>{};
                const tag=document.createElement('p');tag.id='fixtureNotice';tag.textContent='Hardware test in progress. Safety input is a labeled fall recording.';
                document.body.prepend(tag);$('safetyEnabled').checked=true;}""")
            ev('async()=>{await startRecording(true);await startMonitoring();}')
            wait(lambda:ev('()=>monitor.enabled&&!!micStream') and api('status')['phase']=='ready')
            for case,expected in [('okay','Person reports okay; not a medical clearance'),
                                  ('help','Person requests help'),('silence','No clear response or check-in unavailable')]:
                page.wait_for_timeout(20)
                previous=current();floor_before=len(floor_requests)
                time.sleep(max(0,previous.get('resolved_at',0)+6-time.time()))
                wait(lambda:not api('status')['speaking'])
                trial={'case':case};rows.append(trial)
                t=ev("""frames=>{const q=monitor.reviewQueue;q.reset();const end=Date.now()/1000;
                    for(const [ts,frame] of frames)window.queuePush.call(q,{frame,timestamp:end-frames.at(-1)[0]+ts,bytes:2*frame.length});
                    return end;}""",fixture)
                inc=wait(lambda:(lambda i:i if i.get('id')!=previous.get('id') and abs(i.get('end',0)-t)<.01 else None)(current()))
                owned=inc['id'];trial['visual_checkin']=not inc['simulated']
                delivered=wait(lambda:(lambda i:i if i.get('id')==owned and i.get('deadline') else None)(current()))
                trial['delivery_recorded']=bool(delivered)
                if case!='silence':
                    time.sleep(.5)
                    subprocess.run(['/usr/bin/say','-a',speaker,'-v','Samantha','-r','155',
                                    "I'm okay." if case=='okay' else 'I need help.'],check=True,timeout=8)
                outcome=wait(lambda:(lambda i:i if i.get('id')==owned and not i.get('awaiting_response',True) else None)(current()),85)
                trial.update(state=outcome['state'],reason=outcome['reason'],attempts=outcome['attempt'],correct=outcome['reason']==expected)
                page.wait_for_timeout(20)
                trial['supplemental_floor_requested']=len(floor_requests)>floor_before
                print(case,trial['reason'],flush=True)
                if outcome['state']!='resolved':
                    wait(lambda:not current().get('announcement') and not api('status')['speaking'])
                    api('safety/action',{'incident_id':owned,'action':'acknowledge'})
                owned=None
                args.output.write_text(json.dumps(rows,indent=2))
        finally:
            if owned and current().get('id')==owned and current().get('state')!='resolved':
                api('safety/action',{'incident_id':owned,'action':'acknowledge'})
            ev('async()=>{if(monitor.enabled)await stopMonitoring();if(conversationEnabled)await stopAudioConversation();}')
            ev("""orig=>{monitor.reviewQueue.reset();delete monitor.reviewQueue.push;delete window.queuePush;
                document.getElementById('fixtureNotice')?.remove();$('safetyEnabled').checked=orig.safety;$('includeCamera').checked=orig.include;}""",original)
            page.remove_listener('request',track_view)
            args.output.write_text(json.dumps(rows,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--clip',required=True,type=Path,help='Labeled URFD fall-20-cam0, side-by-side depth and RGB export')
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--browser',default='http://127.0.0.1:9227')
    parser.add_argument('--play-audio',action='store_true',required=True)
    run(parser.parse_args())
